from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text, ForeignKey, Enum
from sqlalchemy.orm import relationship
from app.database import Base
from datetime import datetime
import enum

class WatchlistStatus(str, enum.Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    DISABLED = "disabled"

class WatchlistType(str, enum.Enum):
    SANCTIONS = "sanctions"
    PEP = "pep"
    ADVERSE_MEDIA = "adverse_media"
    CUSTOM = "custom"

class Watchlist(Base):
    __tablename__ = "watchlists"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    description = Column(Text)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(Enum(WatchlistStatus), default=WatchlistStatus.ACTIVE)
    watchlist_type = Column(Enum(WatchlistType), default=WatchlistType.SANCTIONS)
    
    # Monitoring settings
    check_frequency_hours = Column(Integer, default=24)  # How often to check (in hours)
    last_checked = Column(DateTime)
    next_check = Column(DateTime)
    
    # Notification settings
    email_notifications = Column(Boolean, default=True)
    alert_threshold = Column(Integer, default=70)  # Minimum score to trigger alert
    
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    user = relationship("User", back_populates="watchlists")
    monitored_entities = relationship("MonitoredEntity", back_populates="watchlist", cascade="all, delete-orphan")
    alerts = relationship("Alert", back_populates="watchlist")