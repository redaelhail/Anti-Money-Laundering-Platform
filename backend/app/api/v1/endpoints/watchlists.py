from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import List, Optional
from pydantic import BaseModel, Field
from datetime import datetime

from app.database import get_db
from app.core.auth import get_current_user
from app.models import User, Watchlist, MonitoredEntity, Alert
from app.models.watchlist import WatchlistStatus, WatchlistType
from app.models.monitored_entity import MonitoringStatus, EntityType
from app.models.alert import AlertStatus, AlertSeverity, AlertType

router = APIRouter()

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

    class Config:
        from_attributes = True

class AlertUpdate(BaseModel):
    status: AlertStatus
    review_notes: Optional[str] = None
    action_taken: Optional[str] = None

# Watchlist endpoints
@router.post("/watchlists", response_model=WatchlistResponse)
def create_watchlist(
    watchlist: WatchlistCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Create a new watchlist for continuous monitoring."""
    db_watchlist = Watchlist(
        **watchlist.dict(),
        user_id=current_user.id
    )
    db.add(db_watchlist)
    db.commit()
    db.refresh(db_watchlist)
    
    # Add counts for response
    db_watchlist.monitored_entities_count = 0
    db_watchlist.active_alerts_count = 0
    
    return db_watchlist

@router.get("/watchlists", response_model=List[WatchlistResponse])
def get_watchlists(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    status: Optional[WatchlistStatus] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get user's watchlists with optional filtering."""
    query = db.query(Watchlist).filter(Watchlist.user_id == current_user.id)
    
    if status:
        query = query.filter(Watchlist.status == status)
    
    watchlists = query.offset(skip).limit(limit).all()
    
    # Add counts for each watchlist
    for watchlist in watchlists:
        watchlist.monitored_entities_count = db.query(MonitoredEntity).filter(
            MonitoredEntity.watchlist_id == watchlist.id,
            MonitoredEntity.status == MonitoringStatus.ACTIVE
        ).count()
        
        watchlist.active_alerts_count = db.query(Alert).filter(
            Alert.watchlist_id == watchlist.id,
            Alert.status.in_([AlertStatus.NEW, AlertStatus.REVIEWED])
        ).count()
    
    return watchlists

@router.get("/watchlists/{watchlist_id}", response_model=WatchlistResponse)
def get_watchlist(
    watchlist_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get a specific watchlist by ID."""
    watchlist = db.query(Watchlist).filter(
        Watchlist.id == watchlist_id,
        Watchlist.user_id == current_user.id
    ).first()
    
    if not watchlist:
        raise HTTPException(status_code=404, detail="Watchlist not found")
    
    # Add counts
    watchlist.monitored_entities_count = db.query(MonitoredEntity).filter(
        MonitoredEntity.watchlist_id == watchlist.id,
        MonitoredEntity.status == MonitoringStatus.ACTIVE
    ).count()
    
    watchlist.active_alerts_count = db.query(Alert).filter(
        Alert.watchlist_id == watchlist.id,
        Alert.status.in_([AlertStatus.NEW, AlertStatus.REVIEWED])
    ).count()
    
    return watchlist

@router.put("/watchlists/{watchlist_id}", response_model=WatchlistResponse)
def update_watchlist(
    watchlist_id: int,
    watchlist_update: WatchlistUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Update a watchlist."""
    watchlist = db.query(Watchlist).filter(
        Watchlist.id == watchlist_id,
        Watchlist.user_id == current_user.id
    ).first()
    
    if not watchlist:
        raise HTTPException(status_code=404, detail="Watchlist not found")
    
    update_data = watchlist_update.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(watchlist, field, value)
    
    watchlist.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(watchlist)
    
    # Add counts
    watchlist.monitored_entities_count = db.query(MonitoredEntity).filter(
        MonitoredEntity.watchlist_id == watchlist.id,
        MonitoredEntity.status == MonitoringStatus.ACTIVE
    ).count()
    
    watchlist.active_alerts_count = db.query(Alert).filter(
        Alert.watchlist_id == watchlist.id,
        Alert.status.in_([AlertStatus.NEW, AlertStatus.REVIEWED])
    ).count()
    
    return watchlist

@router.delete("/watchlists/{watchlist_id}")
def delete_watchlist(
    watchlist_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Delete a watchlist and all associated monitored entities and alerts."""
    watchlist = db.query(Watchlist).filter(
        Watchlist.id == watchlist_id,
        Watchlist.user_id == current_user.id
    ).first()
    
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
    current_user: User = Depends(get_current_user)
):
    """Add an entity to a watchlist for monitoring."""
    # Verify watchlist exists and belongs to user
    watchlist = db.query(Watchlist).filter(
        Watchlist.id == watchlist_id,
        Watchlist.user_id == current_user.id
    ).first()
    
    if not watchlist:
        raise HTTPException(status_code=404, detail="Watchlist not found")
    
    db_entity = MonitoredEntity(
        **entity.dict(),
        watchlist_id=watchlist_id
    )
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
    current_user: User = Depends(get_current_user)
):
    """Get monitored entities in a watchlist."""
    # Verify watchlist exists and belongs to user
    watchlist = db.query(Watchlist).filter(
        Watchlist.id == watchlist_id,
        Watchlist.user_id == current_user.id
    ).first()
    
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
    current_user: User = Depends(get_current_user)
):
    """Update a monitored entity."""
    # Verify entity exists and belongs to user's watchlist
    entity = db.query(MonitoredEntity).join(Watchlist).filter(
        MonitoredEntity.id == entity_id,
        Watchlist.user_id == current_user.id
    ).first()
    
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
    current_user: User = Depends(get_current_user)
):
    """Remove an entity from monitoring."""
    # Verify entity exists and belongs to user's watchlist
    entity = db.query(MonitoredEntity).join(Watchlist).filter(
        MonitoredEntity.id == entity_id,
        Watchlist.user_id == current_user.id
    ).first()
    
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
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get alerts for user's watchlists with optional filtering."""
    query = db.query(Alert).join(Watchlist).filter(Watchlist.user_id == current_user.id)
    
    if status:
        query = query.filter(Alert.status == status)
    if severity:
        query = query.filter(Alert.severity == severity)
    if watchlist_id:
        query = query.filter(Alert.watchlist_id == watchlist_id)
    
    alerts = query.order_by(Alert.triggered_at.desc()).offset(skip).limit(limit).all()
    return alerts

@router.put("/alerts/{alert_id}", response_model=AlertResponse)
def update_alert(
    alert_id: int,
    alert_update: AlertUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Update an alert status and add review notes."""
    # Verify alert exists and belongs to user's watchlist
    alert = db.query(Alert).join(Watchlist).filter(
        Alert.id == alert_id,
        Watchlist.user_id == current_user.id
    ).first()
    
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
    
    return alert