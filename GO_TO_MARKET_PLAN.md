# SanctionsGuard Pro — Go-To-Market & Monetization Plan

## 1. Founder Profile & Constraints
- **Background:** AI Engineer Consultant (React, TypeScript, Python/FastAPI, cloud PoC/MVP deployments).
- **Available Time:** 5–10 hours/week (nights & weekends).
- **Realistic Milestones:**
  - **60-Day Goal:** **1–2 paying founding clients** (**3,000–6,000 MAD/mo** or **15,000–30,000 MAD** annual upfront) to prove real willingness to pay.
  - **3–6 Month Goal:** **5–10 paying firms** (**\$1,000–\$3,000/month** recurring).
- **Sales Style:** Open to warm intros, direct outreach, phone/WhatsApp follow-ups, and 5-minute live demos.
- **Compliance / IP Hygiene:** Strictly focused on SanctionsGuard Pro (independently built personal project); zero overlap with employer's internal PoCs, IP, or clients. Confirm legal invoicing vehicle (e.g., *Auto-Entrepreneur* or *SARL* with ICE/RC/IF) before issuing first *facture*.

---

## 2. Strategic Focus: Single Beachhead ICP
Do **not** target government regulators or public tenders (e.g., ACAPS `AO 15/2023/ACAPS`). Those sales cycles are impossible for a solo part-time founder.

Also do **not** scatter outreach across 4 different verticals at once. Start with **one** beachhead under Moroccan Law 43-05 (*personnes assujetties*) where inspection pressure and budgets are real:

