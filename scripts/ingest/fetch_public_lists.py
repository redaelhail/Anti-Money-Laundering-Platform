#!/usr/bin/env python3
"""
Reusable Public-Domain Sanctions & PEP Ingestion Script for SanctionsGuard Pro.

Sources (100% public domain / CC0 — safe for commercial use):
  1. UN Security Council Consolidated Sanctions List (official XML, backs CNASNU)
     https://scsanctions.un.org/resources/xml/en/consolidated.xml
  2. Wikidata SPARQL Living PEPs by country (CC0, multi-language: EN / FR / AR)
     https://query.wikidata.org/sparql

Usage examples:
  python3 scripts/ingest/fetch_public_lists.py --un --country MA
  python3 scripts/ingest/fetch_public_lists.py --country FR --limit 500
  python3 scripts/ingest/fetch_public_lists.py --un
"""

import argparse
import csv
import io
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

USER_AGENT = "SanctionsGuardPro/1.0 (https://sanctionsguard.pro; compliance@sanctionsguard.pro)"
UN_CONSOLIDATED_URL = "https://scsanctions.un.org/resources/xml/en/consolidated.xml"
OFAC_SDN_CSV_URL = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.CSV"
FR_DG_TRESOR_URL = "https://gels-avoirs.dgtresor.gouv.fr/ApiPublic/api/v1/publication/derniere-publication-fichier-json"
WIKIDATA_SPARQL_URL = "https://query.wikidata.org/sparql"

# Common ISO-2 -> Wikidata Country QID mapping (extend freely or pass --qid)
COUNTRY_QIDS: Dict[str, str] = {
    "MA": "Q1028",   # Morocco
    "FR": "Q142",    # France
    "TN": "Q948",    # Tunisia
    "DZ": "Q262",    # Algeria
    "EG": "Q79",     # Egypt
    "AE": "Q878",    # United Arab Emirates
    "SA": "Q851",    # Saudi Arabia
    "ES": "Q29",     # Spain
    "BE": "Q31",     # Belgium
    "CH": "Q39",     # Switzerland
    "GB": "Q145",    # United Kingdom
    "US": "Q30",     # United States
    "SN": "Q1041",   # Senegal
    "CI": "Q1008",   # Ivory Coast
}


def http_get(url: str, accept: str = "*/*", timeout: int = 60, retries: int = 2) -> bytes:
    context = None
    try:
        import certifi
        import ssl
        context = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        pass

    for attempt in range(retries + 1):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": accept,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=context) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < retries:
                retry_after = e.headers.get("Retry-After")
                wait_s = int(retry_after) if (retry_after and retry_after.isdigit()) else 65
                print(f"[HTTP 429] Rate limited on {url[:60]}... waiting {wait_s}s before retry ({attempt + 1}/{retries})")
                time.sleep(wait_s)
                continue
            raise


def _text(elem: Optional[ET.Element], tag: str) -> str:
    if elem is None:
        return ""
    child = elem.find(tag)
    if child is not None and child.text:
        return child.text.strip()
    return ""


def _unique_nonempty(values: List[str]) -> List[str]:
    seen = set()
    out = []
    for v in values:
        v_clean = " ".join(v.split()).strip()
        if v_clean and v_clean.lower() not in seen:
            seen.add(v_clean.lower())
            out.append(v_clean)
    return out


