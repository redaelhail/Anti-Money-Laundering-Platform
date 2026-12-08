import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import SessionLocal
from app.models import (
    Alert,
    MonitoredEntity,
    RiskLevel,
    RiskScore,
    ScoreType,
    SupervisedEntity,
    User,
    Watchlist,
)
from app.models.alert import AlertSeverity, AlertStatus, AlertType
from app.models.monitored_entity import EntityType, MonitoringStatus
from app.models.supervised_entity import EntityStatus
from app.models.watchlist import WatchlistStatus, WatchlistType
from app.services.fuzzy_matching import fuzzy_matching_service
from app.services.monitoring_scheduler import monitoring_scheduler
from app.services.moroccan_entities import moroccan_entities_service

logger = logging.getLogger(__name__)

COMPLIANCE_WATCHLIST_NAME = "ACAPS Compliance Drift Monitor"
COMPLIANCE_DATA_SOURCE = "compliance_drift"

_RISK_LEVEL_ORDER = {
    RiskLevel.LOW: 1,
    RiskLevel.MEDIUM: 2,
    RiskLevel.HIGH: 3,
    RiskLevel.CRITICAL: 4,
}


def _extract_entity_name(raw_entity: Dict[str, Any]) -> str:
    """Extract display name from a Yente or local JSONL entity payload."""
    if raw_entity.get("caption"):
        return str(raw_entity["caption"])
    if raw_entity.get("name"):
        return str(raw_entity["name"])
    props = raw_entity.get("properties") or {}
    names = props.get("name") or []
    if isinstance(names, list) and names:
        return str(names[0])
    if isinstance(names, str) and names:
        return names
    return str(raw_entity.get("id", "Unknown"))


def _extract_entity_aliases(raw_entity: Dict[str, Any]) -> List[str]:
    props = raw_entity.get("properties") or {}
    aliases: List[str] = []
    for key in ("name", "alias", "weakAlias", "previousName"):
        vals = props.get(key) or []
        if isinstance(vals, list):
            aliases.extend(str(v) for v in vals if v)
        elif isinstance(vals, str) and vals:
            aliases.append(vals)
    return aliases


