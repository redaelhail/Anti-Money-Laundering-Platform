#!/usr/bin/env python3
"""
Enrich data/outreach_top40_brokers.csv & .xlsx with public company contacts
from Charika.ma (Decision Maker, Role, Phone, Email, Website, Address, Capital).
"""

from __future__ import annotations

import csv
import html
import os
import re
import subprocess
import tempfile
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

BASE_URL = "https://www.charika.ma"
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
STOPWORDS = {
    "de", "d", "du", "des", "la", "le", "les", "et", "en", "au", "aux", "pour",
    "ste", "societe", "cabinet", "sarl", "sa", "cie", "compagnie", "assurance",
    "assurances", "courtage", "conseil", "maroc", "casablanca", "rabat",
}


def norm(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    s = "".join(c for c in nfkd if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def curl_post_search(query: str, cookie_path: str) -> str:
    cmd = [
        "curl", "-sL", "--max-time", "20",
        "-c", cookie_path, "-b", cookie_path,
        "-X", "POST",
        "-d", "sCountryCode=MA&sRegion=&sActivite=",
        "--data-urlencode", f"sDenomination={query}",
        "-A", UA,
        f"{BASE_URL}/societe-rechercher",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return res.stdout


def curl_get(url: str, cookie_path: str) -> str:
    cmd = [
        "curl", "-sL", "--max-time", "20",
        "-c", cookie_path, "-b", cookie_path,
        "-A", UA,
        url,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return res.stdout


def extract_candidate_slugs(search_html: str) -> list[str]:
    # Extract company profile links from search results (exclude sidebar popular companies)
    # Main search results appear inside class="goto-fiche" or h5/h4 result cards
    links = re.findall(r'href="(/?societe-[a-z0-9-]+-\d+)"', search_html)
    seen = set()
    out = []
    # Skip known top-sidebar companies that appear on every page
    sidebar_ignore = {
        "societe-ocp-57215",
        "societe-societe-afriquia-marocaine-de-distribution-de-carburants-66678",
        "societe-total-energies-marketing-maroc-4047",
        "societe-vivo-energy-maroc-2833",
    }
    for l in links:
        slug = l.lstrip("/")
        if slug in sidebar_ignore or slug in seen:
            continue
        seen.add(slug)
        out.append(slug)
    return out


def score_slug(broker_name: str, slug: str) -> float:
    # Remove leading "societe-" and trailing "-12345"
    slug_clean = re.sub(r"^societe-", "", slug)
    slug_clean = re.sub(r"-\d+$", "", slug_clean)
    slug_tokens = set(norm(slug_clean).split())

    name_no_paren = re.sub(r"\([^)]*\)", " ", broker_name)
    name_tokens = set(norm(name_no_paren).split())
    if not name_tokens or not slug_tokens:
        return 0.0

    # Distinctive tokens (excluding generic words)
    dist_name = name_tokens - STOPWORDS
    dist_slug = slug_tokens - STOPWORDS

    overlap_all = len(name_tokens & slug_tokens) / max(len(name_tokens), 1)
    overlap_dist = (
        len(dist_name & dist_slug) / max(len(dist_name), 1)
        if dist_name
        else overlap_all
    )
    # Bonus if slug contains "assur" or "courtag" or "broker" or "risk"
    domain_bonus = 0.15 if any(k in slug_clean for k in ["assur", "courtag", "broker", "risk", "reassur"]) else 0.0
    # Penalty for extra unrelated words in slug
    extra_ratio = len(slug_tokens - name_tokens) / max(len(slug_tokens), 1)
    return 0.55 * overlap_dist + 0.35 * overlap_all + domain_bonus - 0.15 * extra_ratio


def parse_company_page(page_html: str) -> dict[str, str]:
    info = {
        "decision_maker": "",
        "role": "",
        "phones": "",
        "email": "",
        "website": "",
        "address": "",
        "capital": "",
        "activity": "",
    }

    # Activity
    m_act = re.search(r"Activit(?:&eacute;|é)\s*:</b>\s*<h2[^>]*>(.*?)</h2>", page_html, re.S | re.I)
    if m_act:
        info["activity"] = html.unescape(re.sub(r"<[^>]+>", "", m_act.group(1))).strip()

    # Address
    m_addr = re.search(r"Adresse\s*</b>\s*</span>\s*<span>\s*<label[^>]*>(.*?)</label>", page_html, re.S | re.I)
    if m_addr:
        info["address"] = html.unescape(re.sub(r"\s+", " ", m_addr.group(1))).strip()

    # Phones (only inside <!-- Telephone --> ... <!-- Fax -->)
    m_tel_block = re.search(r"<!--\s*Telephone\s*-->(.*?)<!--\s*Fax\s*-->", page_html, re.S | re.I)
    if m_tel_block:
        phones = re.findall(r'class="marketingInfoTelFax"[^>]*>([^<]+)<', m_tel_block.group(1))
        clean_phones = []
        for p in phones:
            p = p.strip()
            if p and p not in clean_phones:
                clean_phones.append(p)
        info["phones"] = " / ".join(clean_phones[:2])

    # Email (only inside <!-- Email --> ... <!-- Site-Web -->)
    m_mail_block = re.search(r"<!--\s*Email\s*-->(.*?)<!--\s*Site-Web\s*-->", page_html, re.S | re.I)
    if m_mail_block:
        m_mail = re.search(r'mailto:([^"\'>\s]+)', m_mail_block.group(1), re.I)
        if m_mail and "charika.ma" not in m_mail.group(1).lower():
            info["email"] = m_mail.group(1).strip()

    # Website (inside <!-- Site-Web --> ... </div>)
    m_web_block = re.search(r"<!--\s*Site-Web\s*-->(.*?)</div>\s*<span class=\"glyphicons", page_html, re.S | re.I)
    if m_web_block:
        m_web = re.search(r'href="(https?://[^"]+)"', m_web_block.group(1), re.I)
        if m_web and "charika.ma" not in m_web.group(1).lower():
            info["website"] = m_web.group(1).strip()

    # Capital
    m_cap = re.search(r"Capital\s*</td>\s*<td[^>]*>(.*?)</td>", page_html, re.S | re.I)
    if not m_cap:
        m_cap = re.search(r"Capital\s*</b>.*?<span[^>]*>(.*?)</span>", page_html, re.S | re.I)
    if m_cap:
        cap_txt = html.unescape(re.sub(r"<[^>]+>", " ", m_cap.group(1)))
        info["capital"] = re.sub(r"\s+", " ", cap_txt).strip()

    # Contacts / Représentants
    m_rep = re.search(r"Contacts/Repr[eé]sentants(.*?)</table>", page_html, re.S | re.I)
    if m_rep:
        pairs = re.findall(
            r'<b[^>]*class="text-color"[^>]*>(.*?)</b>\s*</span>\s*<span>(.*?)</span>',
            m_rep.group(1),
            re.S | re.I,
        )
        names, roles = [], []
        for n_raw, r_raw in pairs:
            n_clean = html.unescape(re.sub(r"<[^>]+>", "", n_raw)).strip(" :\t\r\n")
            r_clean = html.unescape(re.sub(r"<[^>]+>", "", r_raw)).strip(" :\t\r\n")
            if n_clean and n_clean not in names:
                names.append(n_clean)
                roles.append(r_clean)
        info["decision_maker"] = " | ".join(names[:2])
        info["role"] = " | ".join(roles[:2])

    return info


def enrich_one(row: dict[str, str]) -> dict[str, str]:
    name = row["Cabinet (Raison sociale)"].strip()
    fd, cookie_path = tempfile.mkstemp(prefix="charika_", suffix=".txt")
    os.close(fd)
    try:
        # Build search queries: full name without parens, then acronym if present
        no_paren = re.sub(r"\([^)]*\)", "", name).strip(" -\"")
        queries = [no_paren]
        # Shorter fallback (first 3 significant words)
        words = [w for w in re.split(r"\s+", no_paren) if len(w) > 2]
        if len(words) > 3:
            queries.append(" ".join(words[:3]))

        best_slug = None
        best_score = 0.0
        for q in queries:
            time.sleep(0.2)
            s_html = curl_post_search(q, cookie_path)
            slugs = extract_candidate_slugs(s_html)
            for slug in slugs[:20]:
                sc = score_slug(name, slug)
                if sc > best_score:
                    best_score = sc
                    best_slug = slug
            if best_score >= 0.65:
                break

        result = {
            "charika_url": "",
            "decision_maker": "",
            "role": "",
            "phones": "",
            "email": "",
            "website": "",
            "address": "",
            "capital": "",
        }
        if best_slug and best_score >= 0.55:
            url = f"{BASE_URL}/{best_slug}"
            time.sleep(0.2)
            page_html = curl_get(url, cookie_path)
            parsed = parse_company_page(page_html)
            result.update(parsed)
            result["charika_url"] = url
        return result
    finally:
        if os.path.exists(cookie_path):
            os.remove(cookie_path)


def main() -> None:
    in_csv = Path("data/outreach_top40_brokers.csv")
    with in_csv.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    print(f"Enriching {len(rows)} brokers from Charika.ma...", flush=True)
    enriched: dict[str, dict[str, str]] = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(enrich_one, r): r["Code ACAPS"] for r in rows}
        done = 0
        for fut in as_completed(futs):
            code = futs[fut]
            try:
                enriched[code] = fut.result()
            except Exception as exc:
                print(f"ERROR {code}: {exc}", flush=True)
                enriched[code] = {}
            done += 1
            if done % 10 == 0 or done == len(rows):
                found = sum(1 for v in enriched.values() if v.get("charika_url"))
                print(f"Progress: {done}/{len(rows)} | matched on Charika: {found}", flush=True)

    headers = [
        "Priority", "Code ACAPS", "Cabinet (Raison sociale)", "Ville / Quartier",
        "Decision Maker", "Role", "Phone", "Email", "Address", "Capital",
        "Charika Profile", "LinkedIn Search", "Warm Intro?", "Status", "Audit Pain / Notes"
    ]

    out_rows = []
    matched_count = 0
    dm_count = 0
    phone_count = 0
    email_count = 0

    for r in rows:
        e = enriched.get(r["Code ACAPS"], {})
        if e.get("charika_url"):
            matched_count += 1
        if e.get("decision_maker"):
            dm_count += 1
        if e.get("phones"):
            phone_count += 1
        if e.get("email"):
            email_count += 1

        out_rows.append([
            r["Priority"],
            r["Code ACAPS"],
            r["Cabinet (Raison sociale)"],
            r["Ville / Quartier"],
            e.get("decision_maker", ""),
            e.get("role", ""),
            e.get("phones", ""),
            e.get("email", ""),
            e.get("address", ""),
            e.get("capital", ""),
            e.get("charika_url", ""),
            r["LinkedIn Search (Gérant/DG)"],
            "",
            "Ready to Contact" if (e.get("phones") or e.get("email") or e.get("decision_maker")) else "To Research",
            "",
        ])

    with in_csv.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerows(out_rows)

    import openpyxl
    from openpyxl.styles import Font, PatternFill

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Top 40 Brokers CRM"
    ws.append(headers)
    h_font = Font(bold=True, color="FFFFFF")
    h_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    for c in ws[1]:
        c.font = h_font
        c.fill = h_fill

    for r_idx, row in enumerate(out_rows, start=2):
        ws.append(row)
        if row[10]:
            ws.cell(row=r_idx, column=11).hyperlink = row[10]
            ws.cell(row=r_idx, column=11).value = "Fiche Charika"
            ws.cell(row=r_idx, column=11).style = "Hyperlink"
        if row[11]:
            ws.cell(row=r_idx, column=12).hyperlink = row[11]
            ws.cell(row=r_idx, column=12).value = "LinkedIn"
            ws.cell(row=r_idx, column=12).style = "Hyperlink"

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    widths = [10, 15, 42, 24, 28, 22, 24, 30, 38, 18, 16, 14, 12, 18, 30]
    for idx, w_val in enumerate(widths, start=1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(idx)].width = w_val

    wb.save("data/outreach_top40_brokers.xlsx")

    print("\n--- Charika Enrichment Summary ---")
    print(f"Matched on Charika: {matched_count}/{len(rows)}")
    print(f"Decision Makers found: {dm_count}/{len(rows)}")
    print(f"Phones found: {phone_count}/{len(rows)}")
    print(f"Emails found: {email_count}/{len(rows)}")
    print("Updated: data/outreach_top40_brokers.csv & data/outreach_top40_brokers.xlsx")


if __name__ == "__main__":
    main()
