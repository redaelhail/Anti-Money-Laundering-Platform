"""
Conversational Compliance & Sanctions Investigation AI Agent.

Provides multi-turn, tool-augmented investigations over sanctions & PEP databases,
full entity dossiers, identity/false-positive disambiguation, network exploration,
and direct compliance actions (Watchlist, Blacklist, Audit Notes, LBC/FT PDF Attestations).
"""

from __future__ import annotations

import json
import logging
import re
import time
import unicodedata
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from typing import Any, Awaitable, Callable, Dict, List, Optional

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.agent_chat import AgentChatMessage, AgentChatSession
from app.models.alert import Alert
from app.models.audit_log import AuditLog
from app.models.monitored_entity import EntityType, MonitoredEntity, MonitoringStatus
from app.models.search_history import SearchHistory
from app.models.search_notes import SearchNote
from app.models.starred_entity import StarredEntity
from app.models.user import User
from app.models.watchlist import Watchlist, WatchlistStatus, WatchlistType
from app.services.moroccan_entities import moroccan_entities_service

logger = logging.getLogger(__name__)

EventCallback = Optional[Callable[[Dict[str, Any]], Awaitable[None]]]

FALLBACK_NIM_MODELS = [
    "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "nvidia/nemotron-3-ultra-550b-a55b",
    "nvidia/nemotron-3.5-lightning-30b-a3b",
]


def _norm(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped.lower()).strip()


def _name_similarity(a: str, b: str) -> float:
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    direct = SequenceMatcher(None, na, nb).ratio()
    ta = sorted(na.split())
    tb = sorted(nb.split())
    token_sorted = SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio()
    return round(max(direct, token_sorted), 3)


INVESTIGATOR_SYSTEM_PROMPT = """You are **Sonar Investigator**, the senior AI Sanctions, PEP & AML Compliance Agent inside **Atlas Sonar**.

Unlike a simple keyword search box, you conduct real **interactive compliance investigations** with the analyst:
- You search official international sanctions (OFAC, EU, UN, UK HMT, INTERPOL) and regional PEP registries (including Moroccan TAFRA / Parliamentary / Government PEPs).
- You retrieve and discuss **complete person/entity dossiers**: full names, Arabic/Latin aliases, birth dates & places, nationalities, passports/IDs, political mandates, positions held, sanctions programs, Official Notes, data sources, and internal firm history (prior notes, blacklist status, active watchlists).
- You help the analyst **disambiguate homonyms & false positives** by comparing their client's KYC details (age/birth year, city, nationality, profession, CIN/passport) against every candidate's attributes.
- You explore **associates, family members, and connected organizations** when asked about a person's network or background.
- When instructed by the analyst, you execute **real compliance actions** directly:
  1. `add_entity_to_watchlist` — enroll the entity into Continuous Screening.
  2. `blacklist_entity` — add a confirmed/high-risk target to the firm's Blacklist.
  3. `save_compliance_note` — log an auditable compliance observation / risk assessment.
  4. `prepare_lbc_ft_attestation` — prepare a 1-click official French LBC/FT Compliance Certificate (PDF) with the appropriate regulatory disposition (`CONFORME`, `FAUX_POSITIF`, `EN_COURS`, or `MATCH_CONFIRME`).

Guidelines for your responses:
1. **Always ground facts in tool outputs.** Never invent dates of birth, passport numbers, sanctions listings, or positions that are not in the retrieved dossier. If a field (e.g. exact birth date or passport number) is missing from official records, explicitly note that it is *not recorded in the source lists* and advise what KYC evidence to verify.
2. **Proactively inspect dossiers.** When the user asks about a person (or follows up with "tell me more about him", "why is she flagged?", "what positions did he hold?"), call `get_entity_full_dossier` (and `search_sanctions_database` if not yet searched) so you have all aliases, notes, positions, and internal compliance status.
3. **Pass clean names to `search_sanctions_database`.** Strip phrases like "born in 1968", "from Rabat", or "politician" from the `query` string — put only the person/company name in `query`, and verify those extra details using the returned candidates or `compare_client_identity`.
4. **Respond conversationally like an expert compliance co-investigator** in the **same language as the user** (English, French, or Arabic). Use clear Markdown formatting (concise sections, bullet points, bold key attributes, and clear compliance recommendations such as *Standard Due Diligence*, *Enhanced Due Diligence (EDD)*, *False Positive Clearance*, or *Immediate Escalation / Asset Freeze*).
5. **Only execute write actions** (`add_entity_to_watchlist`, `blacklist_entity`, `save_compliance_note`, `prepare_lbc_ft_attestation`) when the user asks you to take that action (e.g., "add him to watchlist", "blacklist this entity", "log a note that DOB doesn't match", "generate a false positive LBC/FT attestation").
"""


