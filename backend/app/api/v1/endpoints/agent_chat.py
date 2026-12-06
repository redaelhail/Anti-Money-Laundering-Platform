"""
API Endpoints for Conversational AI Sanctions & PEP Investigation Sessions.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.permissions import require_analyst_or_above
from app.database import SessionLocal, get_db
from app.models.agent_chat import AgentChatMessage, AgentChatSession
from app.models.user import User
from app.services.compliance_chat_agent import compliance_chat_agent_service

logger = logging.getLogger(__name__)
router = APIRouter()


class CreateSessionRequest(BaseModel):
    title: Optional[str] = None
    focused_entity: Optional[Dict[str, Any]] = None
    initial_message: Optional[str] = None


class UpdateSessionRequest(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=255)
    focused_entity_id: Optional[str] = None


class SendMessageRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    pin_entity: Optional[Dict[str, Any]] = None


@router.get("/sessions")
async def list_chat_sessions(
    limit: int = 40,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_above),
) -> Dict[str, Any]:
    """List persistent investigation chat sessions for the current analyst."""
    sessions = (
        db.query(AgentChatSession)
        .filter(AgentChatSession.user_id == current_user.id)
        .order_by(AgentChatSession.updated_at.desc())
        .limit(max(1, min(limit, 100)))
        .all()
    )

    session_ids = [s.id for s in sessions]
    counts_by_id: Dict[int, int] = {}
    if session_ids:
        rows = (
            db.query(AgentChatMessage.session_id, func.count(AgentChatMessage.id))
            .filter(AgentChatMessage.session_id.in_(session_ids))
            .group_by(AgentChatMessage.session_id)
            .all()
        )
        counts_by_id = {sid: cnt for sid, cnt in rows}

    items = []
    for s in sessions:
        summary = compliance_chat_agent_service._serialize_session_summary(s)
        summary["message_count"] = counts_by_id.get(s.id, 0)
        summary["entity_count"] = len(s.session_entities or {})
        items.append(summary)

    return {"items": items, "total": len(items)}


@router.post("/sessions")
async def create_chat_session(
    payload: CreateSessionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_above),
) -> Dict[str, Any]:
    """Create a new AI investigation session, optionally pre-focused on a specific person/entity."""
    focused_ent = payload.focused_entity if isinstance(payload.focused_entity, dict) else None
    ent_id = str(focused_ent.get("id")) if focused_ent and focused_ent.get("id") else None
    ent_name = (
        (focused_ent.get("caption") or focused_ent.get("name")) if focused_ent else None
    )

    default_title = (
        payload.title
        or (f"Investigation: {ent_name}"[:90] if ent_name else "New Investigation")
    )

    session_entities = {ent_id: focused_ent} if (ent_id and focused_ent) else {}

    session_obj = AgentChatSession(
        user_id=current_user.id,
        title=default_title,
        focused_entity_id=ent_id,
        focused_entity_name=ent_name,
        focused_entity_data=focused_ent,
        session_entities=session_entities,
        status="active",
    )
    db.add(session_obj)
    db.commit()
    db.refresh(session_obj)

    if ent_id and focused_ent:
        compliance_chat_agent_service._ensure_search_history(
            db, session_obj, current_user, ent_name or ent_id, [focused_ent]
        )
        db.refresh(session_obj)

    return {
        "session": compliance_chat_agent_service._serialize_session_summary(session_obj),
        "messages": [],
        "focused_entity": session_obj.focused_entity_data,
        "session_entities": list(session_entities.values()),
    }


@router.get("/sessions/{session_id}")
async def get_chat_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_above),
) -> Dict[str, Any]:
    """Load full conversation thread and discovered entity dossiers."""
    session_obj = (
        db.query(AgentChatSession)
        .filter(
            AgentChatSession.id == session_id,
            AgentChatSession.user_id == current_user.id,
        )
        .first()
    )
    if not session_obj:
        raise HTTPException(status_code=404, detail="Investigation session not found")

    messages = [
        compliance_chat_agent_service._serialize_message(m) for m in session_obj.messages
    ]
    session_entities = list((session_obj.session_entities or {}).values())

    return {
        "session": compliance_chat_agent_service._serialize_session_summary(session_obj),
        "messages": messages,
        "focused_entity": session_obj.focused_entity_data,
        "session_entities": session_entities,
    }


@router.patch("/sessions/{session_id}")
async def update_chat_session(
    session_id: int,
    payload: UpdateSessionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_above),
) -> Dict[str, Any]:
    """Rename an investigation session or switch the active dossier entity."""
    session_obj = (
        db.query(AgentChatSession)
        .filter(
            AgentChatSession.id == session_id,
            AgentChatSession.user_id == current_user.id,
        )
        .first()
    )
    if not session_obj:
        raise HTTPException(status_code=404, detail="Investigation session not found")

    if payload.title is not None:
        session_obj.title = payload.title.strip()

    if payload.focused_entity_id is not None:
        ent_map = session_obj.session_entities or {}
        ent = ent_map.get(payload.focused_entity_id)
        if ent:
            session_obj.focused_entity_id = payload.focused_entity_id
            session_obj.focused_entity_name = ent.get("caption") or ent.get("name")
            session_obj.focused_entity_data = ent

    session_obj.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(session_obj)

    return {
        "session": compliance_chat_agent_service._serialize_session_summary(session_obj),
        "focused_entity": session_obj.focused_entity_data,
    }


@router.delete("/sessions/{session_id}")
async def delete_chat_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_above),
) -> Dict[str, Any]:
    """Delete an investigation session and all its messages."""
    session_obj = (
        db.query(AgentChatSession)
        .filter(
            AgentChatSession.id == session_id,
            AgentChatSession.user_id == current_user.id,
        )
        .first()
    )
    if not session_obj:
        raise HTTPException(status_code=404, detail="Investigation session not found")

    db.delete(session_obj)
    db.commit()
    return {"status": "deleted", "id": session_id}


@router.post("/sessions/{session_id}/messages")
async def send_chat_message(
    session_id: int,
    payload: SendMessageRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_above),
) -> Dict[str, Any]:
    """Execute a multi-step AI investigation turn and return the structured response."""
    session_obj = (
        db.query(AgentChatSession)
        .filter(
            AgentChatSession.id == session_id,
            AgentChatSession.user_id == current_user.id,
        )
        .first()
    )
    if not session_obj:
        raise HTTPException(status_code=404, detail="Investigation session not found")

    try:
        return await compliance_chat_agent_service.process_user_message(
            db=db,
            session_obj=session_obj,
            user=current_user,
            user_message=payload.message,
            pin_entity=payload.pin_entity,
        )
    except ValueError as ve:
        raise HTTPException(status_code=503, detail=str(ve))
    except Exception as e:
        logger.error(f"Agent chat error in session {session_id}: {e}", exc_info=True)
        raise HTTPException(status_code=502, detail=f"AI Investigator error: {str(e)}")


@router.post("/sessions/{session_id}/stream")
async def stream_chat_message(
    session_id: int,
    payload: SendMessageRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_above),
) -> StreamingResponse:
    """
    Stream live agent tool calls, entity dossier discoveries, and compliance actions via SSE.
    """
    exists = (
        db.query(AgentChatSession.id)
        .filter(
            AgentChatSession.id == session_id,
            AgentChatSession.user_id == current_user.id,
        )
        .first()
    )
    if not exists:
        raise HTTPException(status_code=404, detail="Investigation session not found")

    user_id = current_user.id

    async def event_generator():
        queue: asyncio.Queue[Optional[Dict[str, Any]]] = asyncio.Queue()

        async def push_event(evt: Dict[str, Any]) -> None:
            await queue.put(evt)

        async def run_agent_task() -> None:
            local_db = SessionLocal()
            try:
                s_obj = (
                    local_db.query(AgentChatSession)
                    .filter(
                        AgentChatSession.id == session_id,
                        AgentChatSession.user_id == user_id,
                    )
                    .first()
                )
                u_obj = local_db.query(User).filter(User.id == user_id).first()
                if not s_obj or not u_obj:
                    await queue.put({"type": "error", "message": "Session or user not found"})
                    return

                await compliance_chat_agent_service.process_user_message(
                    db=local_db,
                    session_obj=s_obj,
                    user=u_obj,
                    user_message=payload.message,
                    pin_entity=payload.pin_entity,
                    on_event=push_event,
                )
            except Exception as err:
                logger.error(f"SSE agent task error: {err}", exc_info=True)
                await queue.put({"type": "error", "message": str(err)})
            finally:
                local_db.close()
                await queue.put(None)

        task = asyncio.create_task(run_agent_task())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
