from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, JSON
from sqlalchemy.orm import relationship
from app.database import Base


class AgentChatSession(Base):
    __tablename__ = "agent_chat_sessions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(255), nullable=False, default="New Investigation")
    focused_entity_id = Column(String(255), nullable=True)
    focused_entity_name = Column(String(255), nullable=True)
    focused_entity_data = Column(JSON, nullable=True)
    session_entities = Column(JSON, nullable=True, default=dict)
    last_search_history_id = Column(
        Integer, ForeignKey("search_history.id", ondelete="SET NULL"), nullable=True
    )
    status = Column(String(50), nullable=False, default="active")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    user = relationship("User")
    messages = relationship(
        "AgentChatMessage",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="AgentChatMessage.created_at.asc()",
    )


class AgentChatMessage(Base):
    __tablename__ = "agent_chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(
        Integer, ForeignKey("agent_chat_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role = Column(String(32), nullable=False)  # "user" | "assistant"
    content = Column(Text, nullable=False)
    reasoning_summary = Column(Text, nullable=True)
    tool_calls_trace = Column(JSON, nullable=True)  # Step-by-step agent tool invocations
    entities = Column(JSON, nullable=True)  # Rich entity dossiers referenced in this turn
    actions_taken = Column(JSON, nullable=True)  # Compliance actions executed (watchlist, blacklist, note, pdf)
    suggested_followups = Column(JSON, nullable=True)  # Contextual follow-up prompts
    token_usage = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    session = relationship("AgentChatSession", back_populates="messages")
