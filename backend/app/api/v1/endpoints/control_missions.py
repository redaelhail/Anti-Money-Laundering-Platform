from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from typing import List, Optional
from pydantic import BaseModel
from datetime import date, datetime

from app.database import get_db
from app.models.control_mission import Mission, MissionDocument, ActionPlan, MissionStatus, ActionPlanStatus
from app.models.user import User
from app.core.auth import get_current_user
from app.core.permissions import require_analyst_or_above

router = APIRouter()

class MissionCreate(BaseModel):
    entity_id: int
    title: str
    description: Optional[str] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    lead_controller_id: Optional[int] = None

class MissionResponse(BaseModel):
    id: int
    entity_id: int
    title: str
    description: Optional[str]
    status: MissionStatus
    start_date: Optional[date]
    end_date: Optional[date]
    lead_controller_id: Optional[int]
    created_at: datetime
    
    class Config:
        from_attributes = True

class MissionUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[MissionStatus] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    lead_controller_id: Optional[int] = None

class ActionPlanCreate(BaseModel):
    finding: str
    recommendation: str
    legal_basis: Optional[str] = None
    corrective_action: Optional[str] = None
    due_date: Optional[date] = None

class ActionPlanResponse(BaseModel):
    id: int
    mission_id: int
    finding: str
    recommendation: str
    legal_basis: Optional[str]
    corrective_action: Optional[str]
    status: ActionPlanStatus
    due_date: Optional[date]
    completion_date: Optional[date]
    entity_feedback: Optional[str]
    
    class Config:
        from_attributes = True

@router.post("/", response_model=MissionResponse)
def create_mission(
    mission: MissionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_above)
):
    db_mission = Mission(
        entity_id=mission.entity_id,
        title=mission.title,
        description=mission.description,
        start_date=mission.start_date,
        end_date=mission.end_date,
        lead_controller_id=mission.lead_controller_id
    )
    db.add(db_mission)
    db.commit()
    db.refresh(db_mission)
    return db_mission

@router.get("/", response_model=List[MissionResponse])
def get_missions(
    entity_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_above)
):
    query = db.query(Mission)
    if entity_id:
        query = query.filter(Mission.entity_id == entity_id)
    return query.all()

@router.get("/{mission_id}", response_model=MissionResponse)
def get_mission(
    mission_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_above)
):
    mission = db.query(Mission).filter(Mission.id == mission_id).first()
    if not mission:
        raise HTTPException(status_code=404, detail="Mission not found")
    return mission

@router.patch("/{mission_id}", response_model=MissionResponse)
def update_mission(
    mission_id: int,
    mission_update: MissionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_above)
):
    db_mission = db.query(Mission).filter(Mission.id == mission_id).first()
    if not db_mission:
        raise HTTPException(status_code=404, detail="Mission not found")
        
    update_data = mission_update.dict(exclude_unset=True)
    for key, value in update_data.items():
        setattr(db_mission, key, value)
        
    db.commit()
    db.refresh(db_mission)
    return db_mission

@router.post("/{mission_id}/action-plans", response_model=ActionPlanResponse)
def create_action_plan(
    mission_id: int,
    action_plan: ActionPlanCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_above)
):
    db_mission = db.query(Mission).filter(Mission.id == mission_id).first()
    if not db_mission:
        raise HTTPException(status_code=404, detail="Mission not found")
        
    db_action_plan = ActionPlan(
        mission_id=mission_id,
        finding=action_plan.finding,
        recommendation=action_plan.recommendation,
        legal_basis=action_plan.legal_basis,
        corrective_action=action_plan.corrective_action,
        due_date=action_plan.due_date
    )
    db.add(db_action_plan)
    db.commit()
    db.refresh(db_action_plan)
    return db_action_plan

@router.get("/{mission_id}/action-plans", response_model=List[ActionPlanResponse])
def get_action_plans(
    mission_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_above)
):
    return db.query(ActionPlan).filter(ActionPlan.mission_id == mission_id).all()
