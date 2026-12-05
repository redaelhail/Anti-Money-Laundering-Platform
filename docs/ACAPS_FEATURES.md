# ACAPS LBC/FT Supervision Platform Features (AO 15/2023/ACAPS)

Based on the official specifications, here is the prioritized list of required features for the platform.

### 1. LBC/FT Filtering and Mass Screening (Core Filtering Features)
* **Status in current project:** **Present** (Individual screening and Mass screening are fully implemented and functional).
* **Individual Screening (Filtrage Individuel):** Ability to search and screen physical and moral persons against sanction lists.
* **Mass Screening (Balayage):** Ability to upload an Excel file for batch screening of a list of clients, creating asynchronous jobs with trackable status.
* **Sanctions Lists Management:** Screening against:
  * Mandatory lists: CNASNU (UN Security Council Resolutions).
  * Facultative lists: Other international competent organizations.
  * PPE (Politically Exposed Persons) lists.
  * Other relevant public sources or media.
* **Alert Handling (Flagging):** Ability to review screening matches, flag profiles (e.g., "matches client", "does not match"), and add qualitative comments.
* **History and Export:** Full history of all searches performed, with advanced filtering (by date, name, status) and the ability to export results to Excel.

### 2. Risk Exposure Scoring (Risk Scoring Engine)
* **Status in current project:** **Present** (Risk Scoring Engine with Inherent Risk, Risk Management Device, and Net Risk is implemented in `app/services/risk_scoring_engine.py` and exposed via API).
* **Identity Sheet (Fiche Signalétique):** Centralized profile for each supervised entity containing key figures, contacts, activities, and the latest scoring results.
* **Automated Score Calculation:** Automated calculation based on pre-defined formulas and questionnaire answers to produce:
  * *Inherent Risk Score* (Score du Risque Inhérent).
  * *Risk Control Mechanism Score* (DMR).
  * *Net Risk Matrix* (combining Inherent Risk and DMR).
* **Expert Review:** Ability for ACAPS experts to manually review, adjust, and validate the automatically calculated scores.
* **Control Domains:** Automatic identification and generation of editable analysis sheets for control domains based on the scoring.

### 3. Control Missions Management (Audit & Supervision Workflow)
* **Status in current project:** **Absent**.
* **Planning:** Creation of missions, assigning resources (controllers), defining themes, and automatically generating mission letters via templates.
* **Document Tracking:** Dashboard to track the request and receipt of required documents from the supervised entities.
* **Execution & Framing:** Planning the work program by domain, generating framing notes, and managing control sheets (findings, recommendations, legal basis).
* **Report Generation:** Automated generation of provisional and definitive control reports.
* **Action Plans Tracking:** Post-control management to define corrective actions, track their execution status, allow entity feedback, and manage deadlines with automated alerts.

### 4. Periodic Questionnaires Collection and Processing
* **Status in current project:** **Absent**.
* **Entity Portal:** Authenticated external access for entities to download, fill, and upload their annual LBC/FT questionnaires.
* **Campaign Management:** Alerts, notifications, and reminders for overdue responses.
* **Receipt Tracking:** Dashboard for ACAPS to track submission rates and visualize questionnaire versions and data.

### 5. Reporting and Dashboarding
* **Status in current project:** **Partially Present** (Basic dashboard exists, but lacks advanced LBC/FT analytics and consolidated reports).
* **Consolidated Reporting:** Cross-analysis and aggregation of risk maps by theme, entity type, and risk domains.
* **Analytical Reporting:** Confrontation of evaluations, period-over-period comparisons, and key indicator production.
* **Report Builder:** Customizable reports (tables/charts) that administrators can parameterize themselves.
* **Historization:** Complete versioning and historical tracking of all risk evaluations, scores, and related documents.

### 6. Administration and Security (Foundation)
* **Status in current project:** **Partially Present** (Needs advanced RBAC, complex password policies, and strict audit trails).
* **Profile & Permissions Management:** Granular access control for different roles (Controller, Manager, External Focal Point, Super-user/Interim).
* **Audit Trail (Piste d'Audit):** Exhaustive logging of all user actions (who, what, when, IP address).
* **Advanced Authentication:** Integration with LDAP/Radius for internal users, complex password policies for external users, CAPTCHA, and auto-logout after inactivity.
* **Technical Requirements (OWASP/DGSSI):** 3-tier architecture, responsive design, data encryption (at rest and in transit), protection against vulnerabilities (SQLi, XSS), and integration capabilities via Web Services/XML.
