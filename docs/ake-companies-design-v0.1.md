# Ake Companies – program design

> **Repository copy.** Client and staff names have been removed from this copy. The full version is in Ake's Claude Project.

**Version:** v0.1 draft · **Date:** 11 December 2026 · **By:** Claude, for Matt Davis
**Status:** design. Nothing built. Reads with `claude/ake-companies-tool-requirements-v0.1.md` (statutory detail, service offer, gap check), `claude/companies-filing-design-v0.1.md` (annual return filing and controls) and `claude/cas360-companies-office-scan.md`.

---

## 1. Decisions taken (Matt, 11 Dec 2026)

| # | Decision | Answer |
|---|---|---|
| 1 | System of record | **Azure database.** Signed documents stay in each company's FYI statutory folder. |
| 2 | Registered office offer | **All company clients from launch** (not staged). |
| 3 | Directors' alternative address (law in force 18 Nov 2026) | **Not offered yet.** Design allows for it. |
| 4 | Filing login | **The shared Ake Accounting Companies Office login.** |
| 5 | Named approver for each filing | **Matt or Orijhan during the pilot, then client managers.** |
| 6 | CAS 360 | **Subscription ended 11 Dec 2026.** No parallel run is possible. |
| 7 | AML for registered office companies | Every client already goes through AML at onboarding under Ake's policy. **Ori does any extra work; the AML compliance officer owns it.** |
| 8 | P0026 sign-off before live client data | **Two directors.** |

