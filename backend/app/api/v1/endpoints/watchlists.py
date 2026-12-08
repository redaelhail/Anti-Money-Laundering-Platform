from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
from datetime import datetime
import logging

from app.database import get_db
from app.core.auth import get_current_user
from app.models import User, Watchlist, MonitoredEntity, Alert, SupervisedEntity
from app.models.watchlist import WatchlistStatus, WatchlistType
from app.models.monitored_entity import MonitoringStatus, EntityType
from app.models.alert import AlertStatus, AlertSeverity, AlertType
from app.services.continuous_screening_service import (
    COMPLIANCE_DATA_SOURCE,
    ContinuousScreeningService,
)
from app.services.monitoring_scheduler import monitoring_scheduler

router = APIRouter()
logger = logging.getLogger(__name__)

OPEN_ALERT_STATUSES = [AlertStatus.NEW, AlertStatus.REVIEWED, AlertStatus.ESCALATED]


# Schemas
class WatchlistCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None
    watchlist_type: WatchlistType = WatchlistType.SANCTIONS
    check_frequency_hours: int = Field(default=24, ge=1, le=168)  # 1 hour to 1 week
    email_notifications: bool = True
    alert_threshold: int = Field(default=70, ge=0, le=100)


class WatchlistUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = None
    status: Optional[WatchlistStatus] = None
    check_frequency_hours: Optional[int] = Field(None, ge=1, le=168)
    email_notifications: Optional[bool] = None
    alert_threshold: Optional[int] = Field(None, ge=0, le=100)


class WatchlistResponse(BaseModel):
    id: int
    name: str
    description: Optional[str]
    status: WatchlistStatus
    watchlist_type: WatchlistType
    check_frequency_hours: int
    last_checked: Optional[datetime]
    next_check: Optional[datetime]
    email_notifications: bool
    alert_threshold: int
    created_at: datetime
    updated_at: datetime
    monitored_entities_count: int = 0
    active_alerts_count: int = 0

    class Config:
        from_attributes = True


class MonitoredEntityCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    entity_type: EntityType = EntityType.PERSON
    aliases: Optional[List[str]] = None
    birth_date: Optional[str] = None
    nationality: Optional[str] = None
    country: Optional[str] = None
    passport_number: Optional[str] = None
    national_id: Optional[str] = None
    registration_number: Optional[str] = None
    exact_match_only: bool = False
    minimum_score: int = Field(default=70, ge=0, le=100)
    notes: Optional[str] = None
    tags: Optional[List[str]] = None


class MonitoredEntityUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    entity_type: Optional[EntityType] = None
    aliases: Optional[List[str]] = None
    birth_date: Optional[str] = None
    nationality: Optional[str] = None
    country: Optional[str] = None
    passport_number: Optional[str] = None
    national_id: Optional[str] = None
    registration_number: Optional[str] = None
    status: Optional[MonitoringStatus] = None
    exact_match_only: Optional[bool] = None
    minimum_score: Optional[int] = Field(None, ge=0, le=100)
    notes: Optional[str] = None
    tags: Optional[List[str]] = None


class MonitoredEntityResponse(BaseModel):
    id: int
    name: str
    entity_type: EntityType
    aliases: Optional[List[str]]
    birth_date: Optional[str]
    nationality: Optional[str]
    country: Optional[str]
    passport_number: Optional[str]
    national_id: Optional[str]
    registration_number: Optional[str]
    status: MonitoringStatus
    exact_match_only: bool
    minimum_score: int
    added_at: datetime
    last_checked: Optional[datetime]
    last_match_score: Optional[int]
    total_alerts: int
    notes: Optional[str]
    tags: Optional[List[str]]

    class Config:
        from_attributes = True


