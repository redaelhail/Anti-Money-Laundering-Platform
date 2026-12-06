"""
AI Search Agent Service powered by NVIDIA NIM (OpenAI-compatible Chat Completions API).

Takes a natural-language / free-text screening query (e.g. a name plus details such as
birth year, place of birth, nationality, role, or organization), invokes the Atlas Sonar
search tool with clean extracted queries, inspects the returned candidates, and returns
the best-matching entities with structured confidence scores and explanations.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Awaitable, Callable, Dict, List, Optional

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

SearchToolCallable = Callable[
    [str, Optional[str], Optional[List[str]], int],
    Awaitable[List[Dict[str, Any]]],
]

SYSTEM_PROMPT = """You are an expert Sanctions & PEP Compliance Screening AI Agent for Atlas Sonar.

Your job:
1. Parse the user's free-text screening query to extract the target entity name and any identifying details (birth year/date, place of birth, nationality/country, role/position, organization, ID/passport).
2. Use the `search_entities` tool to search the sanctions/PEP database.
   - IMPORTANT: Pass ONLY the clean entity name in `query` (do NOT include words like "born 1965", "from Casablanca", or job titles in `query`, because keyword search works best on the name itself).
   - Make at most 2–3 targeted searches total (the clean name, plus at most 1–2 spelling/transliteration variants if the first search has no plausible match). Do NOT repeat similar queries.
   - If the target entity is clearly NOT present in the database candidates, stop searching and return `"matches": []` with a clear explanation in `summary`.
3. Carefully compare every candidate returned by the tool against ALL details in the user's query (name, aliases, birth date/year, birthplace, nationality/country, position/role, organization, topics).
4. Return ONLY a valid JSON object (no markdown fences, no extra text) with this exact structure:
{
  "extracted_criteria": {
    "name": "extracted primary name",
    "birth_year": "year or date if mentioned, else null",
    "location": "city/country/nationality if mentioned, else null",
    "role_or_context": "role, organization, or other detail if mentioned, else null",
    "entity_type": "Person | Company | Organization | Unknown"
  },
  "summary": "1-2 sentence summary of the screening result in the same language as the user query.",
  "matches": [
    {
      "entity_id": "exact id from tool results",
      "confidence": 92,
      "match_level": "HIGH",
      "matched_attributes": ["Name", "Birth year (1965)", "Morocco"],
      "mismatched_attributes": [],
      "reasoning": "Concise 1-sentence explanation of why this candidate matches the query."
    }
  ]
}

