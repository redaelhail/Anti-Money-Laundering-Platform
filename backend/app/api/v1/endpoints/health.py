from datetime import datetime
import time
from typing import Any, Dict

import httpx
from fastapi import APIRouter
from sqlalchemy import text

from app.core.config import settings
from app.database import SessionLocal, engine
from app.services.monitoring_scheduler import monitoring_scheduler
from app.services.moroccan_entities import moroccan_entities_service

router = APIRouter()


@router.get("/status")
async def health_status() -> Dict[str, Any]:
    return {
        "status": "healthy",
        "service": "Atlas Sonar API",
        "version": "1.0.0",
        "environment": settings.ENVIRONMENT,
        "mode": "lightweight" if settings.LIGHTWEIGHT_MODE else "full",
    }


def _check_database() -> Dict[str, Any]:
    start = time.perf_counter()
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return {
            "status": "healthy",
            "dialect": engine.dialect.name,
            "latency_ms": latency_ms,
        }
    except Exception as exc:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return {
            "status": "unhealthy",
            "dialect": engine.dialect.name,
            "latency_ms": latency_ms,
            "error": str(exc),
        }
    finally:
        db.close()


def _check_redis() -> Dict[str, Any]:
    if settings.LIGHTWEIGHT_MODE:
        return {
            "status": "disabled_lightweight",
            "configured": False,
            "latency_ms": None,
            "message": "Redis not required in LIGHTWEIGHT_MODE",
        }
    if not settings.REDIS_URL:
        return {
            "status": "not_configured",
            "configured": False,
            "latency_ms": None,
        }

    start = time.perf_counter()
    try:
        import redis  # type: ignore

        client = redis.Redis.from_url(
            settings.REDIS_URL,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
        )
        try:
            client.ping()
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            return {
                "status": "healthy",
                "configured": True,
                "latency_ms": latency_ms,
            }
        finally:
            client.close()
    except ImportError:
        return {
            "status": "unavailable",
            "configured": True,
            "latency_ms": None,
            "error": "redis client package not installed",
        }
    except Exception as exc:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return {
            "status": "unhealthy",
            "configured": True,
            "latency_ms": latency_ms,
            "error": str(exc),
        }


async def _check_opensanctions_yente() -> Dict[str, Any]:
    local_count = len(moroccan_entities_service.entities)
    if settings.LIGHTWEIGHT_MODE:
        return {
            "status": "disabled_lightweight",
            "mode": "in_memory_jsonl",
            "local_records_loaded": local_count,
            "latency_ms": None,
        }

    base_url = (settings.OPENSANCTIONS_BASE_URL or "").rstrip("/")
    if not base_url:
        return {
            "status": "not_configured",
            "local_records_loaded": local_count,
            "latency_ms": None,
        }

    start = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{base_url}/healthz")
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            if resp.status_code == 200:
                return {
                    "status": "healthy",
                    "url": base_url,
                    "http_status": resp.status_code,
                    "latency_ms": latency_ms,
                    "local_records_loaded": local_count,
                }
            return {
                "status": "degraded",
                "url": base_url,
                "http_status": resp.status_code,
                "latency_ms": latency_ms,
                "local_records_loaded": local_count,
            }
    except Exception as exc:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return {
            "status": "unhealthy",
            "url": base_url,
            "latency_ms": latency_ms,
            "local_records_loaded": local_count,
            "error": str(exc),
        }


@router.get("/detailed")
async def detailed_health_check() -> Dict[str, Any]:
    """
    Detailed operational health endpoint reporting status and latency for:
    - PostgreSQL (or configured SQLAlchemy database)
    - Redis (when configured / full mode)
    - OpenSanctions / Yente (when not in LIGHTWEIGHT_MODE)
    - Continuous screening scheduler
    """
    db_health = _check_database()
    redis_health = _check_redis()
    yente_health = await _check_opensanctions_yente()
    scheduler_status = monitoring_scheduler.get_status()

    scheduler_health: Dict[str, Any] = {
        **scheduler_status,
        "healthy": scheduler_status["status"] in ("running", "celery_configured", "manual_only"),
    }
    if not settings.LIGHTWEIGHT_MODE and redis_health.get("status") != "healthy":
        scheduler_health["status"] = "degraded_broker_unreachable"
        scheduler_health["healthy"] = False

    if db_health["status"] != "healthy":
        overall = "unhealthy"
    elif not settings.LIGHTWEIGHT_MODE and (
        redis_health["status"] == "unhealthy" or yente_health["status"] == "unhealthy"
    ):
        overall = "degraded"
    else:
        overall = "healthy"

    return {
        "status": overall,
        "service": "Atlas Sonar API",
        "version": "1.0.0",
        "environment": settings.ENVIRONMENT,
        "mode": "lightweight" if settings.LIGHTWEIGHT_MODE else "full",
        "checked_at": datetime.utcnow().isoformat(),
        "components": {
            "postgresql": db_health,
            "redis": redis_health,
            "opensanctions": yente_health,
            "scheduler": scheduler_health,
        },
    }
