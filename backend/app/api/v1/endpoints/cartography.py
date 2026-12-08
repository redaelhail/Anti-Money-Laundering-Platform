"""
LBC/FT Cartography API Endpoints

Provides three analytical views over supervised entities, risk scores, directors,
LBC contacts, monitored entities, and alerts:
1. GET /api/v1/cartography/risk-matrix  - Inherent Risk vs DMR 4x4 matrix + scatter data + KPIs
2. GET /api/v1/cartography/geographic   - Moroccan city/region risk map + cross-border exposure
3. GET /api/v1/cartography/network      - Entity / Director / LBC Contact / Alert relationship graph
"""

from __future__ import annotations

import unicodedata
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional, Set, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload, selectinload
import logging

from app.core.auth import get_current_user
from app.database import get_db
from app.models import (
    Alert,
    EntityDirector,
    EntityLBCContact,
    MonitoredEntity,
    RiskLevel,
    RiskScore,
    ScoreType,
    SupervisedEntity,
    User,
)
from app.models.alert import AlertStatus
from app.services.continuous_screening_service import COMPLIANCE_DATA_SOURCE

router = APIRouter()
logger = logging.getLogger(__name__)

OPEN_ALERT_STATUSES = {AlertStatus.NEW, AlertStatus.REVIEWED, AlertStatus.ESCALATED}

RISK_LEVELS = ["low", "medium", "high", "critical"]

# Built-in Moroccan city coordinates & administrative regions (zero external geocoding required)
MOROCCO_CITIES: Dict[str, Dict[str, Any]] = {
    "casablanca": {"name": "Casablanca", "region": "Casablanca-Settat", "lat": 33.5731, "lng": -7.5898},
    "rabat": {"name": "Rabat", "region": "Rabat-Salé-Kénitra", "lat": 34.0209, "lng": -6.8416},
    "tangier": {"name": "Tangier", "region": "Tanger-Tétouan-Al Hoceïma", "lat": 35.7595, "lng": -5.8340},
    "tanger": {"name": "Tangier", "region": "Tanger-Tétouan-Al Hoceïma", "lat": 35.7595, "lng": -5.8340},
    "marrakech": {"name": "Marrakech", "region": "Marrakech-Safi", "lat": 31.6295, "lng": -7.9811},
    "marrakesh": {"name": "Marrakech", "region": "Marrakech-Safi", "lat": 31.6295, "lng": -7.9811},
    "fes": {"name": "Fès", "region": "Fès-Meknès", "lat": 34.0181, "lng": -5.0078},
    "fez": {"name": "Fès", "region": "Fès-Meknès", "lat": 34.0181, "lng": -5.0078},
    "agadir": {"name": "Agadir", "region": "Souss-Massa", "lat": 30.4278, "lng": -9.5981},
    "oujda": {"name": "Oujda", "region": "Oriental", "lat": 34.6814, "lng": -1.9086},
    "meknes": {"name": "Meknès", "region": "Fès-Meknès", "lat": 33.8935, "lng": -5.5473},
    "kenitra": {"name": "Kénitra", "region": "Rabat-Salé-Kénitra", "lat": 34.2610, "lng": -6.5802},
    "tetouan": {"name": "Tétouan", "region": "Tanger-Tétouan-Al Hoceïma", "lat": 35.5889, "lng": -5.3626},
    "sale": {"name": "Salé", "region": "Rabat-Salé-Kénitra", "lat": 34.0531, "lng": -6.7985},
    "mohammedia": {"name": "Mohammedia", "region": "Casablanca-Settat", "lat": 33.6861, "lng": -7.3829},
    "el jadida": {"name": "El Jadida", "region": "Casablanca-Settat", "lat": 33.2316, "lng": -8.5007},
    "safi": {"name": "Safi", "region": "Marrakech-Safi", "lat": 32.2994, "lng": -9.2372},
    "beni mellal": {"name": "Béni Mellal", "region": "Béni Mellal-Khénifra", "lat": 32.3373, "lng": -6.3498},
    "nador": {"name": "Nador", "region": "Oriental", "lat": 35.1681, "lng": -2.9335},
    "taza": {"name": "Taza", "region": "Fès-Meknès", "lat": 34.2133, "lng": -4.0103},
    "settat": {"name": "Settat", "region": "Casablanca-Settat", "lat": 33.0010, "lng": -7.6166},
    "laayoune": {"name": "Laâyoune", "region": "Laâyoune-Sakia El Hamra", "lat": 27.1253, "lng": -13.1625},
    "dakhla": {"name": "Dakhla", "region": "Dakhla-Oued Ed-Dahab", "lat": 23.6848, "lng": -15.9570},
    "essaouira": {"name": "Essaouira", "region": "Marrakech-Safi", "lat": 31.5085, "lng": -9.7595},
    "ouarzazate": {"name": "Ouarzazate", "region": "Drâa-Tafilalet", "lat": 30.9335, "lng": -6.9370},
    "errachidia": {"name": "Errachidia", "region": "Drâa-Tafilalet", "lat": 31.9314, "lng": -4.4266},
    "guelmim": {"name": "Guelmim", "region": "Guelmim-Oued Noun", "lat": 28.9870, "lng": -10.0574},
    "khouribga": {"name": "Khouribga", "region": "Béni Mellal-Khénifra", "lat": 32.8811, "lng": -6.9063},
    "berrechid": {"name": "Berrechid", "region": "Casablanca-Settat", "lat": 33.2655, "lng": -7.5875},
    "al hoceima": {"name": "Al Hoceïma", "region": "Tanger-Tétouan-Al Hoceïma", "lat": 35.2517, "lng": -3.9372},
    "larache": {"name": "Larache", "region": "Tanger-Tétouan-Al Hoceïma", "lat": 35.1932, "lng": -6.1557},
    "temara": {"name": "Témara", "region": "Rabat-Salé-Kénitra", "lat": 33.9287, "lng": -6.9066},
}