Rules:
- Only include entity_ids that actually appeared in the tool results.
- Rank `matches` from highest to lowest confidence (0-100).
- `match_level`: HIGH (>=80), MEDIUM (50-79), LOW (<50).
- Exclude clearly unrelated candidates (e.g. completely different person or conflicting birth decade) unless you want to flag a weak/partial match as LOW.
- If no candidates match, return `"matches": []` and explain clearly in `summary`.
"""

SEARCH_TOOL_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "search_entities",
            "description": (
                "Search the Atlas Sonar sanctions and PEP database by entity name. "
                "Pass a clean name (without extra details like birth year or city) for best recall."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Clean entity name to search (e.g. 'Mohammed Benali' or 'Al-Fajr Trading').",
                    },
                    "schema": {
                        "type": "string",
                        "enum": ["Person", "Company", "Organization", "LegalEntity", "Thing"],
                        "description": "Optional entity type filter.",
                    },
                    "countries": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional ISO-2 country codes (e.g. ['ma', 'fr']) if strictly needed.",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Max candidates to retrieve (default 15, max 25).",
                    },
                },
                "required": ["query"],
            },
        },
    }
]


def _compact_entity_for_llm(entity: Dict[str, Any]) -> Dict[str, Any]:
    """Strip bulky fields so LLM token usage stays minimal while keeping all matching signals."""
    props = entity.get("properties") or {}

    def _pick(keys: List[str], max_items: int = 4) -> List[str]:
        vals: List[str] = []
        for k in keys:
            v = props.get(k)
            if isinstance(v, list):
                vals.extend(str(x) for x in v if x)
            elif v:
                vals.append(str(v))
        # deduplicate preserving order
        seen = set()
        out = []
        for x in vals:
            if x not in seen:
                seen.add(x)
                out.append(x[:120])
            if len(out) >= max_items:
                break
        return out

    compact: Dict[str, Any] = {
        "id": entity.get("id"),
        "name": entity.get("caption") or (_pick(["name"], 1) or [""])[0],
        "schema": entity.get("schema"),
        "score": entity.get("score"),
        "datasets": (entity.get("datasets") or [])[:5],
    }

    optional_fields = {
        "aliases": _pick(["alias", "weakAlias", "previousName"], 5),
        "birthDate": _pick(["birthDate"], 2),
        "birthPlace": _pick(["birthPlace"], 2),
        "nationality": _pick(["nationality", "country", "citizenship"], 4),
        "position": _pick(["position", "title", "role"], 4),
        "topics": _pick(["topics"], 4),
        "address": _pick(["address"], 2),
        "idNumber": _pick(["idNumber", "passportNumber", "registrationNumber"], 3),
        "notes": _pick(["notes", "summary"], 1),
    }
    for k, v in optional_fields.items():
        if v:
            compact[k] = v

    return compact


def _extract_json_object(text: str) -> Optional[Dict[str, Any]]:
    """Parse a JSON object from model output, tolerating markdown fences or surrounding prose."""
    if not text:
        return None
    cleaned = text.strip()
    # Strip ```json ... ``` fences if present
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    # Fallback: find outermost { ... }
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            parsed = json.loads(cleaned[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    return None


FALLBACK_NIM_MODELS = [
    "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "nvidia/nemotron-3-ultra-550b-a55b",
    "nvidia/nemotron-3.5-lightning-30b-a3b",
]


class AISearchAgentService:
    """Orchestrates NVIDIA NIM tool-calling loops over Atlas Sonar entity search."""

    def __init__(self) -> None:
        self.base_url = settings.NVIDIA_BASE_URL.rstrip("/")
        self.model = settings.NVIDIA_MODEL
        self.timeout = settings.NVIDIA_TIMEOUT

    def _get_api_key(self) -> str:
        key = (settings.NVIDIA_API_KEY or "").strip().strip('"').strip("'")
        if not key:
            raise ValueError(
                "NVIDIA_API_KEY is not configured. Add NVIDIA_API_KEY to your .env file."
            )
        return key

    def _candidate_models(self) -> List[str]:
        configured = (self.model or "").strip()
        ordered: List[str] = []
        if configured and "mistral-large-4-1t" not in configured:
            ordered.append(configured)
        for m in FALLBACK_NIM_MODELS:
            if m not in ordered:
                ordered.append(m)
        if configured and configured not in ordered:
            ordered.append(configured)
        return ordered

    async def _chat_completion(
        self,
        client: httpx.AsyncClient,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_choice: Optional[str] = None,
        max_tokens: int = 1200,
    ) -> Dict[str, Any]:
        last_err: Optional[Exception] = None
        for idx, model_id in enumerate(self._candidate_models()):
            payload: Dict[str, Any] = {
                "model": model_id,
                "messages": messages,
                "temperature": 0.1,
                "max_tokens": max_tokens,
            }
            if tools is not None:
                payload["tools"] = tools
            if tool_choice is not None:
                payload["tool_choice"] = tool_choice

            try:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self._get_api_key()}",
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    },
                    json=payload,
                    timeout=20.0 if idx == 0 else 28.0,
                )
                if resp.status_code == 200:
                    self.model = model_id
                    return resp.json()
                logger.warning(f"NVIDIA NIM {model_id} error {resp.status_code}: {resp.text[:300]}")
                last_err = RuntimeError(
                    f"NVIDIA NIM API returned HTTP {resp.status_code}: {resp.text[:250]}"
                )
            except Exception as e:
                logger.warning(f"NVIDIA NIM {model_id} failed ({type(e).__name__}: {e}); trying fallback")
                last_err = e

        raise RuntimeError(f"AI Search Agent failed across candidate models: {last_err}")

    async def run_search(
        self,
        user_query: str,
        search_fn: SearchToolCallable,
        limit: int = 10,
        max_steps: int = 1,
    ) -> Dict[str, Any]:
        """Run the AI search agent loop and return matched full entities + agent metadata."""
        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_query.strip()},
        ]

        candidates_by_id: Dict[str, Dict[str, Any]] = {}
        tool_trace: List[Dict[str, Any]] = []
        usage_totals = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        final_content = ""

        async with httpx.AsyncClient(timeout=float(self.timeout)) as client:
            for step in range(max_steps + 1):
                is_last_step = step == max_steps
                if is_last_step:
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                "Stop searching now. Based ONLY on the candidates already retrieved, "
                                "return the final JSON object with extracted_criteria, summary, and matches "
                                "(use matches: [] if none of the candidates match the target person)."
                            ),
                        }
                    )

                data = await self._chat_completion(
                    client=client,
                    messages=messages,
                    tools=None if is_last_step else SEARCH_TOOL_SCHEMA,
                    tool_choice=None if is_last_step else "auto",
                    max_tokens=2048 if is_last_step else 1500,
                )

                usage = data.get("usage") or {}
                for k in usage_totals:
                    usage_totals[k] += int(usage.get(k) or 0)

                choice = (data.get("choices") or [{}])[0]
                msg = choice.get("message") or {}
                tool_calls = msg.get("tool_calls") or []

                if not tool_calls:
                    final_content = msg.get("content") or ""
                    break

                # Cap parallel tool calls per turn to avoid excessive redundant queries
                tool_calls = tool_calls[:3]

                # Append assistant message containing tool_calls
                assistant_msg: Dict[str, Any] = {
                    "role": "assistant",
                    "content": msg.get("content") or "",
                    "tool_calls": tool_calls,
                }
                messages.append(assistant_msg)

                for tc in tool_calls:
                    fn_info = tc.get("function") or {}
                    fn_name = fn_info.get("name")
                    raw_args = fn_info.get("arguments") or "{}"
                    try:
                        args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                    except json.JSONDecodeError:
                        args = {}

                    if fn_name != "search_entities":
                        tool_result_payload = {"error": f"Unknown tool: {fn_name}"}
                    else:
                        q = str(args.get("query") or "").strip()
                        schema = args.get("schema")
                        countries = args.get("countries")
                        req_limit = min(int(args.get("limit") or 15), 25)

                        raw_results = await search_fn(q, schema, countries, req_limit)
                        compact_results = []
                        for ent in raw_results[:req_limit]:
                            ent_id = ent.get("id")
                            if ent_id and ent_id not in candidates_by_id:
                                candidates_by_id[ent_id] = ent
                            compact_results.append(_compact_entity_for_llm(ent))

                        tool_trace.append(
                            {
                                "query": q,
                                "schema": schema,
                                "countries": countries,
                                "candidates_found": len(raw_results),
                            }
                        )
                        tool_result_payload = {
                            "query": q,
                            "total_found": len(raw_results),
                            "candidates": compact_results,
                        }

                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.get("id"),
                            "name": fn_name or "search_entities",
                            "content": json.dumps(tool_result_payload, ensure_ascii=False),
                        }
                    )

        parsed = _extract_json_object(final_content)
        matched_entities: List[Dict[str, Any]] = []

        if parsed and isinstance(parsed.get("matches"), list):
            seen_out = set()
            for m in parsed["matches"]:
                ent_id = m.get("entity_id")
                if not ent_id or ent_id in seen_out or ent_id not in candidates_by_id:
                    continue
                seen_out.add(ent_id)
                base_entity = dict(candidates_by_id[ent_id])
                confidence = m.get("confidence", 0)
                try:
                    confidence = max(0, min(100, int(round(float(confidence)))))
                except (TypeError, ValueError):
                    confidence = 0

                match_level = str(m.get("match_level") or "").upper()
                if match_level not in ("HIGH", "MEDIUM", "LOW"):
                    match_level = (
                        "HIGH" if confidence >= 80 else "MEDIUM" if confidence >= 50 else "LOW"
                    )

                base_entity["ai_match"] = {
                    "confidence": confidence,
                    "match_level": match_level,
                    "matched_attributes": m.get("matched_attributes") or [],
                    "mismatched_attributes": m.get("mismatched_attributes") or [],
                    "reasoning": m.get("reasoning") or "",
                }
                # Surface AI confidence as score (0..1 scale compatible with existing UI)
                base_entity["score"] = round(confidence / 100.0, 4)
                matched_entities.append(base_entity)
                if len(matched_entities) >= limit:
                    break

            extracted_criteria = parsed.get("extracted_criteria") or {}
            summary = parsed.get("summary") or ""
        else:
            # Never return unverified candidates as false-positive matches if JSON parsing fails
            logger.warning("AI search agent returned non-JSON final output; returning empty matches.")
            extracted_criteria = {}
            summary = (
                final_content.strip()[:500]
                or f"Reviewed {len(candidates_by_id)} candidate(s), but none were confirmed as a match for this query."
            )
            matched_entities = []

        return {
            "results": matched_entities,
            "total": {"value": len(matched_entities), "relation": "eq"},
            "candidates_reviewed": len(candidates_by_id),
            "query": user_query,
            "agent": {
                "model": self.model,
                "extracted_criteria": extracted_criteria,
                "summary": summary,
                "searches_performed": tool_trace,
                "token_usage": usage_totals,
            },
            "source": "ai_search_agent",
            "status": "success",
        }


ai_search_agent_service = AISearchAgentService()
