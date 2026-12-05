from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text, ForeignKey, Enum, JSON, Float
from sqlalchemy.orm import relationship
from app.database import Base
from datetime import datetime
import enum

class AlertStatus(str, enum.Enum):
    NEW = "new"
    REVIEWED = "reviewed"
    ACKNOWLEDGED = "acknowledged"
    DISMISSED = "dismissed"
    ESCALATED = "escalated"

class AlertSeverity(str, enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

class AlertType(str, enum.Enum):
    NEW_MATCH = "new_match"
    SCORE_INCREASE = "score_increase"
    STATUS_CHANGE = "status_change"
    DATA_UPDATE = "data_update"

class Alert(Base):
    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, index=True)
    watchlist_id = Column(Integer, ForeignKey("watchlists.id"), nullable=False)
    monitored_entity_id = Column(Integer, ForeignKey("monitored_entities.id"), nullable=False)
    
    # Alert details
    alert_type = Column(Enum(AlertType), nullable=False)
    severity = Column(Enum(AlertSeverity), default=AlertSeverity.MEDIUM)
    status = Column(Enum(AlertStatus), default=AlertStatus.NEW)
    
    # Match information
    matched_entity_name = Column(String, nullable=False)
    match_score = Column(Float, nullable=False)
    previous_score = Column(Float)  # For score increase alerts
    
    # Sanctions/PEP details
    sanctions_data = Column(JSON)  # Complete data from the sanctions list
    data_source = Column(String)  # Which sanctions list matched
    list_type = Column(String)  # sanctions, pep, adverse_media, etc.
    
    # Alert content
    title = Column(String, nullable=False)
    description = Column(Text)
    risk_assessment = Column(Text)
    
    # Timestamps
    triggered_at = Column(DateTime, default=datetime.utcnow)
    reviewed_at = Column(DateTime)
    acknowledged_at = Column(DateTime)
    
    # User actions
    reviewed_by = Column(Integer, ForeignKey("users.id"))
    review_notes = Column(Text)
    action_taken = Column(String)
    
    # Notification tracking
    email_sent = Column(Boolean, default=False)
    email_sent_at = Column(DateTime)
    
    # Relationships
    watchlist = relationship("Watchlist", back_populates="alerts")
    monitored_entity = relationship("MonitoredEntity", back_populates="alerts")
    reviewer = relationship("User", foreign_keys=[reviewed_by])