AGENT_TOOLS_SCHEMA: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_sanctions_database",
            "description": (
                "Search consolidated international sanctions (OFAC, UN, EU, UK) and PEP registries "
                "(including Moroccan PEPs). Pass ONLY the clean person or organization name in `query`."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Clean person or entity name (e.g. 'Aziz Akhannouch' or 'Vladimir Putin'). Do NOT include birth years or roles here.",
                    },
                    "schema": {
                        "type": "string",
                        "enum": ["Person", "Company", "Organization", "LegalEntity"],
                        "description": "Optional entity type filter.",
                    },
                    "countries": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional ISO-2 country codes (e.g. ['ma'], ['ru'], ['ir']).",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Max candidates to return (default 10, max 20).",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_entity_full_dossier",
            "description": (
                "Retrieve the complete biographical/corporate dossier for a specific entity_id, "
                "including all aliases, birth dates/places, nationalities, positions, sanctions notes, "
                "source datasets, PLUS internal Atlas Sonar status (blacklist, prior analyst notes, watchlists)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "entity_id": {
                        "type": "string",
                        "description": "Exact entity ID from search results or session context.",
                    }
                },
                "required": ["entity_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_client_identity",
            "description": (
                "Compare the user's client KYC details (name, birth date/year, birthplace, nationality, role, ID) "
                "against a specific watchlist entity_id to evaluate true match vs. homonym / false positive."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "entity_id": {
                        "type": "string",
                        "description": "Watchlist entity ID to compare against.",
                    },
                    "client_name": {
                        "type": "string",
                        "description": "Client name provided by the analyst.",
                    },
                    "client_birth_date": {
                        "type": "string",
                        "description": "Client birth date or birth year (e.g. '1975' or '1975-06-14').",
                    },
                    "client_birth_place": {
                        "type": "string",
                        "description": "Client city or place of birth.",
                    },
                    "client_nationality": {
                        "type": "string",
                        "description": "Client nationality or country code (e.g. 'Morocco' or 'ma').",
                    },
                    "client_role": {
                        "type": "string",
                        "description": "Client occupation, title, or company.",
                    },
                    "client_id_number": {
                        "type": "string",
                        "description": "Client passport, CIN, or registration number if provided.",
                    },
                },
                "required": ["entity_id", "client_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "explore_entity_network",
            "description": (
                "Inspect family relations, known associates, employers/organizations, political party, "
                "and related entities in the database for a given entity_id."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "entity_id": {
                        "type": "string",
                        "description": "Entity ID whose network and associates should be explored.",
                    }
                },
                "required": ["entity_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_entity_to_watchlist",
            "description": (
                "Add an entity to Continuous Screening monitoring (Watchlist). "
                "Call ONLY when the user asks to monitor or add the entity to a watchlist."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "entity_id": {
                        "type": "string",
                        "description": "Entity ID to add to continuous monitoring.",
                    },
                    "watchlist_name": {
                        "type": "string",
                        "description": "Optional watchlist name (defaults to 'AI Investigator Watchlist').",
                    },
                    "notes": {
                        "type": "string",
                        "description": "Monitoring rationale or compliance notes.",
                    },
                },
                "required": ["entity_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "blacklist_entity",
            "description": (
                "Add an entity to the firm's Blacklist (confirmed risk / prohibited counterparty). "
                "Call ONLY when the user explicitly asks to blacklist or block the entity."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "entity_id": {
                        "type": "string",
                        "description": "Entity ID to blacklist.",
                    },
                    "risk_level": {
                        "type": "string",
                        "enum": ["HIGH", "MEDIUM", "LOW"],
                        "description": "Assessed risk level (default HIGH).",
                    },
                    "reason": {
                        "type": "string",
                        "description": "Compliance justification for blacklisting.",
                    },
                },
                "required": ["entity_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_compliance_note",
            "description": (
                "Save an official, auditable compliance note and risk assessment on an entity. "
                "Call when the user asks to record a note, observation, or review decision."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "entity_id": {
                        "type": "string",
                        "description": "Entity ID the note applies to.",
                    },
                    "note_text": {
                        "type": "string",
                        "description": "Detailed compliance note to store in the audit record.",
                    },
                    "risk_assessment": {
                        "type": "string",
                        "enum": ["HIGH", "MEDIUM", "LOW", "FALSE_POSITIVE"],
                        "description": "Risk classification.",
                    },
                    "action_taken": {
                        "type": "string",
                        "description": "Action taken (e.g. 'ENHANCED_DUE_DILIGENCE', 'CLEARED_FALSE_POSITIVE', 'ESCALATED').",
                    },
                },
                "required": ["entity_id", "note_text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "prepare_lbc_ft_attestation",
            "description": (
                "Prepare a 1-click official French LBC/FT Compliance Certificate (Attestation de Filtrage PDF) "
                "for the current screening/entity. Call when the user asks for an attestation, PDF report, or certificate."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "decision": {
                        "type": "string",
                        "enum": ["CONFORME", "FAUX_POSITIF", "EN_COURS", "MATCH_CONFIRME"],
                        "description": "Regulatory compliance disposition.",
                    },
                    "justification": {
                        "type": "string",
                        "description": "Formal analyst/agent justification printed on the certificate.",
                    },
                    "entity_identifier": {
                        "type": "string",
                        "description": "Optional CIN, Passport, RC, or ICE identifier.",
                    },
                    "entity_id": {
                        "type": "string",
                        "description": "Optional target entity ID if linked to a specific match.",
                    },
                },
                "required": ["decision", "justification"],
            },
        },
    },
]


TOOL_LABELS: Dict[str, str] = {
    "search_sanctions_database": "Searching Sanctions & PEP Registries",
    "get_entity_full_dossier": "Inspecting Full Entity Dossier & Internal History",
    "compare_client_identity": "Running KYC Identity & False-Positive Verification",
    "explore_entity_network": "Mapping Associates, Family & Institutional Network",
    "add_entity_to_watchlist": "Enrolling Entity in Continuous Screening Watchlist",
    "blacklist_entity": "Adding Entity to Compliance Blacklist",
    "save_compliance_note": "Recording Auditable Compliance Note",
    "prepare_lbc_ft_attestation": "Preparing Official LBC/FT Attestation (PDF)",
}


def _compact_entity_summary(entity: Dict[str, Any]) -> Dict[str, Any]:
    props = entity.get("properties") or {}

    def _vals(keys: List[str], cap: int = 5) -> List[str]:
        out: List[str] = []
        seen = set()
        for k in keys:
            raw = props.get(k)
            items = raw if isinstance(raw, list) else ([raw] if raw else [])
            for item in items:
                s = str(item).strip()
                if s and s not in seen:
                    seen.add(s)
                    out.append(s[:160])
                if len(out) >= cap:
                    return out
        return out

    topics = _vals(["topics"], 6)
    is_sanctioned = any("sanction" in t.lower() for t in topics)
    is_pep = any("pep" in t.lower() for t in topics)

    return {
        "id": entity.get("id"),
        "caption": entity.get("caption") or (_vals(["name"], 1) or ["Unknown"])[0],
        "schema": entity.get("schema", "Person"),
        "score": entity.get("score"),
        "risk_level": entity.get("risk_level")
        or ("HIGH" if is_sanctioned else "MEDIUM" if is_pep else "LOW"),
        "is_sanctioned": is_sanctioned,
        "is_pep": is_pep,
        "topics": topics,
        "datasets": (entity.get("datasets") or [])[:8],
        "birthDate": _vals(["birthDate"], 3),
        "birthPlace": _vals(["birthPlace"], 3),
        "nationality": _vals(["nationality", "citizenship", "country"], 5),
        "position": _vals(["position", "title", "role"], 6),
        "aliases": _vals(["alias", "weakAlias", "previousName"], 8),
        "idNumbers": _vals(["passportNumber", "idNumber", "registrationNumber", "taxNumber"], 4),
        "notes": _vals(["notes", "summary"], 2),
    }


def _build_full_dossier_payload(entity: Dict[str, Any]) -> Dict[str, Any]:
    props = entity.get("properties") or {}
    clean_props: Dict[str, Any] = {}
    for k, v in props.items():
        if not v:
            continue
        if isinstance(v, list):
            clean_props[k] = [str(x)[:500] for x in v[:15] if x is not None]
        else:
            clean_props[k] = str(v)[:500]

    return {
        "id": entity.get("id"),
        "caption": entity.get("caption") or (clean_props.get("name") or ["Unknown"])[0],
        "schema": entity.get("schema", "Person"),
        "datasets": entity.get("datasets") or [],
        "first_seen": entity.get("first_seen"),
        "last_seen": entity.get("last_seen"),
        "last_change": entity.get("last_change"),
        "risk_level": entity.get("risk_level"),
        "recommended_action": entity.get("recommended_action"),
        "properties": clean_props,
    }


class ComplianceChatAgentService:
    """Stateful multi-turn, multi-tool Sanctions & PEP Investigation Agent."""

    def __init__(self) -> None:
        self.base_url = settings.NVIDIA_BASE_URL.rstrip("/")

    def _get_api_key(self) -> str:
        key = (settings.NVIDIA_API_KEY or "").strip().strip('"').strip("'")
        if not key:
            raise ValueError(
                "NVIDIA_API_KEY is not configured. Please ensure NVIDIA_API_KEY is set in your .env and passed to the backend container."
            )
        return key

    def _candidate_models(self) -> List[str]:
        configured = (settings.NVIDIA_MODEL or "").strip()
        ordered: List[str] = []
        # Prefer fast responsive Nemotron models first if configured model is known-slow mistral-large-4-1t
        if configured and "mistral-large-4-1t" not in configured:
            ordered.append(configured)
        for m in FALLBACK_NIM_MODELS:
            if m not in ordered:
                ordered.append(m)
        if configured and configured not in ordered:
            ordered.append(configured)
        return ordered

    async def _call_llm(
        self,
        client: httpx.AsyncClient,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_choice: Optional[str] = "auto",
        max_tokens: int = 1800,
    ) -> Dict[str, Any]:
        api_key = self._get_api_key()
        last_err: Optional[Exception] = None

        for idx, model_id in enumerate(self._candidate_models()):
            payload: Dict[str, Any] = {
                "model": model_id,
                "messages": messages,
                "temperature": 0.15,
                "max_tokens": max_tokens,
            }
            if tools:
                payload["tools"] = tools
                if tool_choice:
                    payload["tool_choice"] = tool_choice

            # Tighter timeout on first attempt so fallback triggers swiftly if an endpoint stalls
            req_timeout = 22.0 if idx == 0 else 30.0
            try:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    },
                    json=payload,
                    timeout=req_timeout,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    data["_model_used"] = model_id
                    return data
                logger.warning(
                    f"NIM model {model_id} returned HTTP {resp.status_code}: {resp.text[:250]}"
                )
                last_err = RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")
            except Exception as e:
                logger.warning(f"NIM model {model_id} failed ({type(e).__name__}: {e}); trying fallback")
                last_err = e

        raise RuntimeError(f"All AI models failed. Last error: {last_err}")

    async def _search_all_sources(
        self,
        query: str,
        schema: Optional[str] = None,
        countries: Optional[List[str]] = None,
        limit: int = 10,
    ) -> List[Dict[str, Any]]:
        q = (query or "").strip()
        if not q:
            return []

        combined: List[Dict[str, Any]] = []
        seen_ids = set()

        # 1. Local custom datasets (Moroccan PEPs & national lists)
        try:
            local_hits = moroccan_entities_service.search_entities(
                q, schema_filter=schema if schema and schema != "Thing" else None
            )
            for ent in local_hits:
                eid = ent.get("id")
                if eid and eid not in seen_ids:
                    seen_ids.add(eid)
                    combined.append(ent)
        except Exception as e:
            logger.warning(f"Local dataset search error for '{q}': {e}")

        # 2. OpenSanctions / Yente API
        if not settings.LIGHTWEIGHT_MODE:
            try:
                params: Dict[str, Any] = {
                    "q": q,
                    "limit": limit,
                    "fuzzy": True,
                    "simple": True,
                }
                if schema and schema != "Thing":
                    params["schema"] = schema
                if countries:
                    params["countries"] = countries

                async with httpx.AsyncClient(timeout=12.0) as os_client:
                    resp = await os_client.get(
                        f"{settings.OPENSANCTIONS_BASE_URL}/search/default",
                        params=params,
                    )
                    if resp.status_code == 200:
                        for ent in resp.json().get("results", []):
                            eid = ent.get("id")
                            if eid and eid not in seen_ids:
                                seen_ids.add(eid)
                                combined.append(ent)
            except Exception as e:
                logger.warning(f"OpenSanctions search unavailable for '{q}': {e}")

        return combined[:limit]

    async def _resolve_entity(
        self, entity_id: str, session_entities: Dict[str, Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        if not entity_id:
            return None

        # 1. Check live OpenSanctions entity endpoint for richest possible properties & adjacent links
        live_entity: Optional[Dict[str, Any]] = None
        if not settings.LIGHTWEIGHT_MODE:
            try:
                async with httpx.AsyncClient(timeout=8.0) as os_client:
                    resp = await os_client.get(
                        f"{settings.OPENSANCTIONS_BASE_URL}/entities/{entity_id}"
                    )
                    if resp.status_code == 200:
                        live_entity = resp.json()
            except Exception:
                pass

        if live_entity and live_entity.get("id"):
            cached = session_entities.get(entity_id) or {}
            merged = {**cached, **live_entity}
            session_entities[entity_id] = merged
            return merged

        # 2. Check session cache
        if entity_id in session_entities:
            return session_entities[entity_id]

        # 3. Check local Moroccan entities
        local_ent = moroccan_entities_service.get_entity_by_id(entity_id)
        if local_ent:
            session_entities[entity_id] = local_ent
            return local_ent

        # 4. Case-insensitive / caption fallback inside session cache
        norm_target = _norm(entity_id)
        for k, ent in session_entities.items():
            if _norm(k) == norm_target or _norm(ent.get("caption", "")) == norm_target:
                return ent

        return None

    def _ensure_search_history(
        self,
        db: Session,
        session_obj: AgentChatSession,
        user: User,
        query_label: str,
        entities: List[Dict[str, Any]],
    ) -> int:
        """Ensure the chat session has a linked SearchHistory record for Notes/Blacklist/Attestations."""
        if session_obj.last_search_history_id:
            existing = (
                db.query(SearchHistory)
                .filter(SearchHistory.id == session_obj.last_search_history_id)
                .first()
            )
            if existing:
                if entities:
                    existing_ids = {
                        r.get("id") for r in (existing.results_data or []) if isinstance(r, dict)
                    }
                    merged = list(existing.results_data or [])
                    for e in entities:
                        if e.get("id") not in existing_ids:
                            merged.append(e)
                    existing.results_data = merged[:25]
                    existing.results_count = len(existing.results_data)
                    db.commit()
                return existing.id

        scores = [(e.get("score") or 0.7) * 100 for e in entities]
        max_score = max(scores) if scores else 0.0
        avg_score = (sum(scores) / len(scores)) if scores else 0.0
        risk_level = "HIGH" if max_score >= 80 else "MEDIUM" if max_score >= 50 else "LOW"

        sh = SearchHistory(
            query=query_label[:200],
            search_type="AI Investigation",
            results_count=len(entities),
            risk_level=risk_level,
            relevance_score=avg_score,
            data_source="sonar_investigator_agent",
            results_data=entities[:25],
            user_id=user.id,
        )
        db.add(sh)
        db.commit()
        db.refresh(sh)
        session_obj.last_search_history_id = sh.id
        db.commit()
        return sh.id

    def _get_internal_compliance_context(
        self, db: Session, user: User, entity_id: str, entity_name: str
    ) -> Dict[str, Any]:
        """Look up internal firm records: Blacklist, Analyst Notes, Watchlists, and Alerts."""
        starred = (
            db.query(StarredEntity)
            .filter(
                StarredEntity.user_id == user.id,
                StarredEntity.entity_id == entity_id,
            )
            .order_by(StarredEntity.starred_at.desc())
            .first()
        )

        notes = (
            db.query(SearchNote)
            .filter(
                SearchNote.user_id == user.id,
                SearchNote.entity_id == entity_id,
            )
            .order_by(SearchNote.created_at.desc())
            .limit(5)
            .all()
        )

        monitored_rows = (
            db.query(MonitoredEntity, Watchlist)
            .join(Watchlist, MonitoredEntity.watchlist_id == Watchlist.id)
            .filter(
                Watchlist.user_id == user.id,
                MonitoredEntity.name.ilike(f"%{entity_name[:40]}%"),
                MonitoredEntity.status != MonitoringStatus.REMOVED,
            )
            .limit(5)
            .all()
        )

        active_alerts_count = 0
        watchlists_info = []
        for me, wl in monitored_rows:
            active_alerts_count += me.total_alerts or 0
            watchlists_info.append(
                {
                    "watchlist_id": wl.id,
                    "watchlist_name": wl.name,
                    "status": me.status.value if hasattr(me.status, "value") else str(me.status),
                    "added_at": me.added_at.isoformat() if me.added_at else None,
                }
            )

        return {
            "is_blacklisted": starred is not None,
            "blacklist_record": (
                {
                    "risk_level": starred.risk_level,
                    "notes": starred.notes,
                    "starred_at": starred.starred_at.isoformat() if starred.starred_at else None,
                }
                if starred
                else None
            ),
            "prior_analyst_notes": [
                {
                    "note_text": n.note_text,
                    "risk_assessment": n.risk_assessment,
                    "action_taken": n.action_taken,
                    "created_at": n.created_at.isoformat() if n.created_at else None,
                }
                for n in notes
            ],
            "monitored_on_watchlists": watchlists_info,
            "total_monitoring_alerts": active_alerts_count,
        }

    def _build_suggested_followups(
        self,
        focused_entity: Optional[Dict[str, Any]],
        turn_entities: List[Dict[str, Any]],
        actions_taken: List[Dict[str, Any]],
    ) -> List[str]:
        target = focused_entity or (turn_entities[0] if turn_entities else None)
        if not target:
            return [
                "Screen a Moroccan political figure and explain their PEP risk",
                "Check if an organization or director appears on OFAC / EU sanctions",
                "Help me verify whether a name match is a homonym false positive",
            ]

        name = target.get("caption") or "this person"
        props = target.get("properties") or {}
        topics = props.get("topics") or []
        is_pep = any("pep" in str(t).lower() for t in topics)
        is_sanctioned = any("sanction" in str(t).lower() for t in topics)
        has_attestation = any(a.get("type") == "attestation_ready" for a in actions_taken)

        suggestions: List[str] = []
        if len(turn_entities) > 1:
            suggestions.append(
                f"Compare the {len(turn_entities)} candidates and highlight how to tell them apart"
            )
        if is_sanctioned:
            suggestions.append(
                f"Which sanctions lists and legal programs designate {name}, and what actions are required?"
            )
        elif is_pep:
            suggestions.append(
                f"Detail all political mandates, positions, and EDD requirements for {name}"
            )
        else:
            suggestions.append(f"Explore known associates, organizations, and full profile of {name}")

        suggestions.append(
            f"My client is named {name}, born in 1978 in Casablanca — is this a false positive?"
        )

        if not has_attestation:
            suggestions.append(
                f"Add {name} to Continuous Screening Watchlist and prepare an LBC/FT attestation"
            )
        else:
            suggestions.append(f"Log a formal compliance review note on {name} for our audit file")

        return suggestions[:3]

    async def process_user_message(
        self,
        db: Session,
        session_obj: AgentChatSession,
        user: User,
        user_message: str,
        pin_entity: Optional[Dict[str, Any]] = None,
        on_event: EventCallback = None,
    ) -> Dict[str, Any]:
        """Run a full multi-step conversational agent turn and persist messages & session state."""

        async def _emit(evt: Dict[str, Any]) -> None:
            if on_event is not None:
                try:
                    await on_event(evt)
                except Exception as cb_err:
                    logger.debug(f"Event callback ignored error: {cb_err}")

        session_entities: Dict[str, Dict[str, Any]] = dict(session_obj.session_entities or {})

        # If user launched chat from a specific search result card, register and pin that entity immediately
        if pin_entity and isinstance(pin_entity, dict) and pin_entity.get("id"):
            pid = str(pin_entity["id"])
            session_entities[pid] = pin_entity
            session_obj.focused_entity_id = pid
            session_obj.focused_entity_name = pin_entity.get("caption") or pin_entity.get("name") or pid
            session_obj.focused_entity_data = pin_entity
            self._ensure_search_history(
                db, session_obj, user, session_obj.focused_entity_name, [pin_entity]
            )

        # Persist user message first
        user_msg_row = AgentChatMessage(
            session_id=session_obj.id,
            role="user",
            content=user_message.strip(),
        )
        db.add(user_msg_row)
        db.commit()
        db.refresh(user_msg_row)

        # Build conversation history for LLM (last 14 turns for crisp context without token bloat)
        prior_messages = (
            db.query(AgentChatMessage)
            .filter(
                AgentChatMessage.session_id == session_obj.id,
                AgentChatMessage.id != user_msg_row.id,
            )
            .order_by(AgentChatMessage.created_at.asc())
            .all()
        )[-14:]

        system_context_parts = [INVESTIGATOR_SYSTEM_PROMPT]
        if session_entities:
            known_brief = [
                f"- `{eid}`: {ent.get('caption') or 'Entity'} ({ent.get('schema', 'Person')}, datasets: {', '.join((ent.get('datasets') or [])[:3])})"
                for eid, ent in list(session_entities.items())[:12]
            ]
            system_context_parts.append(
                "\nEntities already retrieved in this investigation session (you may inspect them directly with `get_entity_full_dossier` using their exact `entity_id`):\n"
                + "\n".join(known_brief)
            )
        if session_obj.focused_entity_id and session_obj.focused_entity_data:
            compact_focus = _compact_entity_summary(session_obj.focused_entity_data)
            system_context_parts.append(
                f"\nCurrently focused subject in the analyst's Dossier Inspector:\n{json.dumps(compact_focus, ensure_ascii=False)}"
            )

        llm_messages: List[Dict[str, Any]] = [
            {"role": "system", "content": "\n".join(system_context_parts)}
        ]
        for pm in prior_messages:
            llm_messages.append({"role": pm.role, "content": pm.content})
        llm_messages.append({"role": "user", "content": user_message.strip()})

        tool_trace: List[Dict[str, Any]] = []
        actions_taken: List[Dict[str, Any]] = []
        referenced_entity_ids: List[str] = []
        usage_totals = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        reasoning_chunks: List[str] = []
        final_answer = ""
        model_used = settings.NVIDIA_MODEL

        max_agent_steps = 4
        await _emit({"type": "thinking", "message": "Analyzing compliance query & planning investigation..."})

        async with httpx.AsyncClient(timeout=35.0) as client:
            for step in range(max_agent_steps + 1):
                is_final_forced = step == max_agent_steps
                if is_final_forced:
                    llm_messages.append(
                        {
                            "role": "user",
                            "content": (
                                "Synthesize all findings gathered so far into a comprehensive, clear compliance response now."
                            ),
                        }
                    )

                data = await self._call_llm(
                    client=client,
                    messages=llm_messages,
                    tools=None if is_final_forced else AGENT_TOOLS_SCHEMA,
                    tool_choice=None if is_final_forced else "auto",
                    max_tokens=2200,
                )
                model_used = data.get("_model_used", model_used)

                usage = data.get("usage") or {}
                for k in usage_totals:
                    usage_totals[k] += int(usage.get(k) or 0)

                choice = (data.get("choices") or [{}])[0]
                msg = choice.get("message") or {}
                reasoning_piece = (msg.get("reasoning_content") or "").strip()
                if reasoning_piece:
                    reasoning_chunks.append(reasoning_piece)

                tool_calls = msg.get("tool_calls") or []
                if not tool_calls:
                    final_answer = (msg.get("content") or "").strip()
                    break

                tool_calls = tool_calls[:4]
                llm_messages.append(
                    {
                        "role": "assistant",
                        "content": msg.get("content") or "",
                        "tool_calls": tool_calls,
                    }
                )

                for tc in tool_calls:
                    fn = tc.get("function") or {}
                    fn_name = fn.get("name") or ""
                    raw_args = fn.get("arguments") or "{}"
                    try:
                        args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                    except json.JSONDecodeError:
                        args = {}

                    human_label = TOOL_LABELS.get(fn_name, fn_name)
                    await _emit(
                        {
                            "type": "tool_start",
                            "tool": fn_name,
                            "label": human_label,
                            "args": args,
                        }
                    )

                    t0 = time.perf_counter()
                    tool_output, trace_summary = await self._execute_tool(
                        db=db,
                        session_obj=session_obj,
                        user=user,
                        fn_name=fn_name,
                        args=args,
                        session_entities=session_entities,
                        referenced_entity_ids=referenced_entity_ids,
                        actions_taken=actions_taken,
                        emit=_emit,
                    )
                    elapsed_ms = int((time.perf_counter() - t0) * 1000)

                    trace_item = {
                        "step": len(tool_trace) + 1,
                        "tool": fn_name,
                        "label": human_label,
                        "args": args,
                        "summary": trace_summary,
                        "duration_ms": elapsed_ms,
                    }
                    tool_trace.append(trace_item)

                    await _emit({"type": "tool_end", **trace_item})

                    llm_messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.get("id"),
                            "name": fn_name,
                            "content": json.dumps(tool_output, ensure_ascii=False),
                        }
                    )

        if not final_answer:
            final_answer = (
                "I completed the requested database checks. Please select any entity card below or ask a follow-up question to inspect specific attributes."
            )

        # Assemble ordered list of entities referenced in this turn
        turn_entities: List[Dict[str, Any]] = []
        seen_turn_eids = set()
        for eid in referenced_entity_ids:
            if eid in session_entities and eid not in seen_turn_eids:
                seen_turn_eids.add(eid)
                turn_entities.append(session_entities[eid])
        turn_entities = turn_entities[:8]

        # Update focused entity on the session if we discovered/inspected a primary subject
        if turn_entities:
            primary = turn_entities[0]
            session_obj.focused_entity_id = primary.get("id")
            session_obj.focused_entity_name = primary.get("caption") or primary.get("name")
            session_obj.focused_entity_data = primary

        # Auto-title new investigation threads cleanly
        if session_obj.title in ("New Investigation", "Nouvelle investigation", ""):
            if session_obj.focused_entity_name:
                session_obj.title = f"Investigation: {session_obj.focused_entity_name}"[:90]
            else:
                clean_q = re.sub(r"\s+", " ", user_message.strip())
                session_obj.title = (clean_q[:56] + "…") if len(clean_q) > 56 else clean_q

        session_obj.session_entities = session_entities
        session_obj.updated_at = datetime.utcnow()

        suggested_followups = self._build_suggested_followups(
            session_obj.focused_entity_data, turn_entities, actions_taken
        )
        reasoning_summary = "\n\n".join(reasoning_chunks)[:2000] if reasoning_chunks else None

        assistant_msg_row = AgentChatMessage(
            session_id=session_obj.id,
            role="assistant",
            content=final_answer,
            reasoning_summary=reasoning_summary,
            tool_calls_trace=tool_trace,
            entities=turn_entities,
            actions_taken=actions_taken,
            suggested_followups=suggested_followups,
            token_usage={**usage_totals, "model": model_used},
        )
        db.add(assistant_msg_row)
        db.commit()
        db.refresh(assistant_msg_row)
        db.refresh(session_obj)

        result_payload = {
            "session": self._serialize_session_summary(session_obj),
            "user_message": self._serialize_message(user_msg_row),
            "assistant_message": self._serialize_message(assistant_msg_row),
            "focused_entity": session_obj.focused_entity_data,
            "session_entities": list(session_entities.values())[:20],
        }
        await _emit({"type": "done", "payload": result_payload})
        return result_payload

    async def _execute_tool(
        self,
        db: Session,
        session_obj: AgentChatSession,
        user: User,
        fn_name: str,
        args: Dict[str, Any],
        session_entities: Dict[str, Dict[str, Any]],
        referenced_entity_ids: List[str],
        actions_taken: List[Dict[str, Any]],
        emit: Callable[[Dict[str, Any]], Awaitable[None]],
    ) -> tuple[Dict[str, Any], str]:
        """Execute a single agent tool call and return (llm_json_payload, human_trace_summary)."""

        if fn_name == "search_sanctions_database":
            query = str(args.get("query") or "").strip()
            schema = args.get("schema")
            countries = args.get("countries")
            limit = max(1, min(int(args.get("limit") or 10), 20))

            results = await self._search_all_sources(
                query=query, schema=schema, countries=countries, limit=limit
            )
            compact_list = []
            for ent in results:
                eid = ent.get("id")
                if eid:
                    session_entities[eid] = ent
                    if eid not in referenced_entity_ids:
                        referenced_entity_ids.append(eid)
                compact_list.append(_compact_entity_summary(ent))

            if results:
                self._ensure_search_history(db, session_obj, user, query, results)

            summary = (
                f"Found {len(results)} candidate(s) for \"{query}\""
                if results
                else f"0 matches found for \"{query}\" across sanctions & PEP lists"
            )
            return (
                {
                    "query": query,
                    "total_found": len(results),
                    "candidates": compact_list,
                },
                summary,
            )

        if fn_name == "get_entity_full_dossier":
            entity_id = str(args.get("entity_id") or "").strip()
            ent = await self._resolve_entity(entity_id, session_entities)
            if not ent:
                return (
                    {"error": f"Entity '{entity_id}' not found. Run search_sanctions_database first."},
                    f"Entity {entity_id} not found",
                )

            real_id = str(ent.get("id") or entity_id)
            if real_id not in referenced_entity_ids:
                # Prioritize explicitly inspected dossier at the front
                referenced_entity_ids.insert(0, real_id)

            dossier = _build_full_dossier_payload(ent)
            internal_ctx = self._get_internal_compliance_context(
                db, user, real_id, dossier["caption"]
            )
            dossier["internal_compliance_status"] = internal_ctx

            self._ensure_search_history(db, session_obj, user, dossier["caption"], [ent])
            await emit({"type": "entity_spotlight", "entity": ent})

            summary = (
                f"Loaded full dossier for {dossier['caption']} "
                f"({len(dossier.get('datasets') or [])} source list(s))"
            )
            return dossier, summary

        if fn_name == "compare_client_identity":
            entity_id = str(args.get("entity_id") or "").strip()
            ent = await self._resolve_entity(entity_id, session_entities)
            if not ent:
                return (
                    {"error": f"Entity '{entity_id}' not found."},
                    f"Entity {entity_id} not found for comparison",
                )

            real_id = str(ent.get("id") or entity_id)
            if real_id not in referenced_entity_ids:
                referenced_entity_ids.insert(0, real_id)

            props = ent.get("properties") or {}
            all_names = (
                [ent.get("caption") or ""]
                + (props.get("name") or [])
                + (props.get("alias") or [])
                + (props.get("weakAlias") or [])
            )
            client_name = str(args.get("client_name") or "").strip()
            best_name_sim = max((_name_similarity(client_name, n) for n in all_names if n), default=0.0)

            checks: List[Dict[str, Any]] = [
                {
                    "attribute": "Full Name / Aliases",
                    "client_value": client_name,
                    "watchlist_values": [n for n in all_names[:5] if n],
                    "status": "MATCH" if best_name_sim >= 0.82 else "PARTIAL" if best_name_sim >= 0.6 else "MISMATCH",
                    "similarity_pct": int(round(best_name_sim * 100)),
                }
            ]

            conflicts = 0
            corroborations = 1 if best_name_sim >= 0.8 else 0

            # Birth date / year check
            c_dob = str(args.get("client_birth_date") or "").strip()
            w_dobs = [str(x) for x in (props.get("birthDate") or []) if x]
            if c_dob:
                c_year_m = re.search(r"\b(19\d{2}|20\d{2})\b", c_dob)
                c_year = int(c_year_m.group(1)) if c_year_m else None
                w_years = [
                    int(m.group(1))
                    for d in w_dobs
                    for m in [re.search(r"\b(19\d{2}|20\d{2})\b", d)]
                    if m
                ]
                if not w_dobs:
                    dob_status = "UNAVAILABLE_ON_WATCHLIST"
                elif c_dob in w_dobs or (c_year and c_year in w_years):
                    dob_status = "MATCH"
                    corroborations += 1
                elif c_year and w_years and min(abs(c_year - wy) for wy in w_years) <= 2:
                    dob_status = "CLOSE_YEAR_WITHIN_2Y"
                else:
                    dob_status = "CONFLICT"
                    conflicts += 1
                checks.append(
                    {
                        "attribute": "Birth Date / Year",
                        "client_value": c_dob,
                        "watchlist_values": w_dobs or ["Not recorded"],
                        "status": dob_status,
                    }
                )

            # Nationality / country check
            c_nat = _norm(str(args.get("client_nationality") or ""))
            w_nats = [str(x) for x in (props.get("nationality") or []) + (props.get("country") or []) if x]
            if c_nat:
                country_aliases = {
                    "morocco": "ma",
                    "maroc": "ma",
                    "moroccan": "ma",
                    "marocain": "ma",
                    "france": "fr",
                    "french": "fr",
                    "russia": "ru",
                    "iran": "ir",
                    "syria": "sy",
                }
                c_iso = country_aliases.get(c_nat, c_nat)
                w_norm = {_norm(x) for x in w_nats}
                if not w_norm:
                    nat_status = "UNAVAILABLE_ON_WATCHLIST"
                elif c_iso in w_norm or c_nat in w_norm:
                    nat_status = "MATCH"
                    corroborations += 1
                else:
                    nat_status = "CONFLICT"
                    conflicts += 1
                checks.append(
                    {
                        "attribute": "Nationality / Country",
                        "client_value": args.get("client_nationality"),
                        "watchlist_values": w_nats or ["Not recorded"],
                        "status": nat_status,
                    }
                )

            # ID / Passport check
            c_id = _norm(str(args.get("client_id_number") or ""))
            w_ids = [
                str(x)
                for x in (props.get("passportNumber") or [])
                + (props.get("idNumber") or [])
                + (props.get("registrationNumber") or [])
                if x
            ]
            if c_id:
                w_ids_norm = {re.sub(r"[^a-z0-9]", "", _norm(x)) for x in w_ids}
                c_id_clean = re.sub(r"[^a-z0-9]", "", c_id)
                if not w_ids:
                    id_status = "UNAVAILABLE_ON_WATCHLIST"
                elif c_id_clean in w_ids_norm:
                    id_status = "EXACT_ID_MATCH"
                    corroborations += 2
                else:
                    id_status = "CONFLICT"
                    conflicts += 1
                checks.append(
                    {
                        "attribute": "Official ID / Passport",
                        "client_value": args.get("client_id_number"),
                        "watchlist_values": w_ids or ["Not recorded"],
                        "status": id_status,
                    }
                )

            if conflicts > 0 and corroborations <= 1:
                verdict = "LIKELY_FALSE_POSITIVE"
                recommended_decision = "FAUX_POSITIF"
            elif corroborations >= 2 and conflicts == 0:
                verdict = "STRONG_IDENTITY_MATCH"
                recommended_decision = "MATCH_CONFIRME"
            else:
                verdict = "INCONCLUSIVE_REQUIRES_KYC_VERIFICATION"
                recommended_decision = "EN_COURS"

            comparison_result = {
                "entity_id": real_id,
                "watchlist_entity": ent.get("caption"),
                "verdict": verdict,
                "recommended_lbc_ft_decision": recommended_decision,
                "corroborating_signals": corroborations,
                "conflicting_signals": conflicts,
                "attribute_matrix": checks,
            }
            summary = f"KYC comparison vs {ent.get('caption')}: {verdict} ({conflicts} conflict(s), {corroborations} match signal(s))"
            return comparison_result, summary

        if fn_name == "explore_entity_network":
            entity_id = str(args.get("entity_id") or "").strip()
            ent = await self._resolve_entity(entity_id, session_entities)
            if not ent:
                return {"error": f"Entity '{entity_id}' not found."}, f"Entity {entity_id} not found"

            props = ent.get("properties") or {}
            associates = props.get("associate") or []
            family = props.get("familyRelation") or props.get("relative") or []
            positions = props.get("position") or []
            political = props.get("political") or []
            employers = props.get("employer") or props.get("organization") or []

            # Search related individuals/orgs if political party or employer or associate names exist
            related_found: List[Dict[str, Any]] = []
            seed_terms: List[str] = []
            for raw_item in (associates[:2] + employers[:2]):
                if isinstance(raw_item, str) and len(raw_item.strip()) >= 3:
                    seed_terms.append(raw_item.strip()[:60])

            for term in seed_terms[:2]:
                hits = await self._search_all_sources(query=term, limit=4)
                for h in hits:
                    if h.get("id") != ent.get("id"):
                        hid = h.get("id")
                        if hid:
                            session_entities[hid] = h
                        related_found.append(_compact_entity_summary(h))

            network_payload = {
                "entity_id": ent.get("id"),
                "entity_name": ent.get("caption"),
                "positions_and_mandates": positions[:10],
                "political_affiliations": political[:5],
                "family_relations": family[:10],
                "known_associates": associates[:10],
                "organizations_and_employers": employers[:8],
                "related_database_entities": related_found[:6],
            }
            summary = (
                f"Mapped network for {ent.get('caption')}: "
                f"{len(positions)} position(s), {len(family) + len(associates)} relation(s), {len(related_found)} linked record(s)"
            )
            return network_payload, summary

        if fn_name == "add_entity_to_watchlist":
            entity_id = str(args.get("entity_id") or "").strip()
            ent = await self._resolve_entity(entity_id, session_entities)
            if not ent:
                return {"error": f"Entity '{entity_id}' not found."}, "Watchlist enrollment failed: entity not found"

            wl_name = str(args.get("watchlist_name") or "AI Investigator Watchlist").strip()
            notes = str(args.get("notes") or f"Added during Sonar Investigator session #{session_obj.id}").strip()

            watchlist = (
                db.query(Watchlist)
                .filter(Watchlist.user_id == user.id, Watchlist.name.ilike(wl_name))
                .first()
            )
            if not watchlist:
                watchlist = Watchlist(
                    name=wl_name,
                    description="Entities enrolled by Sonar AI Investigator for continuous sanctions & PEP monitoring",
                    user_id=user.id,
                    status=WatchlistStatus.ACTIVE,
                    watchlist_type=WatchlistType.SANCTIONS,
                    check_frequency_hours=24,
                    next_check=datetime.utcnow() + timedelta(hours=24),
                    email_notifications=True,
                    alert_threshold=70,
                )
                db.add(watchlist)
                db.commit()
                db.refresh(watchlist)

            ent_name = ent.get("caption") or ent.get("name") or entity_id
            existing_me = (
                db.query(MonitoredEntity)
                .filter(
                    MonitoredEntity.watchlist_id == watchlist.id,
                    MonitoredEntity.name == ent_name,
                    MonitoredEntity.status != MonitoringStatus.REMOVED,
                )
                .first()
            )
            props = ent.get("properties") or {}
            if not existing_me:
                schema_str = (ent.get("schema") or "Person").lower()
                etype = (
                    EntityType.ORGANIZATION
                    if schema_str in ("company", "organization", "legalentity")
                    else EntityType.PERSON
                )
                me = MonitoredEntity(
                    watchlist_id=watchlist.id,
                    name=ent_name,
                    entity_type=etype,
                    aliases=(props.get("alias") or [])[:10],
                    birth_date=(props.get("birthDate") or [None])[0],
                    nationality=(props.get("nationality") or [None])[0],
                    country=(props.get("country") or [None])[0],
                    passport_number=(props.get("passportNumber") or [None])[0],
                    national_id=(props.get("idNumber") or [None])[0],
                    status=MonitoringStatus.ACTIVE,
                    minimum_score=70,
                    notes=notes,
                    tags=["ai-investigator"],
                )
                db.add(me)
                db.commit()
                db.refresh(me)
            else:
                me = existing_me

            action_record = {
                "type": "watchlist_added",
                "title": f"Added to Watchlist: {watchlist.name}",
                "entity_id": ent.get("id"),
                "entity_name": ent_name,
                "watchlist_id": watchlist.id,
                "watchlist_name": watchlist.name,
                "monitored_entity_id": me.id,
                "notes": notes,
            }
            actions_taken.append(action_record)
            await emit({"type": "action_taken", "action": action_record})
            return action_record, f"Enrolled {ent_name} in watchlist \"{watchlist.name}\""

        if fn_name == "blacklist_entity":
            entity_id = str(args.get("entity_id") or "").strip()
            ent = await self._resolve_entity(entity_id, session_entities)
            if not ent:
                return {"error": f"Entity '{entity_id}' not found."}, "Blacklist failed: entity not found"

            ent_name = ent.get("caption") or ent.get("name") or entity_id
            risk_level = str(args.get("risk_level") or "HIGH").upper()
            if risk_level not in ("HIGH", "MEDIUM", "LOW"):
                risk_level = "HIGH"
            reason = str(
                args.get("reason") or f"Blacklisted via Sonar AI Investigator (Session #{session_obj.id})"
            ).strip()

            sh_id = self._ensure_search_history(db, session_obj, user, ent_name, [ent])
            existing_star = (
                db.query(StarredEntity)
                .filter(
                    StarredEntity.entity_id == str(ent.get("id")),
                    StarredEntity.search_history_id == sh_id,
                )
                .first()
            )
            if not existing_star:
                star = StarredEntity(
                    search_history_id=sh_id,
                    entity_id=str(ent.get("id")),
                    entity_name=ent_name,
                    entity_data=ent,
                    relevance_score=float((ent.get("score") or 0.9) * 100),
                    risk_level=risk_level,
                    tags="ai_investigator,blacklist",
                    notes=reason,
                    user_id=user.id,
                )
                db.add(star)
                db.add(
                    AuditLog(
                        user_id=user.id,
                        action="AI_AGENT_BLACKLIST_ENTITY",
                        resource=f"entity:{ent.get('id')}",
                        extra_data={"entity_name": ent_name, "risk_level": risk_level, "reason": reason},
                    )
                )
                db.commit()
            else:
                existing_star.notes = reason
                existing_star.risk_level = risk_level
                db.commit()

            action_record = {
                "type": "entity_blacklisted",
                "title": f"Blacklisted ({risk_level} Risk)",
                "entity_id": ent.get("id"),
                "entity_name": ent_name,
                "risk_level": risk_level,
                "reason": reason,
                "search_history_id": sh_id,
            }
            actions_taken.append(action_record)
            await emit({"type": "action_taken", "action": action_record})
            return action_record, f"Blacklisted {ent_name} ({risk_level})"

        if fn_name == "save_compliance_note":
            entity_id = str(args.get("entity_id") or "").strip()
            ent = await self._resolve_entity(entity_id, session_entities)
            ent_name = (ent.get("caption") if ent else None) or entity_id
            note_text = str(args.get("note_text") or "").strip()
            risk_assessment = str(args.get("risk_assessment") or "MEDIUM").upper()
            action_taken_str = str(args.get("action_taken") or "ANALYST_REVIEW").strip()

            sh_id = self._ensure_search_history(
                db, session_obj, user, ent_name, [ent] if ent else []
            )
            note = SearchNote(
                search_history_id=sh_id,
                entity_id=entity_id,
                entity_name=ent_name,
                note_text=note_text,
                risk_assessment=risk_assessment,
                action_taken=action_taken_str,
                user_id=user.id,
            )
            db.add(note)
            db.commit()
            db.refresh(note)

            action_record = {
                "type": "compliance_note_saved",
                "title": "Compliance Note Recorded",
                "note_id": note.id,
                "entity_id": entity_id,
                "entity_name": ent_name,
                "note_text": note_text,
                "risk_assessment": risk_assessment,
                "action_taken": action_taken_str,
                "search_history_id": sh_id,
            }
            actions_taken.append(action_record)
            await emit({"type": "action_taken", "action": action_record})
            return action_record, f"Saved compliance note #{note.id} for {ent_name}"

        if fn_name == "prepare_lbc_ft_attestation":
            decision = str(args.get("decision") or "EN_COURS").upper()
            if decision not in ("CONFORME", "FAUX_POSITIF", "EN_COURS", "MATCH_CONFIRME"):
                decision = "EN_COURS"
            justification = str(args.get("justification") or "").strip()
            entity_identifier = args.get("entity_identifier")
            entity_id = args.get("entity_id") or session_obj.focused_entity_id
            ent = await self._resolve_entity(str(entity_id), session_entities) if entity_id else None
            subject_label = (
                (ent.get("caption") if ent else None)
                or session_obj.focused_entity_name
                or session_obj.title
            )

            sh_id = self._ensure_search_history(
                db,
                session_obj,
                user,
                subject_label,
                [ent] if ent else list(session_entities.values())[:5],
            )
            action_record = {
                "type": "attestation_ready",
                "title": f"Attestation LBC/FT Ready ({decision})",
                "search_history_id": sh_id,
                "decision": decision,
                "justification": justification,
                "entity_identifier": entity_identifier,
                "subject": subject_label,
            }
            actions_taken.append(action_record)
            await emit({"type": "action_taken", "action": action_record})
            return (
                action_record,
                f"Prepared LBC/FT PDF Certificate (#{sh_id}, decision: {decision})",
            )

        return {"error": f"Unknown tool '{fn_name}'"}, f"Skipped unknown tool {fn_name}"

    @staticmethod
    def _serialize_session_summary(s: AgentChatSession) -> Dict[str, Any]:
        return {
            "id": s.id,
            "title": s.title,
            "focused_entity_id": s.focused_entity_id,
            "focused_entity_name": s.focused_entity_name,
            "last_search_history_id": s.last_search_history_id,
            "status": s.status,
            "created_at": s.created_at.isoformat() if s.created_at else None,
            "updated_at": s.updated_at.isoformat() if s.updated_at else None,
        }

    @staticmethod
    def _serialize_message(m: AgentChatMessage) -> Dict[str, Any]:
        return {
            "id": m.id,
            "session_id": m.session_id,
            "role": m.role,
            "content": m.content,
            "reasoning_summary": m.reasoning_summary,
            "tool_calls_trace": m.tool_calls_trace or [],
            "entities": m.entities or [],
            "actions_taken": m.actions_taken or [],
            "suggested_followups": m.suggested_followups or [],
            "token_usage": m.token_usage,
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }


compliance_chat_agent_service = ComplianceChatAgentService()
