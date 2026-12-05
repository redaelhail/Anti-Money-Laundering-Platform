#!/usr/bin/env python3
"""
Scrape the full ACAPS insurance intermediaries directory (100% coverage):
https://www.acaps.ma/fr/l-autorite/decouvrir-l-autorite/secteurs-controles/liste-des-intermediaires-d-assurances

Why city-bucketed scraping?
The ACAPS Drupal view uses randomized sorting on paginated queries (?page=N),
so naive pagination misses ~35% of rows. Filtering by municipality
(field_ville_target_id) and splitting buckets >20 rows by quality
(field_qualite_target_id) + cache-busted passes recovers ~100% of rows.

Outputs:
- data/acaps_intermediaires.xlsx (3 formatted sheets)
- data/acaps_intermediaires_all.csv
- data/acaps_courtiers_all.csv
- data/acaps_courtiers_casa_rabat.csv
"""

from __future__ import annotations

import csv
import html
import math
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

BASE_URL = (
    "https://www.acaps.ma/fr/l-autorite/decouvrir-l-autorite/"
    "secteurs-controles/liste-des-intermediaires-d-assurances"
)
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
}
COLUMNS = [
    "Code ACAPS",
    "Qualité",
    "Raison sociale / Représentant",
    "Mandante",
    "Ville",
]
QUALITE_IDS = ["858", "859", "1216"]  # AGENT, COURTIER, BUREAU DE GESTION DIRECTE


def fetch_url(params: dict[str, str | int], retries: int = 3) -> str:
    query = urllib.parse.urlencode(params)
    url = f"{BASE_URL}?{query}" if query else BASE_URL
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=25) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception as exc:
            if attempt == retries:
                raise RuntimeError(f"Failed {url} after {retries} attempts: {exc}") from exc
            time.sleep(0.8 * attempt)
    raise RuntimeError(f"Unexpected retry exit for {url}")


def parse_total(page_html: str) -> int:
    m = re.search(r"Affichage\s+de\s+\d+\s+à\s+\d+\s+sur\s+(\d+)", page_html)
    return int(m.group(1)) if m else 0


def parse_ville_ids(page_html: str) -> list[tuple[str, str]]:
    m = re.search(r'<select[^>]*name="field_ville_target_id"[^>]*>(.*?)</select>', page_html, re.S)
    if not m:
        return []
    opts = re.findall(r'<option[^>]*value="([^"]*)"[^>]*>(.*?)</option>', m.group(1), re.S)
    return [(v, html.unescape(l).strip()) for v, l in opts if v and v != "All"]