class AlertResponse(BaseModel):
    id: int
    watchlist_id: int
    monitored_entity_id: int
    alert_type: AlertType
    severity: AlertSeverity
    status: AlertStatus
    matched_entity_name: str
    match_score: float
    previous_score: Optional[float]
    data_source: Optional[str]
    list_type: Optional[str]
    title: str
    description: Optional[str]
    risk_assessment: Optional[str]
    triggered_at: datetime
    reviewed_at: Optional[datetime]
    acknowledged_at: Optional[datetime]
    review_notes: Optional[str]
    action_taken: Optional[str]
    email_sent: bool
    alert_category: str = "sanctions"
    supervised_entity_id: Optional[int] = None
    drift_type: Optional[str] = None
    sanctions_data: Optional[Dict[str, Any]] = None

    class Config:
        from_attributes = True


class AlertUpdate(BaseModel):
    status: AlertStatus
    review_notes: Optional[str] = None
    action_taken: Optional[str] = None


class RunMonitoringRequest(BaseModel):
    watchlist_id: Optional[int] = None
    include_compliance_drift: bool = True
    force: bool = True


def _serialize_alert(alert: Alert) -> AlertResponse:
    """Attach derived category and compliance metadata to an Alert ORM object."""
    extra = alert.sanctions_data if isinstance(alert.sanctions_data, dict) else {}
    is_compliance = (
        alert.data_source == COMPLIANCE_DATA_SOURCE
        or extra.get("category") == "compliance_drift"
    )
    return AlertResponse(
        id=alert.id,
        watchlist_id=alert.watchlist_id,
        monitored_entity_id=alert.monitored_entity_id,
        alert_type=alert.alert_type,
        severity=alert.severity,
        status=alert.status,
        matched_entity_name=alert.matched_entity_name,
        match_score=alert.match_score,
        previous_score=alert.previous_score,
        data_source=alert.data_source,
        list_type=alert.list_type,
        title=alert.title,
        description=alert.description,
        risk_assessment=alert.risk_assessment,
        triggered_at=alert.triggered_at,
        reviewed_at=alert.reviewed_at,
        acknowledged_at=alert.acknowledged_at,
        review_notes=alert.review_notes,
        action_taken=alert.action_taken,
        email_sent=alert.email_sent,
        alert_category="compliance_drift" if is_compliance else "sanctions",
        supervised_entity_id=extra.get("supervised_entity_id"),
        drift_type=extra.get("drift_type"),
        sanctions_data=extra or None,
    )