def fetch_un_consolidated(output_path: Path) -> int:
    """Download and normalize the official UN Security Council Consolidated List."""
    print(f"[UN/CNASNU] Downloading {UN_CONSOLIDATED_URL} ...")
    raw_xml = http_get(UN_CONSOLIDATED_URL, accept="application/xml", timeout=90)
    root = ET.fromstring(raw_xml)
    fetched_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    records: List[Dict[str, Any]] = []

    # 1. Individuals
    for ind in root.findall("./INDIVIDUALS/INDIVIDUAL"):
        dataid = _text(ind, "DATAID") or _text(ind, "REFERENCE_NUMBER")
        ref_num = _text(ind, "REFERENCE_NUMBER")
        name_parts = [
            _text(ind, "FIRST_NAME"),
            _text(ind, "SECOND_NAME"),
            _text(ind, "THIRD_NAME"),
            _text(ind, "FOURTH_NAME"),
        ]
        full_name = " ".join(p for p in name_parts if p).strip()
        orig_script = _text(ind, "NAME_ORIGINAL_SCRIPT")
        names = _unique_nonempty([full_name, orig_script])
        if not names:
            continue

        aliases = _unique_nonempty([
            _text(alias, "ALIAS_NAME")
            for alias in ind.findall("INDIVIDUAL_ALIAS")
        ])
        nationalities = _unique_nonempty([
            val.text.strip()
            for nat in ind.findall("NATIONALITY")
            for val in nat.findall("VALUE")
            if val.text
        ])
        birth_dates = _unique_nonempty([
            _text(dob, "DATE") or _text(dob, "YEAR")
            for dob in ind.findall("INDIVIDUAL_DATE_OF_BIRTH")
        ])
        id_numbers = _unique_nonempty([
            _text(doc, "NUMBER")
            for doc in ind.findall("INDIVIDUAL_DOCUMENT")
        ])
        un_list_type = _text(ind, "UN_LIST_TYPE")
        listed_on = _text(ind, "LISTED_ON")
        comments = _text(ind, "COMMENTS1")

        props: Dict[str, Any] = {
            "name": names,
            "topics": ["sanction"],
            "riskLevel": ["HIGH"],
            "classification": [f"UN Security Council Sanctions ({un_list_type})" if un_list_type else "UN Security Council Sanctions"],
            "sourceUrl": [UN_CONSOLIDATED_URL],
            "notes": _unique_nonempty([
                f"UN Ref: {ref_num}" if ref_num else "",
                f"Listed on: {listed_on}" if listed_on else "",
                f"Synced: {fetched_date}",
                comments[:400] if comments else "",
            ]),
        }
        if aliases:
            props["weakAlias"] = aliases
        if nationalities:
            props["nationality"] = nationalities
        if birth_dates:
            props["birthDate"] = birth_dates
        if id_numbers:
            props["idNumber"] = id_numbers

        records.append({
            "id": f"un-sc-ind-{dataid}",
            "schema": "Person",
            "datasets": ["un_sc_sanctions", "cnasnu"],
            "properties": props,
        })

    # 2. Entities / Organizations
    for ent in root.findall("./ENTITIES/ENTITY"):
        dataid = _text(ent, "DATAID") or _text(ent, "REFERENCE_NUMBER")
        ref_num = _text(ent, "REFERENCE_NUMBER")
        full_name = _text(ent, "FIRST_NAME")
        orig_script = _text(ent, "NAME_ORIGINAL_SCRIPT")
        names = _unique_nonempty([full_name, orig_script])
        if not names:
            continue

        aliases = _unique_nonempty([
            _text(alias, "ALIAS_NAME")
            for alias in ent.findall("ENTITY_ALIAS")
        ])
        un_list_type = _text(ent, "UN_LIST_TYPE")
        listed_on = _text(ent, "LISTED_ON")
        comments = _text(ent, "COMMENTS1")

        props = {
            "name": names,
            "topics": ["sanction"],
            "riskLevel": ["HIGH"],
            "classification": [f"UN Security Council Sanctions ({un_list_type})" if un_list_type else "UN Security Council Sanctions"],
            "sourceUrl": [UN_CONSOLIDATED_URL],
            "notes": _unique_nonempty([
                f"UN Ref: {ref_num}" if ref_num else "",
                f"Listed on: {listed_on}" if listed_on else "",
                f"Synced: {fetched_date}",
                comments[:400] if comments else "",
            ]),
        }
        if aliases:
            props["weakAlias"] = aliases

        records.append({
            "id": f"un-sc-ent-{dataid}",
            "schema": "Organization",
            "datasets": ["un_sc_sanctions", "cnasnu"],
            "properties": props,
        })

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print(f"[UN/CNASNU] Wrote {len(records)} official UN/CNASNU records to {output_path}")
    return len(records)