def _norm(value: Optional[str]) -> str:
    if not value:
        return ""
    nfkd = unicodedata.normalize("NFKD", str(value))
    stripped = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return " ".join(stripped.lower().strip().split())


def _resolve_city_geo(raw_city: Optional[str]) -> Dict[str, Any]:
    key = _norm(raw_city)
    if key in MOROCCO_CITIES:
        return MOROCCO_CITIES[key]
    for city_key, info in MOROCCO_CITIES.items():
        if key and (city_key in key or key in city_key):
            return info
    display = raw_city.strip() if raw_city and raw_city.strip() else "Unassigned"
    return {
        "name": display,
        "region": "Other / Unassigned",
        "lat": 31.7917,
        "lng": -7.0926,
    }


def _score_to_risk_level(score: float) -> str:
    if score >= 80.0:
        return "critical"
    if score >= 60.0:
        return "high"
    if score >= 40.0:
        return "medium"
    return "low"


def _dmr_to_risk_band(dmr_score: float) -> str:
    """
    Higher DMR = stronger controls = lower control weakness risk.
    Maps DMR maturity score (0-100) to control-risk band:
      >= 80 -> low      (Strong DMR)
      60-79 -> medium   (Adequate DMR)
      40-59 -> high     (Weak DMR)
      < 40  -> critical (Deficient DMR)
    """
    if dmr_score >= 80.0:
        return "low"
    if dmr_score >= 60.0:
        return "medium"
    if dmr_score >= 40.0:
        return "high"
    return "critical"