# Monitoring Overview & On-Demand Trigger
@router.get("/overview")
def get_monitoring_overview(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Return high-level continuous monitoring metrics, alert breakdowns, and scheduler status."""
    user_watchlists_q = db.query(Watchlist).filter(
        or_(
            Watchlist.user_id == current_user.id,
            Watchlist.name == "ACAPS Compliance Drift Monitor",
        )
    )
    total_watchlists = user_watchlists_q.count()
    active_watchlists = user_watchlists_q.filter(
        Watchlist.status == WatchlistStatus.ACTIVE
    ).count()

    watchlist_ids = [w.id for w in user_watchlists_q.all()]

    monitored_entities_count = (
        db.query(MonitoredEntity)
        .filter(
            MonitoredEntity.watchlist_id.in_(watchlist_ids),
            MonitoredEntity.status == MonitoringStatus.ACTIVE,
        )
        .count()
        if watchlist_ids
        else 0
    )

    supervised_entities_count = db.query(SupervisedEntity).count()

    # Open alerts visible to the user (own watchlists + compliance drift alerts)
    alerts_q = (
        db.query(Alert)
        .join(Watchlist)
        .filter(
            or_(
                Watchlist.user_id == current_user.id,
                Alert.data_source == COMPLIANCE_DATA_SOURCE,
            ),
            Alert.status.in_(OPEN_ALERT_STATUSES),
        )
    )
    open_alerts = alerts_q.all()

    open_by_severity = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    open_by_category = {"sanctions": 0, "compliance_drift": 0}
    compliance_breakdown = {
        "overdue_inspections": 0,
        "outdated_policy_or_training": 0,
        "risk_escalations": 0,
    }

    for alert in open_alerts:
        sev_key = alert.severity.value if alert.severity else "medium"
        if sev_key in open_by_severity:
            open_by_severity[sev_key] += 1

        extra = alert.sanctions_data if isinstance(alert.sanctions_data, dict) else {}
        is_compliance = (
            alert.data_source == COMPLIANCE_DATA_SOURCE
            or extra.get("category") == "compliance_drift"
        )
        if is_compliance:
            open_by_category["compliance_drift"] += 1
            drift_type = extra.get("drift_type", "")
            if drift_type == "overdue_inspection":
                compliance_breakdown["overdue_inspections"] += 1
            elif drift_type in ("outdated_lbc_policy", "outdated_lbc_training"):
                compliance_breakdown["outdated_policy_or_training"] += 1
            elif drift_type == "risk_score_escalation":
                compliance_breakdown["risk_escalations"] += 1
        else:
            open_by_category["sanctions"] += 1

    scheduler_status = monitoring_scheduler.get_status()
    last_run_at = scheduler_status.get("last_run_at")

    if not last_run_at:
        latest_wl_check = (
            db.query(func.max(Watchlist.last_checked))
            .filter(Watchlist.id.in_(watchlist_ids))
            .scalar()
            if watchlist_ids
            else None
        )
        if latest_wl_check:
            last_run_at = latest_wl_check.isoformat()

    return {
        "active_watchlists": active_watchlists,
        "total_watchlists": total_watchlists,
        "monitored_entities_count": monitored_entities_count,
        "supervised_entities_count": supervised_entities_count,
        "open_alerts_total": len(open_alerts),
        "open_alerts_by_severity": open_by_severity,
        "open_alerts_by_category": open_by_category,
        "compliance_drift_summary": compliance_breakdown,
        "last_run_at": last_run_at,
        "last_run_summary": scheduler_status.get("last_run_summary"),
        "scheduler": scheduler_status,
    }


@router.post("/run-now")
async def run_monitoring_now(
    payload: Optional[RunMonitoringRequest] = Body(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """
    Trigger an immediate continuous screening & compliance drift check.
    Works in both LIGHTWEIGHT_MODE=true (no Redis/Celery) and full Docker mode.
    """
    req = payload or RunMonitoringRequest()

    if req.watchlist_id is not None:
        watchlist = (
            db.query(Watchlist)
            .filter(
                Watchlist.id == req.watchlist_id,
                Watchlist.user_id == current_user.id,
            )
            .first()
        )
        if not watchlist:
            raise HTTPException(status_code=404, detail="Watchlist not found")

    service = ContinuousScreeningService()
    result = await service.run_full_monitoring_cycle(
        user_id=current_user.id,
        watchlist_id=req.watchlist_id,
        include_compliance_drift=req.include_compliance_drift,
        force=req.force,
    )

    return {
        "status": "completed",
        "triggered_by": current_user.email,
        **result,
    }


# Watchlist endpoints
@router.post("/watchlists", response_model=WatchlistResponse)
def create_watchlist(
    watchlist: WatchlistCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create a new watchlist for continuous monitoring."""
    try:
        db_watchlist = Watchlist(
            **watchlist.dict(),
            user_id=current_user.id,
            next_check=datetime.utcnow(),
        )
        db.add(db_watchlist)
        db.commit()
        db.refresh(db_watchlist)

        db_watchlist.monitored_entities_count = 0
        db_watchlist.active_alerts_count = 0

        return db_watchlist
    except HTTPException:
        raise
    except Exception as exc:
        db.rollback()
        logger.error("Failed to create watchlist: %s", exc)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to create watchlist: {type(exc).__name__}: {str(exc)}",
        )