def clean_cell(raw_html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", raw_html)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def parse_rows(page_html: str) -> list[tuple[str, ...]]:
    tbody_match = re.search(r"<tbody[^>]*>(.*?)</tbody>", page_html, re.S)
    if not tbody_match:
        return []
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tbody_match.group(1), re.S):
        tds = [clean_cell(td) for td in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(tds) >= 5:
            rows.append(tuple(tds[:5]))
    return rows


def scrape_large_bucket(
    base_params: dict[str, str | int],
    expected_total: int,
    initial_rows: list[tuple[str, ...]],
    max_passes: int = 18,
) -> set[tuple[str, ...]]:
    seen = set(initial_rows)
    if expected_total <= 20 or len(seen) >= expected_total:
        return seen

    num_pages = math.ceil(expected_total / 20)
    # Pass 0: remaining pages 1..num_pages-1
    for p in range(1, num_pages):
        params = {**base_params, "page": p}
        seen.update(parse_rows(fetch_url(params)))
        if len(seen) >= expected_total:
            return seen

    # Extra cache-busted passes until all rows in this bucket are collected
    for s in range(1, max_passes + 1):
        before = len(seen)
        for p in range(num_pages):
            params = {**base_params, "page": p, "_s": s}
            seen.update(parse_rows(fetch_url(params)))
            if len(seen) >= expected_total:
                return seen
        if len(seen) == before and s >= 4:
            break
    return seen


def scrape_ville(vid: str) -> tuple[str, int, set[tuple[str, ...]]]:
    params = {"field_ville_target_id": vid}
    h = fetch_url(params)
    total = parse_total(h)
    rows = parse_rows(h)
    if total == 0:
        return vid, 0, set()
    if total <= 20:
        return vid, total, set(rows)

    # Split large city by quality so each sub-bucket is smaller and faster
    collected: set[tuple[str, ...]] = set(rows)
    for qid in QUALITE_IDS:
        q_params = {"field_ville_target_id": vid, "field_qualite_target_id": qid}
        qh = fetch_url(q_params)
        q_total = parse_total(qh)
        if q_total == 0:
            continue
        q_rows = parse_rows(qh)
        collected.update(scrape_large_bucket(q_params, q_total, q_rows))
    return vid, total, collected


def normalize_text(value: str) -> str:
    nfkd = unicodedata.normalize("NFKD", value or "")
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


def is_casa_rabat(ville: str) -> bool:
    v = normalize_text(ville)
    keywords = [
        "casablanca",
        "casa",
        "rabat",
        "sale",
        "temara",
        "mohammedia",
        "bouskoura",
        "dar bouazza",
        "ain sebaa",
        "anfa",
        "hay hassani",
        "maarif",
        "sidi bernoussi",
        "ben m'sick",
        "moulay rachid",
    ]
    return any(k in v for k in keywords)


def write_csv(path: Path, rows: list[tuple[str, ...]]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(COLUMNS)
        writer.writerows(rows)


def write_xlsx(
    path: Path,
    all_rows: list[tuple[str, ...]],
    courtiers: list[tuple[str, ...]],
    casa_rabat_courtiers: list[tuple[str, ...]],
) -> bool:
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill
    except ImportError:
        return False

    wb = openpyxl.Workbook()
    sheets = [
        ("Courtiers Casa-Rabat", casa_rabat_courtiers),
        ("Tous les Courtiers", courtiers),
        ("Tous les Intermédiaires", all_rows),
    ]

    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")

    for idx, (title, data) in enumerate(sheets):
        ws = wb.active if idx == 0 else wb.create_sheet(title=title)
        ws.title = title
        ws.append(COLUMNS)
        for cell in ws[1]:
            cell.font = header_font
            cell.fill = header_fill
        for row in data:
            ws.append(list(row))
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        widths = [16, 28, 46, 30, 30]
        for col_idx, width in enumerate(widths, start=1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = width

    wb.save(path)
    return True


def main() -> None:
    out_dir = Path(__file__).resolve().parent.parent / "data"
    out_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    print("Fetching ACAPS index page...", flush=True)
    index_html = fetch_url({})
    site_total = parse_total(index_html)
    villes = parse_ville_ids(index_html)
    print(f"Site reports {site_total} total intermediaries across {len(villes)} municipality options.", flush=True)

    all_set: set[tuple[str, ...]] = set()
    failed_villes: list[str] = []

    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = {pool.submit(scrape_ville, vid): (vid, label) for vid, label in villes}
        done = 0
        for fut in as_completed(futures):
            vid, label = futures[fut]
            try:
                _, _, rows = fut.result()
                all_set.update(rows)
            except Exception as exc:
                print(f"ERROR ville {vid} ({label}): {exc}", flush=True)
                failed_villes.append(f"{vid}:{label}")
            done += 1
            if done % 100 == 0 or done == len(villes):
                print(f"Progress: {done}/{len(villes)} municipalities | {len(all_set)} unique rows", flush=True)

    # Sort cleanly by Qualité, Ville, Raison sociale
    all_rows = sorted(all_set, key=lambda r: (r[1], normalize_text(r[4]), normalize_text(r[2]), r[0]))
    courtiers = [r for r in all_rows if "courtier" in normalize_text(r[1])]
    casa_rabat_courtiers = [r for r in courtiers if is_casa_rabat(r[4])]

    all_csv = out_dir / "acaps_intermediaires_all.csv"
    courtiers_csv = out_dir / "acaps_courtiers_all.csv"
    casa_rabat_csv = out_dir / "acaps_courtiers_casa_rabat.csv"
    xlsx_path = out_dir / "acaps_intermediaires.xlsx"

    write_csv(all_csv, all_rows)
    write_csv(courtiers_csv, courtiers)
    write_csv(casa_rabat_csv, casa_rabat_courtiers)
    wrote_xlsx = write_xlsx(xlsx_path, all_rows, courtiers, casa_rabat_courtiers)

    counts: dict[str, int] = {}
    for r in all_rows:
        counts[r[1]] = counts.get(r[1], 0) + 1

    elapsed = time.time() - t0
    print("\n--- Final Scrape Summary ---")
    print(f"Elapsed: {elapsed:.1f}s")
    print(f"Failed municipalities: {len(failed_villes)} {failed_villes[:5]}")
    print(f"Total unique rows: {len(all_rows)} / {site_total} ({len(all_rows)/max(site_total,1)*100:.1f}%)")
    for q, c in sorted(counts.items(), key=lambda x: -x[1]):
        print(f"  - {q}: {c}")
    print(f"Courtiers (Casablanca/Rabat metro): {len(casa_rabat_courtiers)}")
    print(f"Saved: {all_csv}")
    print(f"Saved: {courtiers_csv}")
    print(f"Saved: {casa_rabat_csv}")
    if wrote_xlsx:
        print(f"Saved: {xlsx_path}")


if __name__ == "__main__":
    main()