- **Primary Beachhead:** **Mid-sized Insurance Brokers (*Cabinets de Courtage d'Assurance*, Casablanca & Rabat)** — directly supervised by ACAPS, actively audited on LBC/FT, and large enough to afford 2,000–4,000 MAD/mo.
- **Secondary Test (only if primary stalls):** **Currency Exchange Bureaus (*Bureaux de Change*) & Payment Institutions** (Office des Changes / BAM supervision).
- **Defer for Later:** Solo *Notaires* and small real estate agencies (high price sensitivity, slow SaaS adoption).

### Why We Win (Honest Value Prop)
- **What clients actually buy:** Not "AI screening" — **audit-ready proof** (*Attestation de Filtrage LBC/FT* PDF) to show an ACAPS/ANRF inspector and avoid sanctions/fines.
- **Price gap:** Enterprise incumbents (Refinitiv World-Check, Dow Jones, ComplyAdvantage) cost \$10k–\$50k/year — out of reach for Moroccan SMBs.
- **CNASNU + International Coverage:** Fast, simple screening against CNASNU / UN / EU / OFAC lists with batch Excel upload and risk scoring.
- **Moroccan PEP Upside (Work in Progress):** Custom Moroccan PEP datasets are a future differentiator, **not yet a finished moat** (`custom-datasets/moroccan-entities.jsonl` is currently empty; `moroccan_councillors.jsonl` has 112 records). Populate and verify before pitching Moroccan PEPs live.

---

## 3. Core Offer, Pricing & Ops Model
- **Product:** SanctionsGuard Pro — Hosted LBC/FT Screening (*CNASNU + Sanctions Internationales + Balayage Excel + Scoring Risque + Attestation PDF horodatée*).
- **Deployment Policy:** **Single hosted SaaS instance only** for the first 5–10 clients. Do **not** offer per-client self-hosted Docker installs on 5–10 hrs/week unless a client pays **30,000+ MAD/year** (otherwise weekend ops/updates will burn you out).
- **Pricing Targets:**
  - **Founding Client Pilot (First 2–3 firms):** **1,500–2,000 MAD/month** (or **15,000 MAD/year** upfront) in exchange for feedback + testimonial/referral.
  - **Standard SaaS Plan:** **2,500–4,000 MAD/month** (or **25,000–35,000 MAD/year**).
- **Payment & Legal:**
  - Bill via **virement bancaire** or cheque against a Moroccan *facture* (do not waste time on Stripe — Moroccan SMBs rarely pay B2B SaaS by card).
  - Include clear ToS/PDF disclaimer: SanctionsGuard Pro is a decision-support screening tool; final LBC/FT compliance responsibility remains with the client's *Responsable Conformité*.

---

## 4. Scope Guardrails (What NOT to Build vs. What to Finish)

### DO NOT Build Right Now
- Regulator-only features from `docs/ACAPS_FEATURES.md` Sections 3 & 4 (Control Missions Management, Annual Supervision Questionnaires).
- Self-serve billing portals, marketing blogs, or custom multi-VPS client deployments.
- Heavy custom scrapers for 5+ government lists *before* validating demand with real demos.

### ONLY 3 Pre-Launch Deliverables (Week 1–2)
1. **Fix & Upgrade 1-Click PDF *Attestation de Filtrage LBC/FT*:**
   - Foundation already exists in `backend/app/api/v1/endpoints/reports.py` (note: fix the `StreamingResponse(io=pdf_buffer)` → `content=pdf_buffer` bug first).
   - Ensure the PDF is French/audit-ready and includes: screened entity name/ID, date & UTC timestamp, operator who ran the check, exact lists & versions/dates checked, match results, analyst decision (*Match / Faux Positif*), justification note, unique reference/hash ID, and legal disclaimer.
2. **Demo Data & Commercial Licensing Path:**
   - **For Demos (Now):** Verify what lists are actually loaded in Yente/Elasticsearch. Either populate & test `custom-datasets/moroccan-entities.jsonl` so live Moroccan lookups work reliably, or scope demo messaging strictly to CNASNU + UN/EU/OFAC until the PEP list is verified.
   - **For Paying Clients (Client #1+):** OpenSanctions' free tier is non-commercial (`CC-BY-NC`). Price out OpenSanctions' commercial license early vs. lightweight direct ingestion of official public-domain lists (CNASNU, UN Consolidated, EU, OFAC SDN) — fund the commercial path as soon as Client #1 signs, and define a clear update cadence for CNASNU alerts.
3. **Live Hosted Demo Environment:**
   - Deploy `docker-compose.yml` to an **8GB RAM VPS** (e.g., Hetzner CX32/CPX31 at ~€10–€15/mo — required because Elasticsearch reserves 2GB heap on its own) with HTTPS and a clean demo account for 5-minute live demos.

---

## 5. 60-Day Execution Playbook (5–10 hrs/week)
- **Week 1 (6–8 hrs) — Demo-Ready Product:**
  - Fix `reports.py` PDF bug and upgrade the *Attestation de Filtrage LBC/FT* PDF template.
  - Audit/fix demo datasets (`custom-datasets/` + Yente index) so live searches never embarrass you in a demo.
  - Deploy live HTTPS demo on an 8GB Hetzner VPS.
- **Week 2 (6 hrs) — Targeted List & Warm-First Outreach:**
  - Build a focused list of **30–40 Casablanca/Rabat Insurance Brokers** (*Gérants*, *Directeurs*, *Responsables Conformité*).
  - **Prioritize warm intros first** (personal network, LinkedIn 2nd-degree intros, compliance consultants), supplemented by direct email/LinkedIn + phone/WhatsApp follow-ups offering a 5-minute live demo.
- **Weeks 3–8 (6–8 hrs/wk) — Demos, Feedback & First Revenue:**
  - Run **8–12 live demos**; ask every prospect what their last ACAPS/ANRF audit actually asked for.
  - Close **1–2 founding clients** on the pilot offer (1,500–2,000 MAD/mo or 15,000 MAD/yr via bank transfer).
  - Lock in commercial sanctions data licensing with Client #1 revenue and refine based on real usage before expanding to a second vertical.

---

## 6. Next Agent Instructions
When continuing in the `sanctionsguard-pro` workspace, start by:
1. Auditing `backend/app/api/v1/endpoints/reports.py`, `backend/app/services/pdf_report_service.py`, and the frontend report download flow to fix the `StreamingResponse` bug and upgrade the PDF into an audit-ready *Attestation de Filtrage LBC/FT*.
2. Auditing `custom-datasets/` and `backend/app/api/v1/endpoints/data_sources.py` to see what lists are actually indexed and verify demo-readiness.
3. Keeping execution strictly inside **Week 1** without scope creep.