@router.get("/watchlists", response_model=List[WatchlistResponse])
def get_watchlists(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    status: Optional[WatchlistStatus] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get user's watchlists with optional filtering."""
    query = db.query(Watchlist).filter(Watchlist.user_id == current_user.id)

    if status:
        query = query.filter(Watchlist.status == status)

    watchlists = query.offset(skip).limit(limit).all()

    for watchlist in watchlists:
        watchlist.monitored_entities_count = (
            db.query(MonitoredEntity)
            .filter(
                MonitoredEntity.watchlist_id == watchlist.id,
                MonitoredEntity.status == MonitoringStatus.ACTIVE,
            )
            .count()
        )

        watchlist.active_alerts_count = (
            db.query(Alert)
            .filter(
                Alert.watchlist_id == watchlist.id,
                Alert.status.in_([AlertStatus.NEW, AlertStatus.REVIEWED]),
            )
            .count()
        )

    return watchlists


@router.get("/watchlists/{watchlist_id}", response_model=WatchlistResponse)
def get_watchlist(
    watchlist_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get a specific watchlist by ID."""
    watchlist = (
        db.query(Watchlist)
        .filter(
            Watchlist.id == watchlist_id,
            Watchlist.user_id == current_user.id,
        )
        .first()
    )

    if not watchlist:
        raise HTTPException(status_code=404, detail="Watchlist not found")

    watchlist.monitored_entities_count = (
        db.query(MonitoredEntity)
        .filter(
            MonitoredEntity.watchlist_id == watchlist.id,
            MonitoredEntity.status == MonitoringStatus.ACTIVE,
        )
        .count()
    )

    watchlist.active_alerts_count = (
        db.query(Alert)
        .filter(
            Alert.watchlist_id == watchlist.id,
            Alert.status.in_([AlertStatus.NEW, AlertStatus.REVIEWED]),
        )
        .count()
    )

    return watchlist


@router.put("/watchlists/{watchlist_id}", response_model=WatchlistResponse)
def update_watchlist(
    watchlist_id: int,
    watchlist_update: WatchlistUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update a watchlist."""
    watchlist = (
        db.query(Watchlist)
        .filter(
            Watchlist.id == watchlist_id,
            Watchlist.user_id == current_user.id,
        )
        .first()
    )

    if not watchlist:
        raise HTTPException(status_code=404, detail="Watchlist not found")

    update_data = watchlist_update.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(watchlist, field, value)

    watchlist.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(watchlist)

    watchlist.monitored_entities_count = (
        db.query(MonitoredEntity)
        .filter(
            MonitoredEntity.watchlist_id == watchlist.id,
            MonitoredEntity.status == MonitoringStatus.ACTIVE,
        )
        .count()
    )

    watchlist.active_alerts_count = (
        db.query(Alert)
        .filter(
            Alert.watchlist_id == watchlist.id,
            Alert.status.in_([AlertStatus.NEW, AlertStatus.REVIEWED]),
        )
        .count()
    )

    return watchlist


@router.delete("/watchlists/{watchlist_id}")
def delete_watchlist(
    watchlist_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a watchlist and all associated monitored entities and alerts."""
    watchlist = (
        db.query(Watchlist)
        .filter(
            Watchlist.id == watchlist_id,
            Watchlist.user_id == current_user.id,
        )
        .first()
    )

    if not watchlist:
        raise HTTPException(status_code=404, detail="Watchlist not found")

    db.delete(watchlist)
    db.commit()

    return {"message": "Watchlist deleted successfully"}


# Monitored Entity endpoints
@router.post("/watchlists/{watchlist_id}/entities", response_model=MonitoredEntityResponse)
def add_monitored_entity(
    watchlist_id: int,
    entity: MonitoredEntityCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Add an entity to a watchlist for monitoring."""
    watchlist = (
        db.query(Watchlist)
        .filter(
            Watchlist.id == watchlist_id,
            Watchlist.user_id == current_user.id,
        )
        .first()
    )

    if not watchlist:
        raise HTTPException(status_code=404, detail="Watchlist not found")

    db_entity = MonitoredEntity(**entity.dict(), watchlist_id=watchlist_id)
    db.add(db_entity)
    db.commit()
    db.refresh(db_entity)

    return db_entity


@router.get("/watchlists/{watchlist_id}/entities", response_model=List[MonitoredEntityResponse])
def get_monitored_entities(
    watchlist_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    status: Optional[MonitoringStatus] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get monitored entities in a watchlist."""
    watchlist = (
        db.query(Watchlist)
        .filter(
            Watchlist.id == watchlist_id,
            Watchlist.user_id == current_user.id,
        )
        .first()
    )

    if not watchlist:
        raise HTTPException(status_code=404, detail="Watchlist not found")

    query = db.query(MonitoredEntity).filter(MonitoredEntity.watchlist_id == watchlist_id)

    if status:
        query = query.filter(MonitoredEntity.status == status)

    entities = query.offset(skip).limit(limit).all()
    return entities


@router.put("/entities/{entity_id}", response_model=MonitoredEntityResponse)
def update_monitored_entity(
    entity_id: int,
    entity_update: MonitoredEntityUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update a monitored entity."""
    entity = (
        db.query(MonitoredEntity)
        .join(Watchlist)
        .filter(
            MonitoredEntity.id == entity_id,
            Watchlist.user_id == current_user.id,
        )
        .first()
    )

    if not entity:
        raise HTTPException(status_code=404, detail="Monitored entity not found")

    update_data = entity_update.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(entity, field, value)

    db.commit()
    db.refresh(entity)

    return entity


@router.delete("/entities/{entity_id}")
def remove_monitored_entity(
    entity_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Remove an entity from monitoring."""
    entity = (
        db.query(MonitoredEntity)
        .join(Watchlist)
        .filter(
            MonitoredEntity.id == entity_id,
            Watchlist.user_id == current_user.id,
        )
        .first()
    )

    if not entity:
        raise HTTPException(status_code=404, detail="Monitored entity not found")

    db.delete(entity)
    db.commit()

    return {"message": "Entity removed from monitoring"}


# Alert endpoints
@router.get("/alerts", response_model=List[AlertResponse])
def get_alerts(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    status: Optional[AlertStatus] = None,
    severity: Optional[AlertSeverity] = None,
    watchlist_id: Optional[int] = None,
    category: Optional[str] = Query(None, description="Filter by 'sanctions' or 'compliance_drift'"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get sanctions and compliance-drift alerts for the user with optional filtering."""
    query = (
        db.query(Alert)
        .join(Watchlist)
        .filter(
            or_(
                Watchlist.user_id == current_user.id,
                Alert.data_source == COMPLIANCE_DATA_SOURCE,
            )
        )
    )

    if status:
        query = query.filter(Alert.status == status)
    if severity:
        query = query.filter(Alert.severity == severity)
    if watchlist_id:
        query = query.filter(Alert.watchlist_id == watchlist_id)
    if category == "compliance_drift":
        query = query.filter(Alert.data_source == COMPLIANCE_DATA_SOURCE)
    elif category == "sanctions":
        query = query.filter(
            or_(Alert.data_source.is_(None), Alert.data_source != COMPLIANCE_DATA_SOURCE)
        )

    alerts = query.order_by(Alert.triggered_at.desc()).offset(skip).limit(limit).all()
    return [_serialize_alert(a) for a in alerts]


@router.put("/alerts/{alert_id}", response_model=AlertResponse)
def update_alert(
    alert_id: int,
    alert_update: AlertUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update an alert status and add review notes."""
    alert = (
        db.query(Alert)
        .join(Watchlist)
        .filter(
            Alert.id == alert_id,
            or_(
                Watchlist.user_id == current_user.id,
                Alert.data_source == COMPLIANCE_DATA_SOURCE,
            ),
        )
        .first()
    )

    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")

    alert.status = alert_update.status
    if alert_update.review_notes:
        alert.review_notes = alert_update.review_notes
    if alert_update.action_taken:
        alert.action_taken = alert_update.action_taken

    alert.reviewed_by = current_user.id
    alert.reviewed_at = datetime.utcnow()

    if alert_update.status == AlertStatus.ACKNOWLEDGED:
        alert.acknowledged_at = datetime.utcnow()

    db.commit()
    db.refresh(alert)

    return _serialize_alert(alert)
