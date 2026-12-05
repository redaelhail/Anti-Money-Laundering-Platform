import asyncio
from datetime import datetime, timedelta
from typing import Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy import and_

from app.services.celery_app import celery_app
from app.services.continuous_screening_service import ContinuousScreeningService
from app.services.notification_service import NotificationService
from app.database import SessionLocal
from app.models import Watchlist, Alert, User
from app.models.watchlist import WatchlistStatus
from app.models.alert import AlertStatus
import logging

logger = logging.getLogger(__name__)

# Create service instances
screening_service = ContinuousScreeningService()
notification_service = NotificationService()

@celery_app.task(bind=True, max_retries=3)
def run_continuous_screening(self):
    """Celery task to run continuous screening for all active watchlists."""
    try:
        logger.info("Starting continuous screening task")
        
        # Run the async screening service
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            results = loop.run_until_complete(screening_service.process_all_watchlists())
            logger.info(f"Continuous screening completed: {results}")
            
            # Send notifications for new alerts if any were generated
            if results["alerts_generated"] > 0:
                loop.run_until_complete(send_alert_notifications.apply_async())
            
            return results
            
        finally:
            loop.close()
            
    except Exception as exc:
        logger.error(f"Continuous screening failed: {str(exc)}")
        # Retry with exponential backoff
        raise self.retry(exc=exc, countdown=60 * (2 ** self.request.retries))

@celery_app.task(bind=True, max_retries=3)
def process_single_watchlist(self, watchlist_id: int):
    """Celery task to process a specific watchlist."""
    try:
        logger.info(f"Processing watchlist {watchlist_id}")
        
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            results = loop.run_until_complete(screening_service.process_watchlist(watchlist_id))
            logger.info(f"Watchlist {watchlist_id} processed: {results}")
            
            # Send notifications if alerts were generated
            if results["alerts_generated"] > 0:
                loop.run_until_complete(send_watchlist_alert_notifications.apply_async(args=[watchlist_id]))
            
            return results
            
        finally:
            loop.close()
            
    except Exception as exc:
        logger.error(f"Processing watchlist {watchlist_id} failed: {str(exc)}")
        raise self.retry(exc=exc, countdown=60 * (2 ** self.request.retries))

@celery_app.task
def send_alert_notifications():
    """Send email notifications for new alerts."""
    db = SessionLocal()
    try:
        # Get all new alerts that haven't been emailed yet
        new_alerts = db.query(Alert).filter(
            and_(
                Alert.status == AlertStatus.NEW,
                Alert.email_sent == False
            )
        ).all()
        
        # Group alerts by user
        user_alerts = {}
        for alert in new_alerts:
            watchlist = alert.watchlist
            user = watchlist.user
            
            if watchlist.email_notifications:
                if user.id not in user_alerts:
                    user_alerts[user.id] = {
                        "user": user,
                        "alerts": []
                    }
                user_alerts[user.id]["alerts"].append(alert)
        
        # Send notifications
        for user_id, data in user_alerts.items():
            try:
                notification_service.send_alert_email(
                    user=data["user"],
                    alerts=data["alerts"]
                )
                
                # Mark alerts as emailed
                for alert in data["alerts"]:
                    alert.email_sent = True
                    alert.email_sent_at = datetime.utcnow()
                
                db.commit()
                logger.info(f"Sent alert notifications to user {user_id} for {len(data['alerts'])} alerts")
                
            except Exception as e:
                logger.error(f"Failed to send notifications to user {user_id}: {str(e)}")
                db.rollback()
        
    finally:
        db.close()

@celery_app.task
def send_watchlist_alert_notifications(watchlist_id: int):
    """Send email notifications for alerts from a specific watchlist."""
    db = SessionLocal()
    try:
        # Get the watchlist and its new alerts
        watchlist = db.query(Watchlist).filter(Watchlist.id == watchlist_id).first()
        if not watchlist or not watchlist.email_notifications:
            return
        
        new_alerts = db.query(Alert).filter(
            and_(
                Alert.watchlist_id == watchlist_id,
                Alert.status == AlertStatus.NEW,
                Alert.email_sent == False
            )
        ).all()
        
        if new_alerts:
            try:
                notification_service.send_alert_email(
                    user=watchlist.user,
                    alerts=new_alerts
                )
                
                # Mark alerts as emailed
                for alert in new_alerts:
                    alert.email_sent = True
                    alert.email_sent_at = datetime.utcnow()
                
                db.commit()
                logger.info(f"Sent notifications for watchlist {watchlist_id} to user {watchlist.user.id}")
                
            except Exception as e:
                logger.error(f"Failed to send watchlist notifications: {str(e)}")
                db.rollback()
        
    finally:
        db.close()