def _extract_entity_scores(
    entity: SupervisedEntity,
    scoring_period: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Extract latest inherent_risk, risk_management_device (DMR), net_risk, risk_level,
    and merged domain_scores for a SupervisedEntity.
    If scoring_period is supplied and entity has no scores in that period, returns None.
    """
    scores = list(entity.risk_scores or [])
    if scoring_period:
        scores = [s for s in scores if (s.scoring_period or "") == scoring_period]
        if not scores:
            return None

    latest_by_type: Dict[ScoreType, RiskScore] = {}
    for s in sorted(
        scores,
        key=lambda x: (x.is_current is True, x.scoring_date or datetime.min, x.id),
        reverse=True,
    ):
        if s.score_type not in latest_by_type:
            latest_by_type[s.score_type] = s

    inherent_obj = latest_by_type.get(ScoreType.INHERENT_RISK)
    dmr_obj = latest_by_type.get(ScoreType.RISK_MANAGEMENT_DEVICE)
    net_obj = latest_by_type.get(ScoreType.NET_RISK)

    has_scores = bool(latest_by_type)

    inherent_val = (
        round(float(inherent_obj.score_value + (inherent_obj.expert_adjustment or 0.0)), 2)
        if inherent_obj
        else None
    )
    dmr_val = (
        round(float(dmr_obj.score_value + (dmr_obj.expert_adjustment or 0.0)), 2)
        if dmr_obj
        else None
    )
    net_val = (
        round(float(net_obj.score_value + (net_obj.expert_adjustment or 0.0)), 2)
        if net_obj
        else None
    )

    # Derive net_risk if inherent + DMR exist using ACAPS formula from RiskScoringEngine
    if net_val is None and inherent_val is not None and dmr_val is not None:
        dmr_eff = max(0.0, min(100.0, dmr_val)) / 100.0
        net_val = round(max(0.0, min(100.0, inherent_val * (1.0 - dmr_eff * 0.7))), 2)
    elif net_val is None and inherent_val is not None:
        net_val = inherent_val
    elif net_val is None and dmr_val is not None:
        net_val = round(max(0.0, min(100.0, 100.0 - dmr_val)), 2)

    # Fallback indicator-derived estimate if no RiskScore rows exist yet
    if inherent_val is None:
        est = 25.0
        if entity.pep_exposure:
            est += 20.0
        est += min(25.0, float(entity.high_risk_countries_exposure or 0.0) * 0.5)
        est += min(15.0, float(entity.foreign_clients_ratio or 0.0) * 0.25)
        est += min(15.0, float(entity.suspicious_transactions_reported or 0) * 3.0)
        inherent_val = round(min(100.0, est), 2)

    if dmr_val is None:
        rating_dmr = {"a": 85.0, "b": 70.0, "c": 50.0, "d": 30.0}
        dmr_val = rating_dmr.get((entity.compliance_rating or "").strip().lower(), 60.0)

    if net_val is None:
        dmr_eff = max(0.0, min(100.0, dmr_val)) / 100.0
        net_val = round(max(0.0, min(100.0, inherent_val * (1.0 - dmr_eff * 0.7))), 2)

    if net_obj and net_obj.risk_level:
        risk_level = net_obj.risk_level.value
    else:
        risk_level = _score_to_risk_level(net_val)

    # Merge domain scores (prefer net_risk -> dmr -> inherent)
    domain_scores: Dict[str, float] = {}
    for obj in (inherent_obj, dmr_obj, net_obj):
        if obj and isinstance(obj.domain_scores, dict):
            for k, v in obj.domain_scores.items():
                if isinstance(v, (int, float)):
                    domain_scores[str(k)] = round(float(v), 2)

    anchor = net_obj or inherent_obj or dmr_obj
    inherent_band = _score_to_risk_level(inherent_val)
    dmr_band = _dmr_to_risk_band(dmr_val)

    return {
        "has_scores": has_scores,
        "inherent_risk": inherent_val,
        "risk_management_device": dmr_val,
        "dmr_score": dmr_val,
        "net_risk": net_val,
        "risk_level": risk_level,
        "inherent_band": inherent_band,
        "dmr_band": dmr_band,
        "matrix_cell": f"{inherent_band}-{dmr_band}",
        "domain_scores": domain_scores,
        "scoring_period": anchor.scoring_period if anchor else None,
        "scoring_date": anchor.scoring_date.isoformat() if anchor and anchor.scoring_date else None,
    }


def _query_filtered_entities(
    db: Session,
    category: Optional[str] = None,
    city: Optional[str] = None,
    status: Optional[str] = None,
    compliance_rating: Optional[str] = None,
) -> List[SupervisedEntity]:
    query = db.query(SupervisedEntity).options(
        selectinload(SupervisedEntity.risk_scores),
        selectinload(SupervisedEntity.directors),
        selectinload(SupervisedEntity.lbc_contacts),
    )

    entities = query.all()
    filtered: List[SupervisedEntity] = []
    city_norm = _norm(city)
    cat_norm = (category or "").strip().lower()
    status_norm = (status or "").strip().lower()
    rating_norm = (compliance_rating or "").strip().lower()

    for e in entities:
        e_cat = e.category.value.lower() if e.category else ""
        e_status = e.status.value.lower() if e.status else ""
        e_city = _norm(e.city)
        e_rating = (e.compliance_rating or "").strip().lower()

        if cat_norm and e_cat != cat_norm:
            continue
        if status_norm and e_status != status_norm:
            continue
        if rating_norm and e_rating != rating_norm:
            continue
        if city_norm:
            resolved_city = _norm(_resolve_city_geo(e.city)["name"])
            if city_norm not in e_city and city_norm != resolved_city:
                continue
        filtered.append(e)

    return filtered


def _map_open_alerts_to_supervised_entities(
    db: Session,
    entities: List[SupervisedEntity],
) -> Tuple[Dict[int, List[Alert]], List[Alert]]:
    """
    Associate open alerts to SupervisedEntity IDs via:
    - sanctions_data.supervised_entity_id
    - MonitoredEntity.tags ('supervised_entity_id:<id>')
    - normalized name or registration_number match (entity or its directors)
    Returns (entity_id -> [Alert], all_open_alerts).
    """
    try:
        open_alerts = (
            db.query(Alert)
            .options(joinedload(Alert.monitored_entity))
            .filter(Alert.status.in_(list(OPEN_ALERT_STATUSES)))
            .all()
        )
    except Exception as exc:
        logger.warning("Could not query open alerts for cartography overlay: %s", exc)
        db.rollback()
        open_alerts = []

    name_to_entity_ids: Dict[str, Set[int]] = defaultdict(set)
    reg_to_entity_id: Dict[str, int] = {}
    director_name_to_entity_ids: Dict[str, Set[int]] = defaultdict(set)

    for e in entities:
        if e.denomination:
            name_to_entity_ids[_norm(e.denomination)].add(e.id)
        if e.commercial_name:
            name_to_entity_ids[_norm(e.commercial_name)].add(e.id)
        if e.registration_number:
            reg_to_entity_id[_norm(e.registration_number)] = e.id
        for d in e.directors or []:
            if d.full_name:
                director_name_to_entity_ids[_norm(d.full_name)].add(e.id)

    entity_alerts: Dict[int, List[Alert]] = defaultdict(list)

    for alert in open_alerts:
        matched_ids: Set[int] = set()
        extra = alert.sanctions_data if isinstance(alert.sanctions_data, dict) else {}

        se_id = extra.get("supervised_entity_id")
        if isinstance(se_id, int):
            matched_ids.add(se_id)

        me = alert.monitored_entity
        if me is not None:
            if isinstance(me.tags, list):
                for tag in me.tags:
                    if isinstance(tag, str) and tag.startswith("supervised_entity_id:"):
                        try:
                            matched_ids.add(int(tag.split(":", 1)[1]))
                        except ValueError:
                            pass
            if me.registration_number and _norm(me.registration_number) in reg_to_entity_id:
                matched_ids.add(reg_to_entity_id[_norm(me.registration_number)])
            me_name = _norm(me.name)
            if me_name in name_to_entity_ids:
                matched_ids.update(name_to_entity_ids[me_name])
            if me_name in director_name_to_entity_ids:
                matched_ids.update(director_name_to_entity_ids[me_name])

        alert_name = _norm(alert.matched_entity_name)
        if alert_name in name_to_entity_ids:
            matched_ids.update(name_to_entity_ids[alert_name])
        if alert_name in director_name_to_entity_ids:
            matched_ids.update(director_name_to_entity_ids[alert_name])

        for eid in matched_ids:
            entity_alerts[eid].append(alert)

    return entity_alerts, open_alerts


# ---------------------------------------------------------------------------
# 1. Risk Matrix Endpoint
# ---------------------------------------------------------------------------

@router.get("/risk-matrix")
def get_risk_matrix(
    category: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    compliance_rating: Optional[str] = Query(None),
    scoring_period: Optional[str] = Query(None),
    risk_level: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """
    Aggregate SupervisedEntity records with their latest RiskScore (inherent, DMR, net_risk)
    and return per-entity coordinates, 4x4 matrix breakdown, and portfolio KPIs.
    """
    all_entities = (
        db.query(SupervisedEntity)
        .options(selectinload(SupervisedEntity.risk_scores))
        .all()
    )

    available_categories = sorted({e.category.value for e in all_entities if e.category})
    available_cities = sorted({_resolve_city_geo(e.city)["name"] for e in all_entities if e.city})
    available_statuses = sorted({e.status.value for e in all_entities if e.status})
    available_ratings = sorted({e.compliance_rating for e in all_entities if e.compliance_rating})
    available_periods = sorted(
        {
            s.scoring_period
            for e in all_entities
            for s in (e.risk_scores or [])
            if s.scoring_period
        },
        reverse=True,
    )

    entities = _query_filtered_entities(
        db=db,
        category=category,
        city=city,
        status=status,
        compliance_rating=compliance_rating,
    )

    risk_level_filter = (risk_level or "").strip().lower()
    now = datetime.utcnow()

    entity_points: List[Dict[str, Any]] = []
    risk_level_breakdown = {lvl: 0 for lvl in RISK_LEVELS}

    # Initialize 4x4 matrix (inherent_band x dmr_band)
    matrix_bucket: Dict[Tuple[str, str], List[Dict[str, Any]]] = {
        (inh, dmr): [] for inh in RISK_LEVELS for dmr in RISK_LEVELS
    }

    overdue_inspections_count = 0
    pep_exposed_count = 0
    scored_entities = 0

    for entity in entities:
        score_info = _extract_entity_scores(entity, scoring_period=scoring_period)
        if score_info is None:
            continue

        if risk_level_filter and score_info["risk_level"] != risk_level_filter:
            continue

        if score_info["has_scores"]:
            scored_entities += 1
        if entity.pep_exposure:
            pep_exposed_count += 1
        if entity.next_inspection_due and entity.next_inspection_due < now:
            overdue_inspections_count += 1

        geo = _resolve_city_geo(entity.city)
        point = {
            "id": entity.id,
            "denomination": entity.denomination,
            "commercial_name": entity.commercial_name,
            "category": entity.category.value if entity.category else None,
            "city": geo["name"] if entity.city else None,
            "region": geo["region"] if entity.city else None,
            "status": entity.status.value if entity.status else None,
            "compliance_rating": entity.compliance_rating,
            "inherent_risk": score_info["inherent_risk"],
            "risk_management_device": score_info["risk_management_device"],
            "dmr_score": score_info["dmr_score"],
            "net_risk": score_info["net_risk"],
            "risk_level": score_info["risk_level"],
            "inherent_band": score_info["inherent_band"],
            "dmr_band": score_info["dmr_band"],
            "matrix_cell": score_info["matrix_cell"],
            "domain_scores": score_info["domain_scores"],
            "scoring_period": score_info["scoring_period"],
            "scoring_date": score_info["scoring_date"],
            "has_scores": score_info["has_scores"],
            "pep_exposure": bool(entity.pep_exposure),
            "high_risk_countries_exposure": float(entity.high_risk_countries_exposure or 0.0),
            "suspicious_transactions_reported": int(entity.suspicious_transactions_reported or 0),
            "directors_count": len(entity.directors or []),
            "lbc_contacts_count": len(entity.lbc_contacts or []),
        }
        entity_points.append(point)
        risk_level_breakdown[score_info["risk_level"]] = (
            risk_level_breakdown.get(score_info["risk_level"], 0) + 1
        )
        matrix_bucket[(score_info["inherent_band"], score_info["dmr_band"])].append(point)

    # Build 4x4 matrix response
    # Resulting severity per cell: combination of inherent risk band & DMR control weakness band
    severity_rank = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    cells: List[Dict[str, Any]] = []
    for inh in RISK_LEVELS:
        for dmr in RISK_LEVELS:
            items = matrix_bucket[(inh, dmr)]
            avg_net = (
                round(sum(i["net_risk"] for i in items) / len(items), 1)
                if items
                else 0.0
            )
            combined = severity_rank[inh] + severity_rank[dmr]
            if combined >= 5 or (inh == "critical" and dmr in ("high", "critical")):
                cell_severity = "critical"
            elif combined >= 3:
                cell_severity = "high"
            elif combined >= 2:
                cell_severity = "medium"
            else:
                cell_severity = "low"

            cells.append(
                {
                    "inherent_level": inh,
                    "dmr_level": dmr,
                    "cell_key": f"{inh}-{dmr}",
                    "severity": cell_severity,
                    "count": len(items),
                    "avg_net_risk": avg_net,
                    "entity_ids": [i["id"] for i in items],
                    "entities": [
                        {
                            "id": i["id"],
                            "denomination": i["denomination"],
                            "net_risk": i["net_risk"],
                            "risk_level": i["risk_level"],
                        }
                        for i in items
                    ],
                }
            )

    total = len(entity_points)
    avg_inherent = round(sum(p["inherent_risk"] for p in entity_points) / total, 1) if total else 0.0
    avg_dmr = round(sum(p["dmr_score"] for p in entity_points) / total, 1) if total else 0.0
    avg_net = round(sum(p["net_risk"] for p in entity_points) / total, 1) if total else 0.0
    high_crit_count = risk_level_breakdown["high"] + risk_level_breakdown["critical"]

    return {
        "entities": entity_points,
        "matrix_4x4": {
            "inherent_levels": RISK_LEVELS,
            "dmr_levels": RISK_LEVELS,
            "dmr_band_labels": {
                "low": "Strong (80–100)",
                "medium": "Adequate (60–79)",
                "high": "Weak (40–59)",
                "critical": "Deficient (0–39)",
            },
            "cells": cells,
        },
        "risk_level_breakdown": risk_level_breakdown,
        "kpis": {
            "total_entities": total,
            "scored_entities": scored_entities,
            "avg_inherent_risk": avg_inherent,
            "avg_dmr_score": avg_dmr,
            "avg_net_risk": avg_net,
            "low_count": risk_level_breakdown["low"],
            "medium_count": risk_level_breakdown["medium"],
            "high_count": risk_level_breakdown["high"],
            "critical_count": risk_level_breakdown["critical"],
            "high_or_critical_pct": round((high_crit_count / total) * 100, 1) if total else 0.0,
            "pep_exposed_count": pep_exposed_count,
            "overdue_inspections_count": overdue_inspections_count,
        },
        "available_filters": {
            "categories": available_categories,
            "cities": available_cities,
            "statuses": available_statuses,
            "compliance_ratings": available_ratings,
            "scoring_periods": available_periods,
            "risk_levels": RISK_LEVELS,
        },
    }


# ---------------------------------------------------------------------------
# 2. Geographic Cartography Endpoint
# ---------------------------------------------------------------------------

@router.get("/geographic")
def get_geographic_cartography(
    category: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    risk_level: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """
    Group supervised entities by Moroccan city & region with built-in coordinates,
    risk KPIs, PEP counts, open alerts, and cross-border exposure aggregations.
    """
    entities = _query_filtered_entities(
        db=db,
        category=category,
        city=city,
        status=status,
    )

    entity_alerts_map, all_open_alerts = _map_open_alerts_to_supervised_entities(db, entities)
    risk_level_filter = (risk_level or "").strip().lower()

    city_groups: Dict[str, Dict[str, Any]] = {}
    region_groups: Dict[str, Dict[str, Any]] = {}
    high_risk_exposed_entities: List[Dict[str, Any]] = []

    total_mapped = 0
    total_pep_exposed = 0
    total_open_alerts_mapped = 0

    for entity in entities:
        score_info = _extract_entity_scores(entity)
        if not score_info:
            continue
        if risk_level_filter and score_info["risk_level"] != risk_level_filter:
            continue

        geo = _resolve_city_geo(entity.city)
        city_name = geo["name"]
        region_name = geo["region"]
        ent_alerts = entity_alerts_map.get(entity.id, [])
        is_high = score_info["risk_level"] in ("high", "critical")
        hr_exposure = float(entity.high_risk_countries_exposure or 0.0)

        total_mapped += 1
        if entity.pep_exposure:
            total_pep_exposed += 1
        total_open_alerts_mapped += len(ent_alerts)

        if hr_exposure > 0:
            high_risk_exposed_entities.append(
                {
                    "entity_id": entity.id,
                    "denomination": entity.denomination,
                    "city": city_name,
                    "category": entity.category.value if entity.category else None,
                    "high_risk_countries_exposure": round(hr_exposure, 2),
                    "foreign_clients_ratio": round(float(entity.foreign_clients_ratio or 0.0), 2),
                    "net_risk": score_info["net_risk"],
                    "risk_level": score_info["risk_level"],
                }
            )

        if city_name not in city_groups:
            city_groups[city_name] = {
                "city": city_name,
                "region": region_name,
                "lat": geo["lat"],
                "lng": geo["lng"],
                "entity_count": 0,
                "net_risk_sum": 0.0,
                "max_net_risk": 0.0,
                "pep_exposed_count": 0,
                "high_risk_count": 0,
                "critical_count": 0,
                "open_alerts_count": 0,
                "high_risk_countries_exposure_sum": 0.0,
                "entities": [],
            }

        cg = city_groups[city_name]
        cg["entity_count"] += 1
        cg["net_risk_sum"] += score_info["net_risk"]
        cg["max_net_risk"] = max(cg["max_net_risk"], score_info["net_risk"])
        if entity.pep_exposure:
            cg["pep_exposed_count"] += 1
        if is_high:
            cg["high_risk_count"] += 1
        if score_info["risk_level"] == "critical":
            cg["critical_count"] += 1
        cg["open_alerts_count"] += len(ent_alerts)
        cg["high_risk_countries_exposure_sum"] += hr_exposure
        cg["entities"].append(
            {
                "id": entity.id,
                "denomination": entity.denomination,
                "category": entity.category.value if entity.category else None,
                "net_risk": score_info["net_risk"],
                "risk_level": score_info["risk_level"],
                "pep_exposure": bool(entity.pep_exposure),
                "open_alerts_count": len(ent_alerts),
            }
        )

        if region_name not in region_groups:
            region_groups[region_name] = {
                "region": region_name,
                "entity_count": 0,
                "net_risk_sum": 0.0,
                "pep_exposed_count": 0,
                "high_risk_count": 0,
                "open_alerts_count": 0,
                "cities": set(),
            }
        rg = region_groups[region_name]
        rg["entity_count"] += 1
        rg["net_risk_sum"] += score_info["net_risk"]
        if entity.pep_exposure:
            rg["pep_exposed_count"] += 1
        if is_high:
            rg["high_risk_count"] += 1
        rg["open_alerts_count"] += len(ent_alerts)
        rg["cities"].add(city_name)

    cities_output: List[Dict[str, Any]] = []
    for cg in city_groups.values():
        avg_net = round(cg["net_risk_sum"] / cg["entity_count"], 1) if cg["entity_count"] else 0.0
        avg_hr_exp = (
            round(cg["high_risk_countries_exposure_sum"] / cg["entity_count"], 1)
            if cg["entity_count"]
            else 0.0
        )
        cities_output.append(
            {
                "city": cg["city"],
                "region": cg["region"],
                "lat": cg["lat"],
                "lng": cg["lng"],
                "entity_count": cg["entity_count"],
                "avg_net_risk": avg_net,
                "max_net_risk": round(cg["max_net_risk"], 1),
                "risk_level": _score_to_risk_level(avg_net),
                "pep_exposed_count": cg["pep_exposed_count"],
                "high_risk_count": cg["high_risk_count"],
                "critical_count": cg["critical_count"],
                "open_alerts_count": cg["open_alerts_count"],
                "avg_high_risk_countries_exposure": avg_hr_exp,
                "entities": sorted(cg["entities"], key=lambda x: x["net_risk"], reverse=True),
            }
        )
    cities_output.sort(key=lambda x: (x["avg_net_risk"], x["entity_count"]), reverse=True)

    regions_output: List[Dict[str, Any]] = []
    for rg in region_groups.values():
        avg_net = round(rg["net_risk_sum"] / rg["entity_count"], 1) if rg["entity_count"] else 0.0
        regions_output.append(
            {
                "region": rg["region"],
                "entity_count": rg["entity_count"],
                "avg_net_risk": avg_net,
                "risk_level": _score_to_risk_level(avg_net),
                "pep_exposed_count": rg["pep_exposed_count"],
                "high_risk_count": rg["high_risk_count"],
                "open_alerts_count": rg["open_alerts_count"],
                "cities": sorted(rg["cities"]),
            }
        )
    regions_output.sort(key=lambda x: (x["avg_net_risk"], x["entity_count"]), reverse=True)

    # Cross-border exposure from MonitoredEntity & Alert nationalities/countries
    country_stats: Dict[str, Dict[str, Any]] = {}

    def _bump_country(raw_val: Any, source: str) -> None:
        if not raw_val:
            return
        vals = raw_val if isinstance(raw_val, list) else [raw_val]
        for item in vals:
            code = str(item).strip()
            if not code:
                continue
            key = code.upper() if len(code) <= 3 else code.title()
            if key not in country_stats:
                country_stats[key] = {
                    "country": key,
                    "monitored_entities_count": 0,
                    "alerts_count": 0,
                    "total_hits": 0,
                }
            if source == "monitored":
                country_stats[key]["monitored_entities_count"] += 1
            elif source == "alert":
                country_stats[key]["alerts_count"] += 1
            country_stats[key]["total_hits"] += 1

    try:
        monitored_rows = db.query(MonitoredEntity).all()
    except Exception as exc:
        logger.warning("Could not query monitored entities for geographic exposure: %s", exc)
        db.rollback()
        monitored_rows = []
    for me in monitored_rows:
        if me.nationality:
            _bump_country(me.nationality, "monitored")
        elif me.country:
            _bump_country(me.country, "monitored")

    for alert in all_open_alerts:
        extra = alert.sanctions_data if isinstance(alert.sanctions_data, dict) else {}
        if extra.get("nationality"):
            _bump_country(extra["nationality"], "alert")
        elif extra.get("country"):
            _bump_country(extra["country"], "alert")
        elif extra.get("countries"):
            _bump_country(extra["countries"], "alert")

    cross_border_countries = sorted(
        country_stats.values(),
        key=lambda x: (x["alerts_count"], x["total_hits"]),
        reverse=True,
    )[:20]

    high_risk_exposed_entities.sort(
        key=lambda x: x["high_risk_countries_exposure"], reverse=True
    )

    avg_portfolio_hr_exposure = (
        round(
            sum(e["high_risk_countries_exposure"] for e in high_risk_exposed_entities)
            / len(high_risk_exposed_entities),
            1,
        )
        if high_risk_exposed_entities
        else 0.0
    )

    return {
        "cities": cities_output,
        "regions": regions_output,
        "cross_border_exposure": {
            "entities_exposed_count": len(high_risk_exposed_entities),
            "avg_exposure_pct": avg_portfolio_hr_exposure,
            "max_exposure_pct": high_risk_exposed_entities[0]["high_risk_countries_exposure"]
            if high_risk_exposed_entities
            else 0.0,
            "top_exposed_entities": high_risk_exposed_entities[:10],
            "nationalities": cross_border_countries,
        },
        "summary": {
            "total_cities": len(cities_output),
            "total_regions": len(regions_output),
            "total_entities_mapped": total_mapped,
            "total_pep_exposed": total_pep_exposed,
            "total_open_alerts": total_open_alerts_mapped,
            "highest_risk_city": cities_output[0]["city"] if cities_output else None,
            "highest_risk_city_score": cities_output[0]["avg_net_risk"] if cities_output else 0.0,
        },
    }


# ---------------------------------------------------------------------------
# 3. Entity Relationship Network Endpoint
# ---------------------------------------------------------------------------

@router.get("/network")
def get_entity_network(
    entity_id: Optional[int] = Query(None, description="Optional SupervisedEntity ID for ego-graph view"),
    category: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    risk_level: Optional[str] = Query(None),
    include_standalone_alerts: bool = Query(True),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """
    Build a node-link graph connecting SupervisedEntity <-> EntityDirector <-> EntityLBCContact
    and matching MonitoredEntity / Alert hits. Flags shared directors, PEP links, and active alerts.
    """
    all_entities = (
        db.query(SupervisedEntity)
        .options(
            selectinload(SupervisedEntity.risk_scores),
            selectinload(SupervisedEntity.directors),
            selectinload(SupervisedEntity.lbc_contacts),
        )
        .all()
    )

    if entity_id is not None:
        target = next((e for e in all_entities if e.id == entity_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="Supervised entity not found")

        # Include target entity plus 1-hop entities sharing a director or LBC contact
        target_dir_keys = {
            _norm(d.national_id) or _norm(d.full_name)
            for d in (target.directors or [])
            if (d.national_id or d.full_name)
        }
        target_contact_keys = {
            _norm(c.email) or _norm(c.full_name)
            for c in (target.lbc_contacts or [])
            if (c.email or c.full_name)
        }

        selected_entities: List[SupervisedEntity] = [target]
        for other in all_entities:
            if other.id == target.id:
                continue
            other_dir_keys = {
                _norm(d.national_id) or _norm(d.full_name)
                for d in (other.directors or [])
                if (d.national_id or d.full_name)
            }
            other_contact_keys = {
                _norm(c.email) or _norm(c.full_name)
                for c in (other.lbc_contacts or [])
                if (c.email or c.full_name)
            }
            if (target_dir_keys & other_dir_keys) or (target_contact_keys & other_contact_keys):
                selected_entities.append(other)
    else:
        filtered = _query_filtered_entities(db=db, category=category, city=city)
        rl_filter = (risk_level or "").strip().lower()
        if rl_filter:
            selected_entities = [
                e
                for e in filtered
                if (_extract_entity_scores(e) or {}).get("risk_level") == rl_filter
            ]
        else:
            selected_entities = filtered

    # Map open alerts to selected entities
    entity_alerts_map, all_open_alerts = _map_open_alerts_to_supervised_entities(
        db, selected_entities
    )

    nodes_by_id: Dict[str, Dict[str, Any]] = {}
    edges: List[Dict[str, Any]] = []
    edge_keys: Set[Tuple[str, str, str]] = set()

    def _add_edge(source: str, target_id: str, edge_type: str, label: str, extra: Optional[Dict[str, Any]] = None) -> None:
        key = (source, target_id, edge_type)
        if key in edge_keys:
            return
        edge_keys.add(key)
        edge: Dict[str, Any] = {
            "id": f"edge-{len(edges) + 1}",
            "source": source,
            "target": target_id,
            "type": edge_type,
            "label": label,
        }
        if extra:
            edge.update(extra)
        edges.append(edge)

    # First pass: collect directors & LBC contacts across selected entities to detect shared links
    director_entities: Dict[str, Set[int]] = defaultdict(set)
    director_records: Dict[str, List[Tuple[SupervisedEntity, EntityDirector]]] = defaultdict(list)

    contact_entities: Dict[str, Set[int]] = defaultdict(set)
    contact_records: Dict[str, List[Tuple[SupervisedEntity, EntityLBCContact]]] = defaultdict(list)

    director_name_to_node_id: Dict[str, str] = {}

    for e in selected_entities:
        score_info = _extract_entity_scores(e) or {}
        geo = _resolve_city_geo(e.city)
        e_node_id = f"entity-{e.id}"
        e_alerts = entity_alerts_map.get(e.id, [])

        nodes_by_id[e_node_id] = {
            "id": e_node_id,
            "type": "entity",
            "entity_id": e.id,
            "label": e.denomination,
            "subtitle": e.category.value.replace("_", " ").title() if e.category else "Entity",
            "category": e.category.value if e.category else None,
            "city": geo["name"] if e.city else None,
            "status": e.status.value if e.status else None,
            "compliance_rating": e.compliance_rating,
            "net_risk": score_info.get("net_risk", 0.0),
            "inherent_risk": score_info.get("inherent_risk", 0.0),
            "dmr_score": score_info.get("dmr_score", 0.0),
            "risk_level": score_info.get("risk_level", "low"),
            "pep_exposure": bool(e.pep_exposure),
            "open_alerts_count": len(e_alerts),
            "is_focus": entity_id == e.id,
        }

        for d in e.directors or []:
            d_key = _norm(d.national_id) or _norm(d.full_name)
            if not d_key:
                continue
            director_entities[d_key].add(e.id)
            director_records[d_key].append((e, d))

        for c in e.lbc_contacts or []:
            c_key = _norm(c.email) or _norm(c.full_name)
            if not c_key:
                continue
            contact_entities[c_key].add(e.id)
            contact_records[c_key].append((e, c))

    shared_directors_list: List[Dict[str, Any]] = []
    pep_links_count = 0

    # Create Director nodes & edges
    for idx, (d_key, records) in enumerate(director_records.items(), start=1):
        first_entity, d = records[0]
        e_ids = sorted(director_entities[d_key])
        is_shared = len(e_ids) > 1
        is_pep = any(rec_d.is_pep for _, rec_d in records)
        has_criminal = any(rec_d.has_criminal_record for _, rec_d in records)
        sanctions_flagged = any(
            (rec_d.sanctions_screening_status or "").lower() == "flagged" for _, rec_d in records
        )

        d_node_id = f"director-{idx}"
        director_name_to_node_id[_norm(d.full_name)] = d_node_id

        positions = [
            {
                "entity_id": rec_e.id,
                "entity_name": rec_e.denomination,
                "position_title": rec_d.position_title,
                "is_effective_director": bool(rec_d.is_effective_director),
            }
            for rec_e, rec_d in records
        ]

        nodes_by_id[d_node_id] = {
            "id": d_node_id,
            "type": "director",
            "label": d.full_name,
            "subtitle": d.position_title,
            "national_id": d.national_id,
            "nationality": d.nationality,
            "is_pep": is_pep,
            "has_criminal_record": has_criminal,
            "sanctions_screening_status": "flagged" if sanctions_flagged else (d.sanctions_screening_status or "pending"),
            "is_shared": is_shared,
            "shared_entity_count": len(e_ids),
            "entity_ids": e_ids,
            "positions": positions,
            "risk_flags": list(
                {
                    *(["shared_director"] if is_shared else []),
                    *(["politically_exposed"] if is_pep else []),
                    *(["sanctions_flagged"] if sanctions_flagged else []),
                    *(["criminal_record"] if has_criminal else []),
                }
            ),
        }

        if is_shared:
            shared_directors_list.append(
                {
                    "node_id": d_node_id,
                    "full_name": d.full_name,
                    "is_pep": is_pep,
                    "entity_count": len(e_ids),
                    "entities": [
                        {"entity_id": rec_e.id, "denomination": rec_e.denomination, "position": rec_d.position_title}
                        for rec_e, rec_d in records
                    ],
                }
            )

        for rec_e, rec_d in records:
            if is_pep:
                pep_links_count += 1
            _add_edge(
                d_node_id,
                f"entity-{rec_e.id}",
                "directs",
                rec_d.position_title or "Director",
                {
                    "is_shared_link": is_shared,
                    "is_pep_link": is_pep,
                    "is_effective_director": bool(rec_d.is_effective_director),
                },
            )

    # Create LBC Contact nodes & edges
    for idx, (c_key, records) in enumerate(contact_records.items(), start=1):
        _, c = records[0]
        e_ids = sorted(contact_entities[c_key])
        is_shared = len(e_ids) > 1
        c_node_id = f"lbc-{idx}"

        nodes_by_id[c_node_id] = {
            "id": c_node_id,
            "type": "lbc_contact",
            "label": c.full_name,
            "subtitle": c.position_title,
            "email": c.email,
            "phone": c.phone,
            "is_primary_contact": any(rec_c.is_primary_contact for _, rec_c in records),
            "is_compliance_officer": any(rec_c.is_compliance_officer for _, rec_c in records),
            "certification_status": c.certification_status,
            "training_status": c.training_status,
            "is_shared": is_shared,
            "entity_ids": e_ids,
        }

        for rec_e, rec_c in records:
            _add_edge(
                c_node_id,
                f"entity-{rec_e.id}",
                "lbc_contact",
                "Primary LBC Contact" if rec_c.is_primary_contact else (rec_c.position_title or "LBC Contact"),
                {"is_primary": bool(rec_c.is_primary_contact)},
            )

    # Attach Alerts to matching entities / directors
    attached_alert_ids: Set[int] = set()
    active_alerts_count = 0

    for e in selected_entities:
        e_node_id = f"entity-{e.id}"
        for alert in entity_alerts_map.get(e.id, []):
            a_node_id = f"alert-{alert.id}"
            extra = alert.sanctions_data if isinstance(alert.sanctions_data, dict) else {}
            is_compliance = (
                alert.data_source == COMPLIANCE_DATA_SOURCE
                or extra.get("category") == "compliance_drift"
            )
            if a_node_id not in nodes_by_id:
                nodes_by_id[a_node_id] = {
                    "id": a_node_id,
                    "type": "alert",
                    "alert_id": alert.id,
                    "label": alert.title,
                    "subtitle": alert.list_type or alert.data_source or "Alert",
                    "alert_category": "compliance_drift" if is_compliance else "sanctions",
                    "severity": alert.severity.value if alert.severity else "medium",
                    "status": alert.status.value if alert.status else "new",
                    "match_score": alert.match_score,
                    "matched_entity_name": alert.matched_entity_name,
                    "data_source": alert.data_source,
                    "triggered_at": alert.triggered_at.isoformat() if alert.triggered_at else None,
                }
                active_alerts_count += 1
            attached_alert_ids.add(alert.id)

            # Link to director if alert name matches a director; otherwise to supervised entity
            dir_match = director_name_to_node_id.get(_norm(alert.matched_entity_name))
            target_source = dir_match or e_node_id
            _add_edge(
                target_source,
                a_node_id,
                "compliance_alert" if is_compliance else "sanctions_alert",
                f"{(alert.severity.value if alert.severity else 'medium').upper()} ({alert.match_score:.0f}%)",
                {"severity": alert.severity.value if alert.severity else "medium"},
            )

    # Also include active standalone sanctions alerts (portfolio mode only) so sanctions hits are visible
    if entity_id is None and include_standalone_alerts:
        standalone_sanctions = [
            a
            for a in all_open_alerts
            if a.id not in attached_alert_ids and a.data_source != COMPLIANCE_DATA_SOURCE
        ][:25]

        for alert in standalone_sanctions:
            me = alert.monitored_entity
            a_node_id = f"alert-{alert.id}"
            nodes_by_id[a_node_id] = {
                "id": a_node_id,
                "type": "alert",
                "alert_id": alert.id,
                "label": alert.title,
                "subtitle": alert.list_type or alert.data_source or "Sanctions Hit",
                "alert_category": "sanctions",
                "severity": alert.severity.value if alert.severity else "medium",
                "status": alert.status.value if alert.status else "new",
                "match_score": alert.match_score,
                "matched_entity_name": alert.matched_entity_name,
                "data_source": alert.data_source,
                "triggered_at": alert.triggered_at.isoformat() if alert.triggered_at else None,
            }
            active_alerts_count += 1

            if me is not None:
                me_node_id = f"monitored-{me.id}"
                if me_node_id not in nodes_by_id:
                    nodes_by_id[me_node_id] = {
                        "id": me_node_id,
                        "type": "monitored_entity",
                        "monitored_entity_id": me.id,
                        "label": me.name,
                        "subtitle": f"Monitored ({me.entity_type.value if me.entity_type else 'entity'})",
                        "country": me.country or me.nationality,
                        "last_match_score": me.last_match_score,
                    }
                _add_edge(
                    me_node_id,
                    a_node_id,
                    "sanctions_alert",
                    f"{(alert.severity.value if alert.severity else 'medium').upper()} ({alert.match_score:.0f}%)",
                    {"severity": alert.severity.value if alert.severity else "medium"},
                )

    nodes_list = list(nodes_by_id.values())

    return {
        "nodes": nodes_list,
        "edges": edges,
        "shared_directors": shared_directors_list,
        "focus_entity_id": entity_id,
        "stats": {
            "total_nodes": len(nodes_list),
            "total_edges": len(edges),
            "entity_count": sum(1 for n in nodes_list if n["type"] == "entity"),
            "director_count": sum(1 for n in nodes_list if n["type"] == "director"),
            "lbc_contact_count": sum(1 for n in nodes_list if n["type"] == "lbc_contact"),
            "alert_count": sum(1 for n in nodes_list if n["type"] == "alert"),
            "monitored_entity_count": sum(1 for n in nodes_list if n["type"] == "monitored_entity"),
            "shared_directors_count": len(shared_directors_list),
            "pep_links_count": pep_links_count,
            "active_alerts_count": active_alerts_count,
        },
    }
