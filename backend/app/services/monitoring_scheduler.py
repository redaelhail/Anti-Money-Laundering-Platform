"""
Monitoring Scheduler Service

Provides:
- In-process lightweight APScheduler job when LIGHTWEIGHT_MODE=True (no Redis/Celery required).
- Shared run-state tracking (last_run_at, last_run_summary, scheduler status) with optional Redis
  synchronization when running in full Celery mode.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from app.core.config import settings

logger = logging.getLogger(__name__)

_REDIS_STATE_KEY = "sanctionsguard:monitoring:last_run"


class MonitoringSchedulerManager:
    """Manages periodic screening scheduling and runtime status."""

    def __init__(self) -> None:
        self._scheduler: Any = None
        self._fallback_task: Optional[asyncio.Task] = None
        self._mode: str = "lightweight_apscheduler" if settings.LIGHTWEIGHT_MODE else "celery"
        self._started: bool = False
        self._is_running_cycle: bool = False
        self._last_run_at: Optional[datetime] = None
        self._last_run_summary: Optional[Dict[str, Any]] = None
        self._last_run_error: Optional[str] = None
        self._next_run_at: Optional[datetime] = None

    def _get_redis_client(self):
        if settings.LIGHTWEIGHT_MODE or not settings.REDIS_URL:
            return None
        try:
            import redis  # type: ignore

            return redis.Redis.from_url(
                settings.REDIS_URL,
                socket_connect_timeout=1.0,
                socket_timeout=1.0,
                decode_responses=True,
            )
        except Exception:
            return None

    def record_run(self, summary: Dict[str, Any], error: Optional[str] = None) -> None:
        """Record the outcome of a monitoring cycle in memory and optionally Redis."""
        now = datetime.utcnow()
        self._last_run_at = now
        self._last_run_summary = summary
        self._last_run_error = error

        payload = {
            "last_run_at": now.isoformat(),
            "last_run_summary": summary,
            "last_run_error": error,
        }
        client = self._get_redis_client()
        if client is not None:
            try:
                client.set(_REDIS_STATE_KEY, json.dumps(payload), ex=86400 * 7)
            except Exception as exc:
                logger.debug("Could not persist monitoring state to Redis: %s", exc)
            finally:
                try:
                    client.close()
                except Exception:
                    pass

    def _read_shared_state(self) -> Dict[str, Any]:
        """Read latest run state from memory or Redis (for Celery mode)."""
        state = {
            "last_run_at": self._last_run_at.isoformat() if self._last_run_at else None,
            "last_run_summary": self._last_run_summary,
            "last_run_error": self._last_run_error,
        }
        client = self._get_redis_client()
        if client is not None:
            try:
                raw = client.get(_REDIS_STATE_KEY)
                if raw:
                    redis_state = json.loads(raw)
                    redis_ts = redis_state.get("last_run_at")
                    if redis_ts and (not state["last_run_at"] or redis_ts > state["last_run_at"]):
                        state = redis_state
            except Exception:
                pass
            finally:
                try:
                    client.close()
                except Exception:
                    pass
        return state

    async def _scheduled_job(self) -> None:
        if self._is_running_cycle:
            logger.info("Skipping scheduled monitoring run because a cycle is already running")
            return
        self._is_running_cycle = True
        try:
            from app.services.continuous_screening_service import ContinuousScreeningService

            service = ContinuousScreeningService()
            summary = await service.run_full_monitoring_cycle(force=False)
            self.record_run(summary)
            logger.info("Scheduled lightweight monitoring cycle finished: %s", summary)
        except Exception as exc:
            logger.error("Scheduled lightweight monitoring cycle failed: %s", exc)
            self.record_run({"status": "error"}, error=str(exc))
        finally:
            self._is_running_cycle = False
            self._next_run_at = datetime.utcnow() + timedelta(
                minutes=max(1, settings.MONITORING_INTERVAL_MINUTES)
            )

    async def _fallback_loop(self, interval_minutes: int) -> None:
        interval_seconds = max(60, interval_minutes * 60)
        self._next_run_at = datetime.utcnow() + timedelta(seconds=interval_seconds)
        while True:
            try:
                await asyncio.sleep(interval_seconds)
                await self._scheduled_job()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Fallback scheduler loop error: %s", exc)

    def start(self) -> None:
        """Start in-process lightweight scheduler when LIGHTWEIGHT_MODE is enabled."""
        if not settings.LIGHTWEIGHT_MODE:
            self._mode = "celery"
            self._started = False
            logger.info("Monitoring scheduler configured for Celery Beat (full mode)")
            return

        if not settings.ENABLE_LIGHTWEIGHT_SCHEDULER:
            self._mode = "manual"
            self._started = False
            logger.info("Lightweight in-process monitoring scheduler disabled by configuration")
            return

        interval_minutes = max(1, settings.MONITORING_INTERVAL_MINUTES)
        try:
            from apscheduler.schedulers.asyncio import AsyncIOScheduler  # type: ignore

            scheduler = AsyncIOScheduler(timezone="UTC")
            scheduler.add_job(
                self._scheduled_job,
                trigger="interval",
                minutes=interval_minutes,
                id="lightweight_continuous_monitoring",
                replace_existing=True,
                max_instances=1,
            )
            scheduler.start()
            self._scheduler = scheduler
            self._mode = "lightweight_apscheduler"
            self._started = True
            job = scheduler.get_job("lightweight_continuous_monitoring")
            if job and job.next_run_time:
                self._next_run_at = job.next_run_time.replace(tzinfo=None)
            else:
                self._next_run_at = datetime.utcnow() + timedelta(minutes=interval_minutes)
            logger.info(
                "Started lightweight APScheduler monitoring job (every %d min)",
                interval_minutes,
            )
        except ImportError:
            # Graceful fallback if APScheduler is not installed
            try:
                loop = asyncio.get_running_loop()
                self._fallback_task = loop.create_task(self._fallback_loop(interval_minutes))
                self._mode = "lightweight_asyncio"
                self._started = True
                logger.info(
                    "APScheduler not installed; started asyncio monitoring loop (every %d min)",
                    interval_minutes,
                )
            except RuntimeError:
                self._mode = "manual"
                self._started = False
        except Exception as exc:
            logger.warning("Failed to start lightweight monitoring scheduler: %s", exc)
            self._mode = "manual"
            self._started = False

    def stop(self) -> None:
        """Stop in-process scheduler cleanly on app shutdown."""
        if self._scheduler is not None:
            try:
                self._scheduler.shutdown(wait=False)
            except Exception as exc:
                logger.warning("Error stopping APScheduler: %s", exc)
            self._scheduler = None
        if self._fallback_task is not None:
            self._fallback_task.cancel()
            self._fallback_task = None
        self._started = False

    def get_status(self) -> Dict[str, Any]:
        """Return current scheduler status metadata."""
        shared = self._read_shared_state()
        next_run_at: Optional[str] = None

        if self._scheduler is not None and self._started:
            job = self._scheduler.get_job("lightweight_continuous_monitoring")
            if job and job.next_run_time:
                next_run_at = job.next_run_time.replace(tzinfo=None).isoformat()
        elif self._next_run_at is not None and self._started:
            next_run_at = self._next_run_at.isoformat()

        if settings.LIGHTWEIGHT_MODE:
            status = "running" if self._started else "manual_only"
            interval = settings.MONITORING_INTERVAL_MINUTES
        else:
            status = "celery_configured"
            interval = 5  # celery_app beat schedule runs every 300s (5 minutes)

        return {
            "mode": self._mode,
            "status": status,
            "lightweight_mode": settings.LIGHTWEIGHT_MODE,
            "is_running_cycle": self._is_running_cycle,
            "interval_minutes": interval,
            "last_run_at": shared.get("last_run_at"),
            "last_run_summary": shared.get("last_run_summary"),
            "last_run_error": shared.get("last_run_error"),
            "next_run_at": next_run_at,
        }


monitoring_scheduler = MonitoringSchedulerManager()