class ContinuousScreeningService:
    """Service for performing continuous sanctions/PEP screening and supervised entity compliance monitoring."""

    def __init__(self) -> None:
        self.fuzzy_matcher = fuzzy_matching_service

    async def run_full_monitoring_cycle(
        self,
        user_id: Optional[int] = None,
        watchlist_id: Optional[int] = None,
        include_compliance_drift: bool = True,
        force: bool = False,
    ) -> Dict[str, Any]:
        """Run watchlist sanctions screening and supervised-entity compliance drift checks."""
        started_at = datetime.utcnow()
        errors: List[str] = []

        if watchlist_id is not None:
            wl_res = await self.process_watchlist(watchlist_id)
            watchlist_results = {
                "processed_watchlists": 1 if wl_res.get("processed", True) else 0,
                "entities_checked": wl_res.get("entities_checked", 0),
                "alerts_generated": wl_res.get("alerts_generated", 0),
                "errors": wl_res.get("errors", []),
            }
        else:
            watchlist_results = await self.process_all_watchlists(user_id=user_id, force=force)

        errors.extend(watchlist_results.get("errors", []))

        compliance_results = {
            "entities_evaluated": 0,
            "alerts_generated": 0,
            "breakdown": {
                "overdue_inspections": 0,
                "outdated_policy": 0,
                "outdated_training": 0,
                "risk_score_escalation": 0,
            },
            "errors": [],
        }

        if include_compliance_drift:
            db = SessionLocal()
            try:
                compliance_results = self.evaluate_supervised_entities_compliance(
                    db=db,
                    owner_user_id=user_id,
                )
            except Exception as exc:
                err = f"Compliance drift evaluation failed: {str(exc)}"
                logger.error(err)
                compliance_results["errors"].append(err)
            finally:
                db.close()

        errors.extend(compliance_results.get("errors", []))

        sanctions_alerts = watchlist_results.get("alerts_generated", 0)
        compliance_alerts = compliance_results.get("alerts_generated", 0)
        summary = {
            "ran_at": started_at.isoformat(),
            "mode": "lightweight" if settings.LIGHTWEIGHT_MODE else "full",
            "watchlists_processed": watchlist_results.get("processed_watchlists", 0),
            "entities_checked": watchlist_results.get("entities_checked", 0),
            "sanctions_alerts_generated": sanctions_alerts,
            "compliance_entities_evaluated": compliance_results.get("entities_evaluated", 0),
            "compliance_alerts_generated": compliance_alerts,
            "compliance_breakdown": compliance_results.get("breakdown", {}),
            "alerts_generated": sanctions_alerts + compliance_alerts,
            "errors": errors,
        }

        monitoring_scheduler.record_run(summary, error="; ".join(errors) if errors else None)
        return summary

    async def process_all_watchlists(
        self,
        user_id: Optional[int] = None,
        force: bool = False,
    ) -> Dict[str, Any]:
        """Process all active watchlists that are due for checking (or all active if force=True)."""
        db = SessionLocal()
        try:
            now = datetime.utcnow()
            query = db.query(Watchlist).filter(
                Watchlist.status == WatchlistStatus.ACTIVE,
                Watchlist.name != COMPLIANCE_WATCHLIST_NAME,
            )
            if user_id is not None:
                query = query.filter(Watchlist.user_id == user_id)
            if not force:
                query = query.filter(
                    or_(Watchlist.next_check.is_(None), Watchlist.next_check <= now)
                )

            due_watchlists = query.all()

            results: Dict[str, Any] = {
                "processed_watchlists": 0,
                "entities_checked": 0,
                "alerts_generated": 0,
                "errors": [],
            }

            for watchlist in due_watchlists:
                try:
                    watchlist_result = await self.process_watchlist(watchlist.id, db)
                    results["processed_watchlists"] += 1
                    results["entities_checked"] += watchlist_result["entities_checked"]
                    results["alerts_generated"] += watchlist_result["alerts_generated"]
                except Exception as exc:
                    error_msg = f"Error processing watchlist {watchlist.id}: {str(exc)}"
                    logger.error(error_msg)
                    results["errors"].append(error_msg)

            return results
        finally:
            db.close()

    async def process_watchlist(
        self, watchlist_id: int, db: Optional[Session] = None
    ) -> Dict[str, Any]:
        """Process a specific watchlist and its monitored entities."""
        if db is None:
            db = SessionLocal()
            close_db = True
        else:
            close_db = False

        try:
            watchlist = db.query(Watchlist).filter(Watchlist.id == watchlist_id).first()
            if not watchlist or watchlist.status != WatchlistStatus.ACTIVE:
                return {"processed": False, "entities_checked": 0, "alerts_generated": 0, "errors": []}

            entities = (
                db.query(MonitoredEntity)
                .filter(
                    and_(
                        MonitoredEntity.watchlist_id == watchlist_id,
                        MonitoredEntity.status == MonitoringStatus.ACTIVE,
                    )
                )
                .all()
            )

            alerts_generated = 0
            errors: List[str] = []

            for entity in entities:
                try:
                    entity_alerts = await self.check_entity(entity, watchlist, db)
                    alerts_generated += len(entity_alerts)
                    entity.last_checked = datetime.utcnow()
                except Exception as exc:
                    msg = f"Error checking entity {entity.id}: {str(exc)}"
                    logger.error(msg)
                    errors.append(msg)

            now = datetime.utcnow()
            watchlist.last_checked = now
            watchlist.next_check = now + timedelta(hours=watchlist.check_frequency_hours or 24)
            db.commit()

            return {
                "processed": True,
                "entities_checked": len(entities),
                "alerts_generated": alerts_generated,
                "errors": errors,
            }
        finally:
            if close_db:
                db.close()

    async def check_entity(
        self, entity: MonitoredEntity, watchlist: Watchlist, db: Session
    ) -> List[Alert]:
        """Check a monitored entity against sanctions/PEP databases."""
        alerts: List[Alert] = []

        try:
            search_params = self._prepare_search_params(entity, watchlist)

            for data_source in self._get_data_sources(watchlist.watchlist_type):
                try:
                    matches = await self._search_data_source(search_params, data_source)

                    for match in matches:
                        alert = await self._evaluate_match(entity, match, data_source, db)
                        if alert:
                            alerts.append(alert)
                except Exception as exc:
                    logger.error(
                        "Error searching %s for entity %s: %s", data_source, entity.id, exc
                    )

            if alerts:
                entity.last_match_score = int(round(max(alert.match_score for alert in alerts)))
                entity.total_alerts = (entity.total_alerts or 0) + len(alerts)

        except Exception as exc:
            logger.error("Error in check_entity for entity %s: %s", entity.id, exc)

        return alerts

    def _prepare_search_params(
        self, entity: MonitoredEntity, watchlist: Watchlist
    ) -> Dict[str, Any]:
        """Prepare search parameters based on entity information."""
        params: Dict[str, Any] = {
            "name": entity.name,
            "entity_type": entity.entity_type.value if entity.entity_type else "person",
            "exact_match": bool(entity.exact_match_only),
            "minimum_score": max(entity.minimum_score or 70, watchlist.alert_threshold or 70),
        }

        if entity.birth_date:
            params["birth_date"] = entity.birth_date
        if entity.nationality:
            params["nationality"] = entity.nationality
        if entity.country:
            params["country"] = entity.country
        if entity.passport_number:
            params["passport_number"] = entity.passport_number
        if entity.national_id:
            params["national_id"] = entity.national_id
        if entity.registration_number:
            params["registration_number"] = entity.registration_number
        if entity.aliases:
            params["aliases"] = entity.aliases

        return params

    def _get_data_sources(self, watchlist_type: WatchlistType) -> List[str]:
        """Get appropriate data sources based on watchlist type."""
        if watchlist_type == WatchlistType.SANCTIONS:
            return ["opensanctions"]
        if watchlist_type == WatchlistType.PEP:
            return ["opensanctions_pep"]
        if watchlist_type == WatchlistType.ADVERSE_MEDIA:
            return ["adverse_media"]
        return ["opensanctions"]

    async def _search_data_source(
        self, search_params: Dict[str, Any], data_source: str
    ) -> List[Dict[str, Any]]:
        """Search a specific data source for matches."""
        try:
            if data_source.startswith("opensanctions"):
                return await self._search_opensanctions(search_params, data_source)
            if data_source == "adverse_media":
                return await self._search_adverse_media(search_params)
            return []
        except Exception as exc:
            logger.error("Error searching %s: %s", data_source, exc)
            return []

    async def _search_opensanctions(
        self, search_params: Dict[str, Any], data_source: str
    ) -> List[Dict[str, Any]]:
        """Search OpenSanctions Yente (full mode) and/or local JSONL datasets (lightweight/fallback)."""
        query_name = search_params["name"]
        min_score = float(search_params.get("minimum_score", 70))
        exact_only = bool(search_params.get("exact_match", False))
        schema_map = {
            "person": "Person",
            "organization": "Company",
            "vessel": "Vessel",
        }
        schema_filter = schema_map.get(search_params.get("entity_type", ""))

        raw_candidates: List[Dict[str, Any]] = []

        # 1. Local public-domain & Moroccan PEP/sanctions datasets (always fast, works in lightweight mode)
        try:
            local_hits = moroccan_entities_service.search_entities(
                query_name,
                schema_filter=schema_filter if schema_filter == "Person" else None,
            )
            raw_candidates.extend(local_hits[:30])
        except Exception as exc:
            logger.warning("Local entity search error: %s", exc)

        # 2. Yente OpenSanctions API (full mode only)
        if not settings.LIGHTWEIGHT_MODE and settings.OPENSANCTIONS_BASE_URL:
            try:
                async with httpx.AsyncClient(timeout=min(10, settings.OPENSANCTIONS_TIMEOUT)) as client:
                    params: Dict[str, Any] = {"q": query_name, "limit": 25}
                    if schema_filter:
                        params["schema"] = schema_filter
                    resp = await client.get(
                        f"{settings.OPENSANCTIONS_BASE_URL.rstrip('/')}/search/default",
                        params=params,
                    )
                    if resp.status_code == 200:
                        yente_results = resp.json().get("results", [])
                        raw_candidates.extend(yente_results)
            except Exception as exc:
                logger.warning("Yente search unavailable, using local datasets only: %s", exc)

        # Deduplicate & score candidates
        seen_keys = set()
        filtered_results: List[Dict[str, Any]] = []
        pep_only = "pep" in data_source.lower()

        for cand in raw_candidates:
            cand_name = _extract_entity_name(cand)
            cand_key = cand.get("id") or cand_name.lower()
            if cand_key in seen_keys:
                continue
            seen_keys.add(cand_key)

            props = cand.get("properties") or {}
            topics = [str(t).lower() for t in (props.get("topics") or cand.get("topics") or [])]
            datasets = [str(d).lower() for d in (cand.get("datasets") or [])]

            if pep_only and not (
                any("pep" in t or "role." in t for t in topics)
                or any("pep" in d or "moroccan" in d for d in datasets)
            ):
                continue

            aliases = _extract_entity_aliases(cand)
            match_result = self.fuzzy_matcher.match_names(query_name, cand_name, aliases)

            # Also consider local service's own score if provided
            existing_score = cand.get("score")
            if isinstance(existing_score, (int, float)):
                # Local service may return 0-1 or 0-100
                normalized_existing = existing_score * 100.0 if existing_score <= 1.0 else float(existing_score)
            else:
                normalized_existing = 0.0

            score = round(max(match_result.score, normalized_existing), 1)
            if exact_only and match_result.match_type != "exact" and score < 95.0:
                continue
            if score < min_score:
                continue

            filtered_results.append(
                {
                    "id": cand.get("id"),
                    "name": cand_name,
                    "schema": cand.get("schema"),
                    "match_score": min(100.0, score),
                    "match_type": match_result.match_type,
                    "datasets": cand.get("datasets", []),
                    "sanctions_lists": cand.get("datasets", []),
                    "topics": props.get("topics", []),
                    "nationality": props.get("nationality", []) or props.get("country", []),
                    "country": props.get("country", []),
                    "birth_date": (props.get("birthDate") or [None])[0],
                    "data_source": data_source,
                }
            )

        filtered_results.sort(key=lambda item: item["match_score"], reverse=True)
        return filtered_results[:10]

    async def _search_adverse_media(self, search_params: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Search adverse media sources for mentions."""
        return []

    async def _evaluate_match(
        self, entity: MonitoredEntity, match: Dict[str, Any], data_source: str, db: Session
    ) -> Optional[Alert]:
        """Evaluate if a match should generate an alert."""
        match_score = float(match.get("match_score", 0))
        if match_score < (entity.minimum_score or 70):
            return None

        matched_name = match.get("name", "")
        existing_alert = (
            db.query(Alert)
            .filter(
                and_(
                    Alert.monitored_entity_id == entity.id,
                    Alert.matched_entity_name == matched_name,
                    Alert.data_source == data_source,
                    Alert.status.in_(
                        [AlertStatus.NEW, AlertStatus.REVIEWED, AlertStatus.ACKNOWLEDGED, AlertStatus.ESCALATED]
                    ),
                )
            )
            .order_by(Alert.triggered_at.desc())
            .first()
        )

        alert_type = AlertType.NEW_MATCH
        severity = self._determine_severity(match_score)
        previous_score = None

        if existing_alert:
            if match_score > existing_alert.match_score + 5:
                alert_type = AlertType.SCORE_INCREASE
                previous_score = existing_alert.match_score
            else:
                return None

        alert = Alert(
            watchlist_id=entity.watchlist_id,
            monitored_entity_id=entity.id,
            alert_type=alert_type,
            severity=severity,
            matched_entity_name=matched_name,
            match_score=match_score,
            previous_score=previous_score,
            sanctions_data={**match, "category": "sanctions"},
            data_source=data_source,
            list_type=self._determine_list_type(match, data_source),
            title=self._generate_alert_title(entity, match, alert_type),
            description=self._generate_alert_description(entity, match, match_score),
            risk_assessment=self._generate_risk_assessment(match, match_score),
        )

        db.add(alert)
        db.commit()
        db.refresh(alert)
        return alert

    # ------------------------------------------------------------------
    # Supervised Entity Compliance Drift Monitoring
    # ------------------------------------------------------------------

    def _get_or_create_compliance_watchlist(
        self, db: Session, owner_user_id: Optional[int] = None
    ) -> Optional[Watchlist]:
        """Ensure a dedicated system Watchlist exists for supervised entity compliance alerts."""
        watchlist = (
            db.query(Watchlist)
            .filter(Watchlist.name == COMPLIANCE_WATCHLIST_NAME)
            .first()
        )
        if watchlist:
            return watchlist

        if owner_user_id is None:
            owner = (
                db.query(User)
                .filter(User.is_active == True)
                .order_by(User.is_superuser.desc(), User.id.asc())
                .first()
            )
            if not owner:
                return None
            owner_user_id = owner.id

        now = datetime.utcnow()
        watchlist = Watchlist(
            name=COMPLIANCE_WATCHLIST_NAME,
            description="Automated ACAPS LBC/FT compliance drift monitoring for supervised entities (overdue inspections, outdated policy/training, risk score escalations).",
            user_id=owner_user_id,
            status=WatchlistStatus.ACTIVE,
            watchlist_type=WatchlistType.CUSTOM,
            check_frequency_hours=24,
            last_checked=now,
            next_check=now + timedelta(hours=24),
            email_notifications=True,
            alert_threshold=60,
        )
        db.add(watchlist)
        db.flush()
        return watchlist

    def _get_or_create_compliance_monitored_entity(
        self, db: Session, watchlist: Watchlist, entity: SupervisedEntity
    ) -> MonitoredEntity:
        """Link a SupervisedEntity to a MonitoredEntity entry under the compliance watchlist."""
        tag_marker = f"supervised_entity_id:{entity.id}"
        existing_entities = (
            db.query(MonitoredEntity)
            .filter(MonitoredEntity.watchlist_id == watchlist.id)
            .all()
        )
        for me in existing_entities:
            tags = me.tags if isinstance(me.tags, list) else []
            if tag_marker in tags or (
                entity.registration_number
                and me.registration_number == entity.registration_number
            ):
                if me.name != entity.denomination:
                    me.name = entity.denomination
                return me

        monitored = MonitoredEntity(
            watchlist_id=watchlist.id,
            name=entity.denomination,
            entity_type=EntityType.ORGANIZATION,
            country=entity.country or "Morocco",
            registration_number=entity.registration_number,
            status=MonitoringStatus.ACTIVE,
            minimum_score=60,
            notes=f"Auto-tracked supervised entity #{entity.id} ({entity.category.value if entity.category else 'N/A'})",
            tags=["supervised_entity", tag_marker],
        )
        db.add(monitored)
        db.flush()
        return monitored

    def _has_open_compliance_alert(
        self,
        db: Session,
        monitored_entity_id: int,
        list_type: str,
        score_signature: Optional[float] = None,
    ) -> bool:
        """Avoid duplicating already-open compliance drift alerts."""
        existing = (
            db.query(Alert)
            .filter(
                and_(
                    Alert.monitored_entity_id == monitored_entity_id,
                    Alert.data_source == COMPLIANCE_DATA_SOURCE,
                    Alert.list_type == list_type,
                    Alert.status.in_(
                        [AlertStatus.NEW, AlertStatus.REVIEWED, AlertStatus.ACKNOWLEDGED, AlertStatus.ESCALATED]
                    ),
                )
            )
            .order_by(Alert.triggered_at.desc())
            .first()
        )
        if not existing:
            return False
        if score_signature is not None and abs((existing.match_score or 0.0) - score_signature) >= 1.0:
            return False
        return True

    def evaluate_supervised_entities_compliance(
        self, db: Session, owner_user_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Evaluate SupervisedEntity records and generate compliance drift alerts for:
        1. Overdue inspections (next_inspection_due < now)
        2. Missing or outdated LBC/FT policy / training (> 12 months)
        3. Significant RiskScore increases (level jump to high/critical, or score increase >= 15 points)
        """
        now = datetime.utcnow()
        twelve_months_ago = now - timedelta(days=365)

        entities = (
            db.query(SupervisedEntity)
            .filter(SupervisedEntity.status != EntityStatus.INACTIVE)
            .all()
        )

        breakdown = {
            "overdue_inspections": 0,
            "outdated_policy": 0,
            "outdated_training": 0,
            "risk_score_escalation": 0,
        }

        if not entities:
            return {
                "entities_evaluated": 0,
                "alerts_generated": 0,
                "breakdown": breakdown,
                "errors": [],
            }

        compliance_watchlist = self._get_or_create_compliance_watchlist(db, owner_user_id)
        if not compliance_watchlist:
            return {
                "entities_evaluated": len(entities),
                "alerts_generated": 0,
                "breakdown": breakdown,
                "errors": ["No active user available to own compliance drift watchlist"],
            }

        alerts_created = 0
        errors: List[str] = []

        for entity in entities:
            try:
                monitored = self._get_or_create_compliance_monitored_entity(
                    db, compliance_watchlist, entity
                )
                entity_alerts_added = 0

                # 1. Overdue inspections (next_inspection_due < now)
                if entity.next_inspection_due and entity.next_inspection_due < now:
                    days_overdue = (now - entity.next_inspection_due).days
                    list_type = "Compliance Drift: Overdue Inspection"
                    if not self._has_open_compliance_alert(db, monitored.id, list_type):
                        if days_overdue >= 90:
                            severity = AlertSeverity.CRITICAL
                            score = 95.0
                        elif days_overdue >= 30:
                            severity = AlertSeverity.HIGH
                            score = 85.0
                        else:
                            severity = AlertSeverity.MEDIUM
                            score = 72.0

                        alert = Alert(
                            watchlist_id=compliance_watchlist.id,
                            monitored_entity_id=monitored.id,
                            alert_type=AlertType.STATUS_CHANGE,
                            severity=severity,
                            status=AlertStatus.NEW,
                            matched_entity_name=entity.denomination,
                            match_score=score,
                            data_source=COMPLIANCE_DATA_SOURCE,
                            list_type=list_type,
                            title=f"Overdue Inspection: {entity.denomination}",
                            description=(
                                f"Supervised entity '{entity.denomination}' has an overdue regulatory inspection. "
                                f"Scheduled due date was {entity.next_inspection_due.strftime('%Y-%m-%d')} "
                                f"({days_overdue} days overdue)."
                            ),
                            risk_assessment=(
                                f"Compliance Drift Type: Overdue Inspection\n"
                                f"Days Overdue: {days_overdue}\n"
                                f"City: {entity.city or 'N/A'} | Rating: {entity.compliance_rating or 'Unrated'}\n\n"
                                f"Recommended Actions:\n"
                                f"- Schedule on-site or documentary ACAPS control mission immediately\n"
                                f"- Request updated LBC/FT self-assessment questionnaire"
                            ),
                            sanctions_data={
                                "category": "compliance_drift",
                                "drift_type": "overdue_inspection",
                                "supervised_entity_id": entity.id,
                                "entity_name": entity.denomination,
                                "city": entity.city,
                                "next_inspection_due": entity.next_inspection_due.isoformat(),
                                "days_overdue": days_overdue,
                            },
                        )
                        db.add(alert)
                        alerts_created += 1
                        entity_alerts_added += 1
                        breakdown["overdue_inspections"] += 1

                # 2a. Missing or outdated LBC/FT Policy (> 12 months)
                policy_missing = entity.lbc_ft_policy_date is None
                policy_outdated = (
                    entity.lbc_ft_policy_date is not None
                    and entity.lbc_ft_policy_date < twelve_months_ago
                )
                if policy_missing or policy_outdated:
                    list_type = "Compliance Drift: LBC/FT Policy"
                    if not self._has_open_compliance_alert(db, monitored.id, list_type):
                        months_old = (
                            None
                            if policy_missing
                            else round((now - entity.lbc_ft_policy_date).days / 30.4, 1)
                        )
                        severity = (
                            AlertSeverity.HIGH
                            if policy_missing or (months_old is not None and months_old >= 18)
                            else AlertSeverity.MEDIUM
                        )
                        score = 84.0 if severity == AlertSeverity.HIGH else 74.0
                        reason = (
                            "No LBC/FT policy date is recorded"
                            if policy_missing
                            else f"LBC/FT policy was last updated on {entity.lbc_ft_policy_date.strftime('%Y-%m-%d')} ({months_old} months ago, exceeding the 12-month threshold)"
                        )
                        alert = Alert(
                            watchlist_id=compliance_watchlist.id,
                            monitored_entity_id=monitored.id,
                            alert_type=AlertType.DATA_UPDATE,
                            severity=severity,
                            status=AlertStatus.NEW,
                            matched_entity_name=entity.denomination,
                            match_score=score,
                            data_source=COMPLIANCE_DATA_SOURCE,
                            list_type=list_type,
                            title=f"{'Missing' if policy_missing else 'Outdated'} LBC/FT Policy: {entity.denomination}",
                            description=f"{reason} for '{entity.denomination}'.",
                            risk_assessment=(
                                f"Compliance Drift Type: LBC/FT Policy Currency\n"
                                f"Policy Date: {entity.lbc_ft_policy_date.strftime('%Y-%m-%d') if entity.lbc_ft_policy_date else 'Missing'}\n\n"
                                f"Recommended Actions:\n"
                                f"- Obtain board-approved updated LBC/FT policy aligned with Law 43-05 / ACAPS circular\n"
                                f"- Verify LBC contact officer sign-off"
                            ),
                            sanctions_data={
                                "category": "compliance_drift",
                                "drift_type": "outdated_lbc_policy",
                                "supervised_entity_id": entity.id,
                                "entity_name": entity.denomination,
                                "policy_missing": policy_missing,
                                "lbc_ft_policy_date": entity.lbc_ft_policy_date.isoformat()
                                if entity.lbc_ft_policy_date
                                else None,
                                "months_old": months_old,
                            },
                        )
                        db.add(alert)
                        alerts_created += 1
                        entity_alerts_added += 1
                        breakdown["outdated_policy"] += 1

                # 2b. Missing or outdated LBC/FT Training (> 12 months)
                training_missing = entity.lbc_ft_training_date is None
                training_outdated = (
                    entity.lbc_ft_training_date is not None
                    and entity.lbc_ft_training_date < twelve_months_ago
                )
                if training_missing or training_outdated:
                    list_type = "Compliance Drift: LBC/FT Training"
                    if not self._has_open_compliance_alert(db, monitored.id, list_type):
                        months_old = (
                            None
                            if training_missing
                            else round((now - entity.lbc_ft_training_date).days / 30.4, 1)
                        )
                        severity = (
                            AlertSeverity.HIGH
                            if training_missing or (months_old is not None and months_old >= 18)
                            else AlertSeverity.MEDIUM
                        )
                        score = 82.0 if severity == AlertSeverity.HIGH else 72.0
                        reason = (
                            "No LBC/FT staff training date is recorded"
                            if training_missing
                            else f"Last LBC/FT training took place on {entity.lbc_ft_training_date.strftime('%Y-%m-%d')} ({months_old} months ago, exceeding the 12-month threshold)"
                        )
                        alert = Alert(
                            watchlist_id=compliance_watchlist.id,
                            monitored_entity_id=monitored.id,
                            alert_type=AlertType.DATA_UPDATE,
                            severity=severity,
                            status=AlertStatus.NEW,
                            matched_entity_name=entity.denomination,
                            match_score=score,
                            data_source=COMPLIANCE_DATA_SOURCE,
                            list_type=list_type,
                            title=f"{'Missing' if training_missing else 'Outdated'} LBC/FT Training: {entity.denomination}",
                            description=f"{reason} for '{entity.denomination}'.",
                            risk_assessment=(
                                f"Compliance Drift Type: Annual LBC/FT Training\n"
                                f"Last Training Date: {entity.lbc_ft_training_date.strftime('%Y-%m-%d') if entity.lbc_ft_training_date else 'Missing'}\n\n"
                                f"Recommended Actions:\n"
                                f"- Mandate annual LBC/FT refresher training for front-office and compliance teams\n"
                                f"- Collect attendance logs and certification records"
                            ),
                            sanctions_data={
                                "category": "compliance_drift",
                                "drift_type": "outdated_lbc_training",
                                "supervised_entity_id": entity.id,
                                "entity_name": entity.denomination,
                                "training_missing": training_missing,
                                "lbc_ft_training_date": entity.lbc_ft_training_date.isoformat()
                                if entity.lbc_ft_training_date
                                else None,
                                "months_old": months_old,
                            },
                        )
                        db.add(alert)
                        alerts_created += 1
                        entity_alerts_added += 1
                        breakdown["outdated_training"] += 1

                # 3. Significant RiskScore increases (level jump to high/critical or >= +15 pts)
                risk_alert_created = self._check_risk_score_drift(
                    db, compliance_watchlist, monitored, entity
                )
                if risk_alert_created:
                    alerts_created += 1
                    entity_alerts_added += 1
                    breakdown["risk_score_escalation"] += 1

                monitored.last_checked = now
                if entity_alerts_added > 0:
                    monitored.total_alerts = (monitored.total_alerts or 0) + entity_alerts_added

            except Exception as exc:
                err = f"Compliance check failed for entity {entity.id}: {str(exc)}"
                logger.error(err)
                errors.append(err)

        compliance_watchlist.last_checked = now
        compliance_watchlist.next_check = now + timedelta(
            hours=compliance_watchlist.check_frequency_hours or 24
        )
        db.commit()

        return {
            "entities_evaluated": len(entities),
            "alerts_generated": alerts_created,
            "breakdown": breakdown,
            "errors": errors,
        }

    def _check_risk_score_drift(
        self,
        db: Session,
        compliance_watchlist: Watchlist,
        monitored: MonitoredEntity,
        entity: SupervisedEntity,
    ) -> bool:
        """Detect level jump to high/critical or score increase >= 15 points on latest RiskScore."""
        # Prefer NET_RISK history; fall back to INHERENT_RISK if no NET_RISK exists
        target_scores: List[RiskScore] = []
        for score_type in (ScoreType.NET_RISK, ScoreType.INHERENT_RISK):
            scores = (
                db.query(RiskScore)
                .filter(
                    and_(
                        RiskScore.entity_id == entity.id,
                        RiskScore.score_type == score_type,
                    )
                )
                .order_by(RiskScore.scoring_date.desc(), RiskScore.id.desc())
                .limit(2)
                .all()
            )
            if scores:
                target_scores = scores
                break

        if not target_scores:
            return False

        latest = target_scores[0]
        latest_val = round(float(latest.score_value + (latest.expert_adjustment or 0.0)), 1)
        previous = target_scores[1] if len(target_scores) > 1 else None
        prev_val = (
            round(float(previous.score_value + (previous.expert_adjustment or 0.0)), 1)
            if previous
            else None
        )

        delta = round(latest_val - prev_val, 1) if prev_val is not None else None
        jumped_to_high_or_critical = False
        if previous is not None:
            prev_rank = _RISK_LEVEL_ORDER.get(previous.risk_level, 0)
            curr_rank = _RISK_LEVEL_ORDER.get(latest.risk_level, 0)
            if curr_rank >= _RISK_LEVEL_ORDER[RiskLevel.HIGH] and curr_rank > prev_rank:
                jumped_to_high_or_critical = True
        elif latest.risk_level in (RiskLevel.HIGH, RiskLevel.CRITICAL):
            # Newly scored entity directly at HIGH or CRITICAL risk
            jumped_to_high_or_critical = True

        large_score_jump = delta is not None and delta >= 15.0

        if not (jumped_to_high_or_critical or large_score_jump):
            return False

        list_type = "Compliance Drift: Risk Score Escalation"
        if self._has_open_compliance_alert(db, monitored.id, list_type, score_signature=latest_val):
            return False

        if latest.risk_level == RiskLevel.CRITICAL or (delta is not None and delta >= 25.0):
            severity = AlertSeverity.CRITICAL
        else:
            severity = AlertSeverity.HIGH

        if previous is not None and delta is not None:
            desc = (
                f"Risk score ({latest.score_type.value}) for '{entity.denomination}' increased from "
                f"{prev_val:.1f} ({previous.risk_level.value.upper()}) to {latest_val:.1f} "
                f"({latest.risk_level.value.upper()}), a change of +{delta:.1f} points."
            )
        else:
            desc = (
                f"Entity '{entity.denomination}' reached {latest.risk_level.value.upper()} risk level "
                f"with a {latest.score_type.value} score of {latest_val:.1f}/100."
            )

        alert = Alert(
            watchlist_id=compliance_watchlist.id,
            monitored_entity_id=monitored.id,
            alert_type=AlertType.SCORE_INCREASE,
            severity=severity,
            status=AlertStatus.NEW,
            matched_entity_name=entity.denomination,
            match_score=latest_val,
            previous_score=prev_val,
            data_source=COMPLIANCE_DATA_SOURCE,
            list_type=list_type,
            title=f"Risk Escalation ({latest.risk_level.value.upper()}): {entity.denomination}",
            description=desc,
            risk_assessment=(
                f"Compliance Drift Type: Risk Score Escalation\n"
                f"Score Type: {latest.score_type.value}\n"
                f"Current Score: {latest_val:.1f} ({latest.risk_level.value.upper()})\n"
                f"Previous Score: {f'{prev_val:.1f} ({previous.risk_level.value.upper()})' if previous else 'N/A'}\n"
                f"Period: {latest.scoring_period or 'N/A'}\n\n"
                f"Recommended Actions:\n"
                f"- Review domain score drivers and DMR remediation plan\n"
                f"- Escalate to ACAPS supervisory committee for enhanced monitoring"
            ),
            sanctions_data={
                "category": "compliance_drift",
                "drift_type": "risk_score_escalation",
                "supervised_entity_id": entity.id,
                "entity_name": entity.denomination,
                "score_id": latest.id,
                "score_type": latest.score_type.value,
                "current_score": latest_val,
                "previous_score": prev_val,
                "score_delta": delta,
                "risk_level": latest.risk_level.value,
                "previous_risk_level": previous.risk_level.value if previous else None,
                "scoring_period": latest.scoring_period,
            },
        )
        db.add(alert)
        return True

    # ------------------------------------------------------------------
    # Formatting Helpers
    # ------------------------------------------------------------------

    def _determine_severity(self, match_score: float) -> AlertSeverity:
        if match_score >= 95:
            return AlertSeverity.CRITICAL
        if match_score >= 85:
            return AlertSeverity.HIGH
        if match_score >= 75:
            return AlertSeverity.MEDIUM
        return AlertSeverity.LOW

    def _determine_list_type(self, match: Dict[str, Any], data_source: str) -> str:
        if "pep" in data_source.lower():
            return "PEP"
        if "sanctions" in data_source.lower():
            return "Sanctions"
        if "adverse" in data_source.lower():
            return "Adverse Media"
        return match.get("list_type", "Sanctions")

    def _generate_alert_title(
        self, entity: MonitoredEntity, match: Dict[str, Any], alert_type: AlertType
    ) -> str:
        if alert_type == AlertType.NEW_MATCH:
            return f"New match found for {entity.name}"
        if alert_type == AlertType.SCORE_INCREASE:
            return f"Match score increased for {entity.name}"
        return f"Alert for {entity.name}"

    def _generate_alert_description(
        self, entity: MonitoredEntity, match: Dict[str, Any], match_score: float
    ) -> str:
        return (
            f"Entity '{entity.name}' matched with '{match.get('name', '')}' with a score of "
            f"{match_score:.1f}%. Data source: {match.get('data_source', 'OpenSanctions')}. "
            f"Please review this match to determine if further action is required."
        )

    def _generate_risk_assessment(self, match: Dict[str, Any], match_score: float) -> str:
        risk_level = "HIGH" if match_score >= 90 else "MEDIUM" if match_score >= 80 else "LOW"
        assessment = f"Risk Level: {risk_level} (Score: {match_score:.1f}%)\n\n"

        if match.get("sanctions_lists"):
            assessment += f"Sanctions Lists: {', '.join(str(x) for x in match.get('sanctions_lists', []))}\n"
        if match.get("birth_date"):
            assessment += f"Birth Date: {match.get('birth_date')}\n"
        if match.get("nationality"):
            nat = match.get("nationality")
            nat_str = ", ".join(str(x) for x in nat) if isinstance(nat, list) else str(nat)
            assessment += f"Nationality: {nat_str}\n"

        assessment += "\nRecommended Actions:\n"
        if match_score >= 90:
            assessment += "- Immediate review required\n- Consider transaction blocking\n- Escalate to compliance team"
        elif match_score >= 80:
            assessment += "- Review within 24 hours\n- Enhanced due diligence recommended\n- Document review decision"
        else:
            assessment += "- Standard review process\n- Consider additional screening\n- Monitor for updates"
        return assessment