def fetch_wikidata_peps(country_code: str, output_path: Path, qid: Optional[str] = None, limit: int = 5000) -> int:
    """Query Wikidata SPARQL for ALL living current & former PEPs (ministers, MPs, heads of state/gov, governors)."""
    cc = country_code.upper()
    country_qid = qid or COUNTRY_QIDS.get(cc)
    if not country_qid:
        raise ValueError(f"Unknown country code '{cc}'. Pass --qid Q... explicitly.")

    fetched_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    # Query ALL living citizens of the country who hold or have held a public office (P39),
    # covering both current and former PEPs (per FATF Recommendation 12).
    sparql = f"""
SELECT DISTINCT ?person ?personLabelEn ?personLabelFr ?personLabelAr ?posLabelEn ?posLabelFr ?dob ?startDate ?endDate WHERE {{
  ?person wdt:P31 wd:Q5 ;
          wdt:P27 wd:{country_qid} ;
          p:P39 ?stmt .
  ?stmt ps:P39 ?pos .
  FILTER NOT EXISTS {{ ?person wdt:P570 ?dod . }}
  OPTIONAL {{ ?stmt pq:P580 ?startDate . }}
  OPTIONAL {{ ?stmt pq:P582 ?endDate . }}
  OPTIONAL {{ ?person wdt:P569 ?dob . }}
  OPTIONAL {{ ?person rdfs:label ?personLabelEn . FILTER(LANG(?personLabelEn) = "en") }}
  OPTIONAL {{ ?person rdfs:label ?personLabelFr . FILTER(LANG(?personLabelFr) = "fr") }}
  OPTIONAL {{ ?person rdfs:label ?personLabelAr . FILTER(LANG(?personLabelAr) = "ar") }}
  OPTIONAL {{ ?pos rdfs:label ?posLabelEn . FILTER(LANG(?posLabelEn) = "en") }}
  OPTIONAL {{ ?pos rdfs:label ?posLabelFr . FILTER(LANG(?posLabelFr) = "fr") }}
}}
LIMIT {int(limit)}
"""
    url = f"{WIKIDATA_SPARQL_URL}?{urllib.parse.urlencode({'query': sparql, 'format': 'json'})}"
    print(f"[Wikidata PEPs {cc}/{country_qid}] Querying SPARQL endpoint (current + former, limit={limit}) ...")
    raw = http_get(url, accept="application/sparql-results+json", timeout=90)
    data = json.loads(raw.decode("utf-8"))

    # Group multiple positions per person QID
    grouped: Dict[str, Dict[str, Any]] = {}
    for row in data.get("results", {}).get("bindings", []):
        person_uri = row.get("person", {}).get("value", "")
        if not person_uri:
            continue
        person_qid = person_uri.rsplit("/", 1)[-1]
        en_name = row.get("personLabelEn", {}).get("value", "")
        fr_name = row.get("personLabelFr", {}).get("value", "")
        ar_name = row.get("personLabelAr", {}).get("value", "")
        pos_en = row.get("posLabelEn", {}).get("value", "")
        pos_fr = row.get("posLabelFr", {}).get("value", "")
        dob = row.get("dob", {}).get("value", "")[:10]
        start_yr = row.get("startDate", {}).get("value", "")[:4]
        end_yr = row.get("endDate", {}).get("value", "")[:4]

        if person_qid not in grouped:
            grouped[person_qid] = {
                "uri": person_uri,
                "names": [],
                "positions": [],
                "dob": dob,
                "has_current": False,
                "has_former": False,
            }
        grouped[person_qid]["names"].extend([fr_name, en_name, ar_name])
        if end_yr:
            grouped[person_qid]["has_former"] = True
            term = f" ({start_yr or '?'}–{end_yr})"
        else:
            grouped[person_qid]["has_current"] = True
            term = f" ({start_yr}–present)" if start_yr else ""

        for pos_label in (pos_fr, pos_en):
            if pos_label:
                grouped[person_qid]["positions"].append(f"{pos_label}{term}")
        if dob and not grouped[person_qid]["dob"]:
            grouped[person_qid]["dob"] = dob

    records: List[Dict[str, Any]] = []
    for person_qid, info in grouped.items():
        names = _unique_nonempty(info["names"])
        if not names:
            continue
        positions = _unique_nonempty(info["positions"])
        status_label = (
            f"Public Official / PEP ({cc})"
            if info["has_current"]
            else f"Former Public Official / PEP ({cc})"
        )
        props: Dict[str, Any] = {
            "name": names[:1],
            "nationality": [cc.lower()],
            "country": [cc.lower()],
            "topics": ["role.pep"],
            "riskLevel": ["MEDIUM"],
            "classification": [status_label],
            "sourceUrl": [info["uri"]],
            "notes": [f"Wikidata CC0 {status_label}; Synced: {fetched_date}"],
        }
        if len(names) > 1:
            props["weakAlias"] = names[1:]
        if positions:
            props["position"] = positions[:8]
        if info["dob"]:
            props["birthDate"] = [info["dob"]]

        records.append({
            "id": f"wd-pep-{cc.lower()}-{person_qid.lower()}",
            "schema": "Person",
            "datasets": [f"peps_{cc.lower()}_wikidata"],
            "properties": props,
        })

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print(f"[Wikidata PEPs {cc}] Wrote {len(records)} living current+former PEP records to {output_path}")
    return len(records)


