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
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

USER_AGENT = "SanctionsGuardPro/1.0 (https://sanctionsguard.pro; compliance-ingestion)"
UN_CONSOLIDATED_URL = "https://scsanctions.un.org/resources/xml/en/consolidated.xml"
OFAC_SDN_CSV_URL = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.CSV"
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


def http_get(url: str, accept: str = "*/*", timeout: int = 60) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": accept,
        },
    )
    context = None
    try:
        import certifi
        import ssl
        context = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        pass
    with urllib.request.urlopen(req, timeout=timeout, context=context) as resp:
        return resp.read()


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


def fetch_wikidata_peps(country_code: str, output_path: Path, qid: Optional[str] = None, limit: int = 500) -> int:
    """Query Wikidata SPARQL for living PEPs (ministers, MPs, heads of state/gov, governors) for any country."""
    cc = country_code.upper()
    country_qid = qid or COUNTRY_QIDS.get(cc)
    if not country_qid:
        raise ValueError(f"Unknown country code '{cc}'. Pass --qid Q... explicitly.")

    fetched_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    # Query living citizens of the country who hold a public office (P39) without an end time (P582),
    # or started in 2015+ (recent/current PEPs per FATF Recommendation 12).
    sparql = f"""
SELECT DISTINCT ?person ?personLabelEn ?personLabelFr ?personLabelAr ?posLabelEn ?posLabelFr ?dob WHERE {{
  ?person wdt:P31 wd:Q5 ;
          wdt:P27 wd:{country_qid} ;
          p:P39 ?stmt .
  ?stmt ps:P39 ?pos .
  FILTER NOT EXISTS {{ ?person wdt:P570 ?dod . }}
  OPTIONAL {{ ?stmt pq:P582 ?endDate . }}
  OPTIONAL {{ ?stmt pq:P580 ?startDate . }}
  FILTER(!BOUND(?endDate) || YEAR(?endDate) >= 2020)
  FILTER(!BOUND(?startDate) || YEAR(?startDate) >= 2010)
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
    print(f"[Wikidata PEPs {cc}/{country_qid}] Querying SPARQL endpoint (limit={limit}) ...")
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

        if person_qid not in grouped:
            grouped[person_qid] = {
                "uri": person_uri,
                "names": [],
                "positions": [],
                "dob": dob,
            }
        grouped[person_qid]["names"].extend([fr_name, en_name, ar_name])
        grouped[person_qid]["positions"].extend([pos_fr, pos_en])
        if dob and not grouped[person_qid]["dob"]:
            grouped[person_qid]["dob"] = dob

    records: List[Dict[str, Any]] = []
    for person_qid, info in grouped.items():
        names = _unique_nonempty(info["names"])
        if not names:
            continue
        positions = _unique_nonempty(info["positions"])
        props: Dict[str, Any] = {
            "name": names[:1],
            "nationality": [cc.lower()],
            "country": [cc.lower()],
            "topics": ["role.pep"],
            "riskLevel": ["MEDIUM"],
            "classification": [f"Public Official / PEP ({cc})"],
            "sourceUrl": [info["uri"]],
            "notes": [f"Wikidata CC0 public official ({cc}); Synced: {fetched_date}"],
        }
        if len(names) > 1:
            props["weakAlias"] = names[1:]
        if positions:
            props["position"] = positions[:6]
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

    print(f"[Wikidata PEPs {cc}] Wrote {len(records)} living PEP records to {output_path}")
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
    parser.add_argument("--country", type=str, help="ISO-2 country code for Wikidata PEPs (e.g. MA, FR, AE, US)")
    parser.add_argument("--qid", type=str, help="Optional explicit Wikidata country QID (e.g. Q1028 for Morocco)")
    parser.add_argument("--limit", type=int, default=600, help="Max SPARQL rows to fetch for Wikidata PEPs (default: 600)")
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

    if not args.un and not args.ofac and not args.country:
        parser.error("Specify at least --un, --ofac, and/or --country <ISO2>.")

    total = 0
    if args.un:
        total += fetch_un_consolidated(args.out_dir / "un-consolidated-sanctions.jsonl")
    if args.ofac:
        total += fetch_ofac_sdn(args.out_dir / "ofac-sdn-sanctions.jsonl")
    if args.country:
        cc = args.country.lower()
        total += fetch_wikidata_peps(args.country, args.out_dir / f"peps-{cc}-wikidata.jsonl", qid=args.qid, limit=args.limit)

    print(f"Done. Total records written: {total}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