@celery_app.task
def cleanup_old_alerts():
    """Clean up old acknowledged/dismissed alerts."""
    db = SessionLocal()
    try:
        # Delete alerts older than 90 days that are acknowledged or dismissed
        cutoff_date = datetime.utcnow() - timedelta(days=90)
        
        deleted_count = db.query(Alert).filter(
            and_(
                Alert.triggered_at < cutoff_date,
                Alert.status.in_([AlertStatus.ACKNOWLEDGED, AlertStatus.DISMISSED])
            )
        ).delete()
        
        db.commit()
        logger.info(f"Cleaned up {deleted_count} old alerts")
        
        return {"deleted_alerts": deleted_count}
        
    except Exception as e:
        logger.error(f"Alert cleanup failed: {str(e)}")
        db.rollback()
        return {"error": str(e)}
        
    finally:
        db.close()

@celery_app.task
def update_watchlist_schedules():
    """Update next_check times for watchlists that don't have them set."""
    db = SessionLocal()
    try:
        # Find active watchlists without next_check set
        watchlists = db.query(Watchlist).filter(
            and_(
                Watchlist.status == WatchlistStatus.ACTIVE,
                Watchlist.next_check.is_(None)
            )
        ).all()
        
        updated_count = 0
        for watchlist in watchlists:
            if not watchlist.next_check:
                watchlist.next_check = datetime.utcnow() + timedelta(hours=watchlist.check_frequency_hours)
                updated_count += 1
        
        if updated_count > 0:
            db.commit()
            logger.info(f"Updated schedules for {updated_count} watchlists")
        
        return {"updated_watchlists": updated_count}
        
    except Exception as e:
        logger.error(f"Schedule update failed: {str(e)}")
        db.rollback()
        return {"error": str(e)}
        
    finally:
        db.close()

@celery_app.task
def trigger_immediate_screening(watchlist_id: int):
    """Trigger immediate screening for a specific watchlist."""
    try:
        logger.info(f"Triggering immediate screening for watchlist {watchlist_id}")
        
        # Call the process_single_watchlist task
        result = process_single_watchlist.apply_async(args=[watchlist_id])
        
        return {"task_id": result.id, "watchlist_id": watchlist_id}
        
    except Exception as e:
        logger.error(f"Failed to trigger immediate screening: {str(e)}")
        return {"error": str(e)}

@celery_app.task
def generate_screening_report(user_id: int, date_from: str, date_to: str):
    """Generate a comprehensive screening report for a user."""
    db = SessionLocal()
    try:
        from datetime import datetime as dt
        
        start_date = dt.fromisoformat(date_from)
        end_date = dt.fromisoformat(date_to)
        
        # Get user's watchlists
        user_watchlists = db.query(Watchlist).filter(Watchlist.user_id == user_id).all()
        watchlist_ids = [w.id for w in user_watchlists]
        
        # Get alerts in date range
        alerts = db.query(Alert).filter(
            and_(
                Alert.watchlist_id.in_(watchlist_ids),
                Alert.triggered_at >= start_date,
                Alert.triggered_at <= end_date
            )
        ).all()
        
        # Generate report data
        report_data = {
            "period": {"from": date_from, "to": date_to},
            "summary": {
                "total_watchlists": len(user_watchlists),
                "total_alerts": len(alerts),
                "critical_alerts": len([a for a in alerts if a.severity.value == "critical"]),
                "high_alerts": len([a for a in alerts if a.severity.value == "high"]),
                "medium_alerts": len([a for a in alerts if a.severity.value == "medium"]),
                "low_alerts": len([a for a in alerts if a.severity.value == "low"]),
            },
            "watchlists": [],
            "alerts": []
        }
        
        # Add watchlist details
        for watchlist in user_watchlists:
            watchlist_alerts = [a for a in alerts if a.watchlist_id == watchlist.id]
            report_data["watchlists"].append({
                "id": watchlist.id,
                "name": watchlist.name,
                "type": watchlist.watchlist_type.value,
                "alerts_count": len(watchlist_alerts),
                "last_checked": watchlist.last_checked.isoformat() if watchlist.last_checked else None
            })
        
        # Add alert details
        for alert in alerts[:100]:  # Limit to 100 most recent alerts
            report_data["alerts"].append({
                "id": alert.id,
                "watchlist_name": alert.watchlist.name,
                "entity_name": alert.monitored_entity.name,
                "matched_name": alert.matched_entity_name,
                "score": alert.match_score,
                "severity": alert.severity.value,
                "status": alert.status.value,
                "triggered_at": alert.triggered_at.isoformat(),
                "data_source": alert.data_source
            })
        
        logger.info(f"Generated screening report for user {user_id}")
        return report_data
        
    except Exception as e:
        logger.error(f"Report generation failed: {str(e)}")
        return {"error": str(e)}
        
    finally:
        db.close()