def fetch_world_leaders_wikidata(output_path: Path, limit: int = 4000) -> int:
    """Query Wikidata CC0 for living current & former Heads of State and Heads of Government worldwide."""
    fetched_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    # Q48352 = head of state, Q2285706 = head of government, Q30461 = president, Q14212 = prime minister
    sparql = f"""
SELECT DISTINCT ?person ?personLabelEn ?personLabelFr ?personLabelAr ?posLabelEn ?countryCode ?dob ?startDate ?endDate WHERE {{
  VALUES ?officeClass {{ wd:Q48352 wd:Q2285706 }}
  ?pos wdt:P279* ?officeClass .
  ?person wdt:P31 wd:Q5 ;
          p:P39 ?stmt .
  ?stmt ps:P39 ?pos .
  FILTER NOT EXISTS {{ ?person wdt:P570 ?dod . }}
  OPTIONAL {{ ?stmt pq:P580 ?startDate . }}
  OPTIONAL {{ ?stmt pq:P582 ?endDate . }}
  FILTER(!BOUND(?endDate) || YEAR(?endDate) >= 1995)
  OPTIONAL {{ ?person wdt:P27/wdt:P297 ?countryCode . }}
  OPTIONAL {{ ?person wdt:P569 ?dob . }}
  OPTIONAL {{ ?person rdfs:label ?personLabelEn . FILTER(LANG(?personLabelEn) = "en") }}
  OPTIONAL {{ ?person rdfs:label ?personLabelFr . FILTER(LANG(?personLabelFr) = "fr") }}
  OPTIONAL {{ ?person rdfs:label ?personLabelAr . FILTER(LANG(?personLabelAr) = "ar") }}
  OPTIONAL {{ ?pos rdfs:label ?posLabelEn . FILTER(LANG(?posLabelEn) = "en") }}
}}
LIMIT {int(limit)}
"""
    url = f"{WIKIDATA_SPARQL_URL}?{urllib.parse.urlencode({'query': sparql, 'format': 'json'})}"
    print(f"[Wikidata World Leaders] Querying global living heads of state/government (limit={limit}) ...")
    raw = http_get(url, accept="application/sparql-results+json", timeout=90)
    data = json.loads(raw.decode("utf-8"))

    grouped: Dict[str, Dict[str, Any]] = {}
    for row in data.get("results", {}).get("bindings", []):
        person_uri = row.get("person", {}).get("value", "")
        if not person_uri:
            continue
        person_qid = person_uri.rsplit("/", 1)[-1]
        en_name = row.get("personLabelEn", {}).get("value", "")
        fr_name = row.get("personLabelFr", {}).get("value", "")
        ar_name = row.get("personLabelAr", {}).get("value", "")
        pos_en = row.get("posLabelEn", {}).get("value", "")
        cc = row.get("countryCode", {}).get("value", "").lower()
        dob = row.get("dob", {}).get("value", "")[:10]
        start_yr = row.get("startDate", {}).get("value", "")[:4]
        end_yr = row.get("endDate", {}).get("value", "")[:4]

        if person_qid not in grouped:
            grouped[person_qid] = {
                "uri": person_uri,
                "names": [],
                "positions": [],
                "countries": [],
                "dob": dob,
                "has_current": False,
            }
        grouped[person_qid]["names"].extend([en_name, fr_name, ar_name])
        if cc:
            grouped[person_qid]["countries"].append(cc)
        if not end_yr:
            grouped[person_qid]["has_current"] = True
            term = f" ({start_yr}–present)" if start_yr else ""
        else:
            term = f" ({start_yr or '?'}–{end_yr})"
        if pos_en:
            grouped[person_qid]["positions"].append(f"{pos_en}{term}")
        if dob and not grouped[person_qid]["dob"]:
            grouped[person_qid]["dob"] = dob

    records: List[Dict[str, Any]] = []
    for person_qid, info in grouped.items():
        names = _unique_nonempty(info["names"])
        if not names:
            continue
        positions = _unique_nonempty(info["positions"])
        countries = _unique_nonempty(info["countries"])
        status_label = "World Leader / PEP (Current)" if info["has_current"] else "World Leader / PEP (Former)"
        props: Dict[str, Any] = {
            "name": names[:1],
            "topics": ["role.pep"],
            "riskLevel": ["MEDIUM"],
            "classification": [status_label],
            "sourceUrl": [info["uri"]],
            "notes": [f"Wikidata CC0 {status_label}; Synced: {fetched_date}"],
        }
        if len(names) > 1:
            props["weakAlias"] = names[1:]
        if countries:
            props["nationality"] = countries[:3]
            props["country"] = countries[:3]
        if positions:
            props["position"] = positions[:6]
        if info["dob"]:
            props["birthDate"] = [info["dob"]]

        records.append({
            "id": f"wd-leader-{person_qid.lower()}",
            "schema": "Person",
            "datasets": ["peps_world_leaders_wikidata"],
            "properties": props,
        })

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print(f"[Wikidata World Leaders] Wrote {len(records)} global leader PEP records to {output_path}")
    return len(records)


