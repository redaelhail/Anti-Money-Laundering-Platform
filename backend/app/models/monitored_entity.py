from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text, ForeignKey, Enum, JSON
from sqlalchemy.orm import relationship
from app.database import Base
from datetime import datetime
import enum

class MonitoringStatus(str, enum.Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    REMOVED = "removed"

class EntityType(str, enum.Enum):
    PERSON = "person"
    ORGANIZATION = "organization"
    VESSEL = "vessel"
    OTHER = "other"

class MonitoredEntity(Base):
    __tablename__ = "monitored_entities"

    id = Column(Integer, primary_key=True, index=True)
    watchlist_id = Column(Integer, ForeignKey("watchlists.id"), nullable=False)
    
    # Entity identification
    name = Column(String, nullable=False)
    entity_type = Column(Enum(EntityType), default=EntityType.PERSON)
    
    # Additional identifiers for better matching
    aliases = Column(JSON)  # List of alternative names
    birth_date = Column(String)  # For persons
    nationality = Column(String)
    country = Column(String)
    passport_number = Column(String)
    national_id = Column(String)
    registration_number = Column(String)  # For organizations
    
    # Monitoring settings
    status = Column(Enum(MonitoringStatus), default=MonitoringStatus.ACTIVE)
    exact_match_only = Column(Boolean, default=False)
    minimum_score = Column(Integer, default=70)
    
    # Tracking
    added_at = Column(DateTime, default=datetime.utcnow)
    last_checked = Column(DateTime)
    last_match_score = Column(Integer)
    total_alerts = Column(Integer, default=0)
    
    # Additional metadata
    notes = Column(Text)
    tags = Column(JSON)  # User-defined tags for organization
    
    # Relationships
    watchlist = relationship("Watchlist", back_populates="monitored_entities")
    alerts = relationship("Alert", back_populates="monitored_entity")