**Consequences Claude is flagging (recommendations, not decisions):**
- **Decision 2:** "launch" must mean the mail register, records location and AML checks are working in the tool. A company moves to Ake's address only after its CDD is confirmed current. Otherwise Ake sells the service before it can deliver it.
- **Decision 4:** a shared login means the Companies Office record can't show which person filed. The tool's own log has to carry that (approver's Microsoft 365 identity on every filing). **To verify:** that RealMe and Companies Office terms allow a shared login for an organisation account, and where the shared credentials and two-factor device live (Practice Protect is the obvious home). This is a director-level check.
- **Decision 6:** until the MVP is live, annual returns are filed by hand on the Companies Office website and tracked on the existing spreadsheet (section 9).

---

## 2. CAS 360 exit – what was saved (fact)

Exported 11 Dec 2026 to **Office Drive > Admin & IT > Softwares > Companies Office > CAS 360 export Dec 2026** (README in the folder):
- **Registers:** Full Company Register Set, one PDF for each of the 17 current companies.
- **Reports:** Companies Listing, Annual Return Listing, Document Status, Company Report, AML Compliance Report, AML Compliance Status, ID Verification Status, Documents list (79 documents), Trust Listing and Trust Report (2 trusts).
- **Documents:** attachments for 68 of the 79 CAS 360 documents, zipped per company. The other 11 had no attachment.
- **Not exported:** the 51 deactivated companies (CAS 360 excludes them from reports unless restored), trust registers, contacts, templates and settings.

**Annual returns – CAS 360's status is not reliable.** CAS 360 showed 15 of 17 returns for 2026 as not lodged through it. The Companies Register shows six of those were filed on time. The other 11 are being checked outside this repository.

---

## 3. Scope and phases

| Phase | What | Why this order |
|---|---|---|
| **0. Interim (now)** | Manual tracking and filing; migrate CAS 360 data | CAS 360 is gone |
| **1. MVP** | Company list and roles · register sync and mismatch view · annual return cycle (due list, confirmation pack, named approval, filing, log) · registered office obligations (records location, inbound legal documents, inspection log) · AML status for registered office companies · audit log · authority tracking · both offices (Whakatāne and KREA) | Replaces what Ake used in CAS 360 and makes the registered office service real |
| **2. Changes and registers** | Director, shareholder and address changes with statutory deadlines · share register and transfer ledger · interests register · document generation from Ake templates with e-signing · LTC/QC watch | Needs the MVP data model in place |
| **3. Later** | Formation and name reservation · ceasing companies · client view · directors' alternative address · trusts | Separate decisions |

**Design call (recommendation):** companies only for now, but the main table is "entities" with a type, so trusts can be added without a rebuild.

---

## 4. People and permissions

| Role | Who | Can do |
|---|---|---|
| Administrator | Matt, Orijhan | Everything, including users and settings |
| Company secretarial | Ori | Maintain companies, prepare returns and documents, log mail and inspections, AML follow-up tasks |
| Client manager | Each CM (both offices) | See their companies, confirm details with the client, approve filings after the pilot |
| Approver (pilot) | Matt or Orijhan | Approve each filing |
| AML compliance officer | Ake's AML compliance officer | Sign off CDD reviews; see the AML list and annual report count |
| Read-only | Other staff | Company list and due dates, no personal data |

Sign-in is each person's own Microsoft 365 account. Residential addresses, dates of birth and ID details show only to Administrator, Company secretarial and the AML compliance officer.

---

## 5. Data model

| Table | Holds | Notes |
|---|---|---|
| `entities` | Company number, NZBN, name, type, status, annual return month, office (Whakatāne/KREA), client manager, FYI client link | One row per company |
| `entity_roles` | Which of roles A (registered office), B (filing agent), C (records keeper) apply, start and end dates, Ignition service link | Drives which obligations show |
| `persons` | People and corporate holders | Restricted fields flagged |
| `officers` | Director appointments and cessations, consent document link | Dates drive the 20-working-day deadline |
| `share_classes`, `holdings`, `share_transactions` | Current holdings and the ledger (issue, transfer, cancel) | Ledger is append-only |
| `addresses` | Registered office, address for service, address for records, with effective dates and an "is Ake address" flag | Used for the registered office count |
| `register_snapshots` | What the Companies Register said at each sync | Source for the mismatch view |
| `filings` | Annual returns and changes: status, client confirmation, approver, time, MBIE reference, fee | One row per filing; never edited after lodgement |
| `events` and `deadlines` | Change events with their statutory deadline and status | Rules table sets the working-day counts |
| `documents` | Type, date, FYI link, retention date | The file itself stays in FYI |
| `records_locations` | Where each class of s 189 record is held, per company | Compared with the address for records |
| `inbound_mail` | Legal documents received: date, sender, type, urgency, who was told and when, client acknowledgement | Same-day rule and 2-working-day escalation |
| `inspection_requests` | Who asked, what, notice date, date produced | |
| `aml_status` | CDD status, risk rating, last and next review, evidence location, owner | Links to Ake's AML records; doesn't redo ID checks |
| `authority_links` | Whether the company is linked to Ake's Companies Office organisation account | Blocks filing if not linked |
| `audit_log` | Every create, change, approval and filing: who, when, before and after | Append-only; nothing is hard-deleted |
| `templates` | Ake's own resolutions and letters with merge fields | Section 8 |

---

## 6. Architecture (recommendation)

- **Code:** one GitHub repository, built with Claude Code. Tests run on every change.
- **Database:** Azure Database for PostgreSQL, with daily backups and point-in-time restore. **Assumption to confirm with Orijhan:** hosted in Azure's New Zealand region, to fit P0026 and Māori data sovereignty.
- **App:** a small internal web app on Azure, behind Microsoft 365 sign-in (the same Entra tenant as the connector gateway). No public access.
- **Companies Register API:** called from n8n in Ake Restricted, as now. n8n keeps the scheduled jobs: weekly register sync, monthly due list, reminders and escalations. The app is the system of record; n8n holds no statutory data beyond run state.
- **Filing:** the app records the approval, then calls the n8n filing workflow, which is the only thing holding the production key. No approval record, no filing.
- **Documents:** generated documents go to the company's FYI statutory folder; the app stores the link. Signing uses Ake's existing e-sign tool (to confirm which: FuseSign was used through CAS 360).
- **Secrets:** never in code or chat. Azure Key Vault for the app; the n8n credential for the API.
- **Claude connector (later):** read-only tools so staff can ask "what's due this month" from Claude, through the existing gateway.

---

## 7. Workflows

**7.1 Annual return (monthly)**
1. On the 1st, list companies due this month (tool) and reconcile against the Companies Office reminder email.
2. Sync register details; build the confirmation pack: current details, annual resolutions (s 120 resolution in place of a meeting, fair-value remuneration certificate, solvency certificate if dividends), cover letter and questionnaire.
3. Send to the client for e-signing; status tracked per company.
4. Client manager records any changes needed. Changes are filed first.
5. Named approver approves that return.
6. File through the API; log the MBIE reference and fee; save signed documents and filing note to FYI; on-charge through Ignition.
7. Anything unfiled by the 20th of the month escalates to the client manager and a director.

**7.2 Register sync (weekly):** compare each company's register details with Ake's records; show Passed or Mismatch by section; open an event for unexplained changes.

**7.3 Legal document received at 88 The Strand:** admin logs it the same day, scans to FYI, tells the client and client manager. Statutory demands and court papers alert a director at once. No acknowledgement in 2 working days: escalate.

**7.4 New registered office client:** engagement and Ignition service → confirm CDD is current (Ori; AML compliance officer signs off) → directors' resolution to change registered office → file the address change → record where each class of record is held → collect existing registers and minutes into FYI → welcome letter.

**7.5 Change events (phase 2):** director change 20 working days; share issue and constitution 10 working days; copy of resolution to non-signing shareholders 5 working days. The tool opens the deadline when the event date is entered and prompts interests-register entries.

**7.6 Leaving the service:** unpaid fees or lapsed CDD trigger a review; Ake resigns as registered office by notice. Policy wording is a director decision.

---

## 8. Templates

Sources saved (reference only): 35 CCH forms and 34 CCH letters in OneDrive > Desktop > Claude > CCH extracts > Company administration forms and letters; KREA's cover letter and questionnaire; Ake's Company Administration SOP.

**Core set to write as Ake's own (MVP):** resolution not to hold an annual meeting · shareholders' resolution in place of a meeting · fair-value certificate for directors' remuneration · dividend resolution with solvency certificate · change of registered office resolution · director consent and resignation · annual return cover letter and questionnaire · annual returns fee letter · registered office welcome letter · legal-document notification email.

**Recommendation:** write them from the Act and Ake's SOP, then have a lawyer review the core set once. The CCH files are licensed content: use them while subscribed, but the tool's templates should be Ake's.

---

## 9. Interim process until the MVP is live

1. **Tracker:** use the April 2026 Companies Office extract (Office Drive, same folder) as the working list, with the KREA 12-step checklist statuses. Ori owns it.
2. **Filing:** on the Companies Office website with the shared login, after the client confirms. Save the confirmation and receipt to FYI.
3. **Check the 11 unverified companies** (section 2) on the register.
4. **Mail:** start a simple inbound legal-documents log now (a shared spreadsheet is enough) for the 19 companies already on Ake's address.
5. **Deactivated companies in CAS 360:** decide whether any hold registers Ake needs. If so, ask BGL for read access or an export.

---

## 10. P0026 check

| Point | Position |
|---|---|
| Personal information | Directors' and shareholders' addresses, dates of birth, ID status. Restricted by role; kept out of logs, Teams and dashboards |
| Māori data | Company data for Māori-owned companies and iwi entities sits in the tool. NZ hosting, Ake-only access, no AI training use. Raise at the AI hui with the tikanga brief |
| AI use | Claude Code builds the tool. Client data is not sent to an AI model in normal use; document drafting uses templates and merge fields. Any later AI feature needs its own approval |
| Statutory filing and money | Named approval per filing; two-director sign-off before production (decision 8) |
| New data flow | Companies Register ↔ n8n ↔ Azure app ↔ FYI and Ignition. Add to the AI Build Board when the build starts |

**Director-level questions (separate from the build):** shared login terms (section 1); registered office policy and fee; resignation rule; whether Ake's AML programme document names registered office services.

---

## 11. Build plan (for Claude Code)

| Stage | Build | Test | Gate |
|---|---|---|---|
| 1 | Repository, database schema, sign-in, audit log, company list | Made-up companies | Matt reviews |
| 2 | Register sync and mismatch view | MBIE sandbox | |
| 3 | Annual return cycle, approval, filing | Sandbox test company; one deliberate error | Directors approve the pilot (P0026) |
| 4 | Registered office: records location, inbound mail, inspection log, AML status | Made-up data | |
| 5 | Import: 17 companies from the CAS 360 export, then the rest from the Companies Office extract and the register | Five real companies first, then all | Two directors sign off |
| 6 | Production pilot: 2–3 companies' annual returns | Live | Second approval at the hui |
| 7 | Roll out; registered office offer goes to clients | | Service standard in place |

**What to give Claude Code:** this doc, the requirements doc, the filing design, the sandbox details in `claude/business-register-nzbn-setup.md`. Matt pastes secrets himself. Decisions, reviews and Build Board updates come back to this Project.

---

## 12. Facts, assumptions, recommendations

- **Facts:** decisions in section 1 (Matt, 11 Dec); what was exported (section 2); six returns confirmed filed on the register; CAS 360 statuses as exported.
- **Assumptions:** Azure New Zealand hosting is available and acceptable; the shared login is permitted and can be used for API sign-in; FuseSign (or another e-sign tool) stays available outside CAS 360; FYI can take links and documents from the app; the 11 unverified returns were filed outside CAS 360.
- **Recommendations:** architecture (section 6), phases (section 3), interim process (section 9), own templates with one legal review, gating the registered office offer on a working service.