def fetch_fr_dg_tresor(output_path: Path) -> int:
    """Download and normalize France DG Trésor Registre National des Gels d'Avoirs (EU + UN + FR sanctions)."""
    print(f"[FR DG Trésor] Downloading {FR_DG_TRESOR_URL} ...")
    raw = http_get(FR_DG_TRESOR_URL, accept="application/json", timeout=90)
    data = json.loads(raw.decode("utf-8"))
    fetched_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    details = (data.get("Publications") or {}).get("PublicationDetail") or []
    records: List[Dict[str, Any]] = []

    for item in details:
        reg_id = item.get("IdRegistre")
        nature = str(item.get("Nature") or "").strip()
        nom = str(item.get("Nom") or "").strip()
        if not reg_id or not nom:
            continue

        prenoms: List[str] = []
        aliases: List[str] = []
        birth_dates: List[str] = []
        birth_places: List[str] = []
        nationalities: List[str] = []
        positions: List[str] = []
        motifs: List[str] = []
        fondements: List[str] = []

        for field in item.get("RegistreDetail") or []:
            ftype = field.get("TypeChamp")
            vals = field.get("Valeur") or []
            for v in vals:
                if not isinstance(v, dict):
                    continue
                if ftype == "PRENOM" and v.get("Prenom"):
                    prenoms.append(str(v["Prenom"]).strip())
                elif ftype == "ALIAS" and v.get("Alias"):
                    aliases.append(str(v["Alias"]).strip())
                elif ftype == "DATE_DE_NAISSANCE":
                    y = str(v.get("Annee") or "").strip()
                    m = str(v.get("Mois") or "").strip()
                    d = str(v.get("Jour") or "").strip()
                    if y and m and d:
                        birth_dates.append(f"{y}-{m.zfill(2)}-{d.zfill(2)}")
                    elif y:
                        birth_dates.append(y)
                elif ftype == "LIEU_DE_NAISSANCE":
                    parts = [str(v.get(k) or "").strip() for k in ("Lieu", "Pays") if v.get(k)]
                    if parts:
                        birth_places.append(", ".join(parts))
                elif ftype == "NATIONALITE" and v.get("Pays"):
                    nationalities.append(str(v["Pays"]).strip())
                elif ftype == "TITRE" and v.get("Titre"):
                    positions.append(str(v["Titre"]).strip())
                elif ftype == "MOTIFS" and v.get("Motifs"):
                    motifs.append(str(v["Motifs"]).strip())
                elif ftype == "FONDEMENT_JURIDIQUE" and v.get("FondementJuridiqueLabel"):
                    fondements.append(str(v["FondementJuridiqueLabel"]).strip())

        is_person = "physique" in nature.lower()
        schema = "Person" if is_person else "Organization"

        names: List[str] = []
        if is_person and prenoms:
            names.append(f"{prenoms[0]} {nom}".strip())
            names.append(f"{nom}, {prenoms[0]}".strip())
        else:
            names.append(nom)
        names = _unique_nonempty(names)
        aliases = _unique_nonempty(aliases)

        notes = _unique_nonempty([
            f"DG Trésor Registre #{reg_id}",
            f"Fondement: {'; '.join(_unique_nonempty(fondements)[:2])}" if fondements else "",
            f"Synced: {fetched_date}",
            motifs[0][:400] if motifs else "",
        ])

        props: Dict[str, Any] = {
            "name": names[:1],
            "topics": ["sanction"],
            "riskLevel": ["HIGH"],
            "classification": ["France DG Trésor — Gel des Avoirs (EU/UN/FR)"],
            "sourceUrl": ["https://gels-avoirs.dgtresor.gouv.fr/"],
            "notes": notes,
        }
        all_aliases = _unique_nonempty(names[1:] + aliases)
        if all_aliases:
            props["weakAlias"] = all_aliases[:10]
        if birth_dates:
            props["birthDate"] = _unique_nonempty(birth_dates)[:3]
        if birth_places:
            props["birthPlace"] = _unique_nonempty(birth_places)[:3]
        if nationalities:
            props["nationality"] = _unique_nonempty(nationalities)[:4]
        if positions:
            props["position"] = _unique_nonempty(positions)[:4]

        records.append({
            "id": f"fr-dgtresor-{reg_id}",
            "schema": schema,
            "datasets": ["fr_dg_tresor_gels"],
            "properties": props,
        })

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print(f"[FR DG Trésor] Wrote {len(records)} official EU/UN/FR Gel des Avoirs records to {output_path}")
    return len(records)


