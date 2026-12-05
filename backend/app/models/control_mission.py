from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, Text, Enum, Date
from sqlalchemy.orm import relationship
import enum
from datetime import datetime

from app.database import Base

class MissionStatus(str, enum.Enum):
    PLANNED = "PLANNED"
    IN_PROGRESS = "IN_PROGRESS"
    REPORTING = "REPORTING"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"

class Mission(Base):
    __tablename__ = "control_missions"

    id = Column(Integer, primary_key=True, index=True)
    entity_id = Column(Integer, ForeignKey("supervised_entities.id"), nullable=False)
    title = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    status = Column(Enum(MissionStatus), default=MissionStatus.PLANNED)
    
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)
    
    # Controllers assigned to this mission
    lead_controller_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    entity = relationship("SupervisedEntity")
    lead_controller = relationship("User", foreign_keys=[lead_controller_id])
    documents = relationship("MissionDocument", back_populates="mission", cascade="all, delete-orphan")
    action_plans = relationship("ActionPlan", back_populates="mission", cascade="all, delete-orphan")

class MissionDocument(Base):
    __tablename__ = "mission_documents"

    id = Column(Integer, primary_key=True, index=True)
    mission_id = Column(Integer, ForeignKey("control_missions.id"), nullable=False)
    title = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    document_type = Column(String, nullable=False) # e.g., 'MISSION_LETTER', 'FRAMING_NOTE', 'PROVISIONAL_REPORT', 'FINAL_REPORT', 'EVIDENCE'
    file_url = Column(String, nullable=True)
    
    is_requested_from_entity = Column(Boolean, default=False)
    is_received = Column(Boolean, default=False)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    mission = relationship("Mission", back_populates="documents")

class ActionPlanStatus(str, enum.Enum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    OVERDUE = "OVERDUE"

class ActionPlan(Base):
    __tablename__ = "mission_action_plans"

    id = Column(Integer, primary_key=True, index=True)
    mission_id = Column(Integer, ForeignKey("control_missions.id"), nullable=False)
    finding = Column(Text, nullable=False)
    recommendation = Column(Text, nullable=False)
    legal_basis = Column(String, nullable=True)
    
    corrective_action = Column(Text, nullable=True)
    status = Column(Enum(ActionPlanStatus), default=ActionPlanStatus.PENDING)
    
    due_date = Column(Date, nullable=True)
    completion_date = Column(Date, nullable=True)
    
    entity_feedback = Column(Text, nullable=True)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    mission = relationship("Mission", back_populates="action_plans")