def fetch_ofac_sdn(output_path: Path) -> int:
    """Download and normalize the official US Treasury OFAC SDN CSV (public domain)."""
    print(f"[OFAC SDN] Downloading {OFAC_SDN_CSV_URL} ...")
    raw_csv = http_get(OFAC_SDN_CSV_URL, accept="text/csv", timeout=90)
    text = raw_csv.decode("utf-8", errors="replace")
    fetched_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    records: List[Dict[str, Any]] = []
    reader = csv.reader(io.StringIO(text))
    for row in reader:
        if len(row) < 4:
            continue
        ent_num = row[0].strip()
        sdn_name = row[1].strip()
        sdn_type = row[2].strip().lower()
        program = row[3].strip()
        title = row[4].strip() if len(row) > 4 else ""
        remarks = row[11].strip() if len(row) > 11 else ""

        if not ent_num or not sdn_name or sdn_name == "-0-":
            continue

        # OFAC formats individual names as "LASTNAME, Firstname"; store both forms
        names = [sdn_name]
        if "," in sdn_name and sdn_type == "individual":
            parts = [p.strip() for p in sdn_name.split(",", 1)]
            if len(parts) == 2 and parts[1]:
                names.append(f"{parts[1]} {parts[0]}")

        schema = "Person" if sdn_type == "individual" else "Vessel" if sdn_type == "vessel" else "Organization"
        notes = _unique_nonempty([
            f"OFAC SDN #{ent_num}",
            f"Program: {program}" if program and program != "-0-" else "",
            f"Synced: {fetched_date}",
            remarks[:300] if remarks and remarks != "-0-" else "",
        ])
        props: Dict[str, Any] = {
            "name": _unique_nonempty(names)[:1],
            "topics": ["sanction"],
            "riskLevel": ["HIGH"],
            "classification": [f"OFAC SDN ({program})" if program and program != "-0-" else "OFAC SDN"],
            "sourceUrl": [OFAC_SDN_CSV_URL],
            "notes": notes,
        }
        if len(_unique_nonempty(names)) > 1:
            props["weakAlias"] = _unique_nonempty(names)[1:]
        if title and title != "-0-":
            props["position"] = [title]

        records.append({
            "id": f"ofac-sdn-{ent_num}",
            "schema": schema,
            "datasets": ["us_ofac_sdn"],
            "properties": props,
        })

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print(f"[OFAC SDN] Wrote {len(records)} official OFAC SDN records to {output_path}")
    return len(records)


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch public-domain sanctions & PEP datasets in FollowTheMoney JSONL format.")
    parser.add_argument("--un", action="store_true", help="Fetch UN Security Council Consolidated Sanctions List (backs CNASNU)")
    parser.add_argument("--ofac", action="store_true", help="Fetch US Treasury OFAC SDN Sanctions List (public domain)")
    parser.add_argument("--fr-gel", action="store_true", help="Fetch France DG Trésor Registre National des Gels d'Avoirs (EU + UN + FR sanctions)")
    parser.add_argument("--world-leaders", action="store_true", help="Fetch global living current & former Heads of State/Government from Wikidata (CC0)")
    parser.add_argument("--country", type=str, help="ISO-2 country code for Wikidata PEPs (e.g. MA, FR, AE, US)")
    parser.add_argument("--qid", type=str, help="Optional explicit Wikidata country QID (e.g. Q1028 for Morocco)")
    parser.add_argument("--limit", type=int, default=5000, help="Max SPARQL rows to fetch for Wikidata PEPs (default: 5000)")
    default_out = (
        Path(__file__).resolve().parents[2] / "custom-datasets"
        if "__file__" in globals() and len(Path(__file__).resolve().parents) > 2
        else Path("custom-datasets")
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=default_out,
        help="Output directory for JSONL files (default: custom-datasets/)",
    )
    args = parser.parse_args()

    if not args.un and not args.ofac and not args.fr_gel and not args.world_leaders and not args.country:
        parser.error("Specify at least --un, --ofac, --fr-gel, --world-leaders, and/or --country <ISO2>.")

    total = 0
    if args.un:
        total += fetch_un_consolidated(args.out_dir / "un-consolidated-sanctions.jsonl")
    if args.ofac:
        total += fetch_ofac_sdn(args.out_dir / "ofac-sdn-sanctions.jsonl")
    if args.fr_gel:
        total += fetch_fr_dg_tresor(args.out_dir / "fr-dg-tresor-sanctions.jsonl")
    if args.country:
        cc = args.country.lower()
        total += fetch_wikidata_peps(args.country, args.out_dir / f"peps-{cc}-wikidata.jsonl", qid=args.qid, limit=args.limit)
    if args.world_leaders:
        total += fetch_world_leaders_wikidata(args.out_dir / "peps-world-leaders-wikidata.jsonl", limit=args.limit)

    print(f"Done. Total records written: {total}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
