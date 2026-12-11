# Ake Companies – requirements and build brief (replacing CAS 360)

> **Repository copy.** Client and staff names have been removed from this copy. The full version is in Ake's Claude Project.

**Version:** v0.1 draft · **Date:** 11 December 2026 · **By:** Claude, for Matt Davis
**Status:** requirements only. Nothing built. Builds on `claude/cas360-companies-office-scan.md` and `claude/companies-filing-design-v0.1.md`.

---

## 1. Decision

**Matt, 11 Dec 2026:** Ake will build its own company secretarial tool instead of using CAS 360, using the Companies Register API Ake now has. The tool must also meet Ake's obligations as **registered office provider**, not just annual return filing.

That widens the scope from the scan's recommendation: statutory records and registers are now in scope.

---

## 2. Ake's three roles for a client company

Each needs different features, so the tool records which roles apply to each company.

| Role | What it means | Main obligations |
|---|---|---|
| **A. Registered office** (and often address for service and address for records) | Ake's address is on the register; company records are kept at Ake or available there | Hold and produce statutory records; receive and pass on legal documents; AML/CFT for a captured activity |
| **B. Filing agent** | Ake files annual returns and changes through its Companies Office organisation account | Correct, approved, logged filings; authority to act |
| **C. Company secretarial / records keeper** | Ake prepares minutes, resolutions, registers, share transfers | Accurate registers; documents signed and kept |

A company can be in B only (we file the return, records are held by the client). Role A is the one that carries the most risk.

---

## 3. Statutory requirements the tool must meet

### 3.1 Records kept at the registered office (Companies Act 1993, s 189)

**Facts** (Companies Office guidance and s 189 as summarised by secondary sources; the exact wording of s 189 should be checked before the build is signed off):

| Record | Retention |
|---|---|
| Constitution (if any) | Current |
| Minutes and resolutions of shareholders | 7 years |
| Minutes of board and committee meetings, and directors' resolutions | 7 years |
| Certificates given by directors | 7 years |
| Written communications to shareholders (including emails) | 7 years |
| Interests register | Current, with history |
| Financial statements (and group statements) | 7 years |
| Accounting records (s 194) | Current plus 7 completed years |
| Share register (s 87) | Current shareholders and those of the last 10 years (per Lane Neave; verify) |

- Records can be kept at another place if the Registrar is notified (the **address for records**). Many of Ake's clients will keep accounting records in Xero, not at Ake. The tool must show, per company, **where each class of record is held** and whether that matches the address for records on the register.
- **Penalties (fact, per Lane Neave):** directors liable to a fine of up to $10,000 if records aren't kept at the registered office or notified address; falsifying records up to $200,000 and/or five years in prison. So records the tool holds must be **tamper-evident** (versioned, audit trail, no silent edits or deletes).

### 3.2 Inspection

- **Public (s 215):** constitution, share register, directors' names and addresses, registered office details, on notice.
- **Shareholders (s 216):** minutes and resolutions, shareholder communications, director certificates, interests register, on notice.
- **Directors (s 191):** all records, free.
- The tool needs an **inspection request log** (who asked, which records, notice date, date produced) and a one-click export of the requested records. Notice periods and fees to be confirmed from the Act and regulations before build.

### 3.3 Legal documents served at the registered office

Not a records rule, but the main practical risk of being a registered office: statutory demands, court and liquidation papers, IRD and Companies Office notices arrive at Ake.

- **Inbound mail register:** every document received for a client company is logged the same day (date received, sender, type, urgency), scanned to the company's file, and the client is told the same day with read confirmation. Statutory demands have short deadlines, so these get a high-priority alert to the client manager and a director.
- Unanswered notices escalate after 2 working days (**recommendation**; set the rule in the policy).

### 3.4 Keeping the register up to date

- Director changes: notify the Registrar within 20 working days (fact, Companies Office). Track change date vs filing date.
- Registered office, address for service, address for records changes: the tool prepares and files them, and records the board resolution or notice behind each.
- **Annual return** each year in the company's filing month (already designed in the filing design v0.1).
- **Register check:** compare Ake's records with the Companies Register weekly (the NZBN weekly check already does part of this) and flag mismatches – the CAS 360 "Passed/Mismatch" idea, built on our own data.

### 3.5 Directors' addresses (new from 18 Nov 2026)

- **Fact:** the Companies (Address Information) Amendment Act 2025 came into force on 18 November 2026. Directors at risk of harm can apply to replace their home address on the public register with an alternative address.
- Some clients may ask to use Ake's address. The tool records which directors use an Ake address, the basis, and the date – and treats residential addresses as restricted data (not shown in lists, not in logs).
- **Director question:** will Ake offer its address for directors, and on what terms? (Section 8.)

### 3.6 AML/CFT – registered office is a captured activity

- **Fact:** under the AML/CFT Act, providing a registered office, business, correspondence or administrative address for a company is a captured activity for accountants, unless it is only ancillary to a service that isn't captured. DIA's Registered Office Fact Sheet (Sept 2018) covers this.
- **Fact:** the annual AML/CFT report asks for the number of entities a reporting entity provides registered office or address services to.
- So for every role-A company the tool must hold: CDD status, date completed, verification evidence location, beneficial owners, risk rating, next review date, and ongoing monitoring notes. It must produce the count for the annual AML report and a list of overdue CDD reviews.
- **Assumption:** Ake is already enrolled as a reporting entity and its AML/CFT programme covers registered office services. Confirm with whoever holds the programme – this is a director-level check, not a build item.
- ID verification itself (document checks, electronic ID) stays with Ake's existing AML process or provider; the tool links to the result rather than re-doing it.

---

## 4. Features

### MVP (replaces what Ake actually uses in CAS 360)

1. **Company list** – every company Ake acts for, roles A/B/C, client manager, annual return month, status, alerts.
2. **Register sync** – pull company, addresses, directors, shareholdings from the Companies Register API; show mismatches against Ake's records.
3. **Annual returns** – due list, review pack, client confirmation, named approval, file by API, log, FYI note, Ignition on-charge (per filing design v0.1).
4. **Registered office obligations** – records location per class, inbound mail register with alerts, inspection request log.
5. **AML for role-A companies** – CDD fields, review dates, annual report count.
6. **Audit log** – every change and filing, who and when; nothing deleted.

### Phase 2

7. Director and shareholder changes, address changes by API (consents and resolutions attached).
8. Statutory registers: share register with transfer ledger, interests register, director certificates; generated registers as PDF.
9. Document generation: minutes, resolutions, consents from Ake templates, sent for e-signature.

### Later / maybe

10. Incorporations and name reservations.
11. Client portal view (client sees their own registers and documents).
12. Trusts – out of scope unless a separate decision is made.

---

## 5. Data – what comes from where

| Data | Source of truth |
|---|---|
| Company details, addresses, directors, shareholdings as registered | Companies Register (API, read) |
| Annual return filing, changes | Companies Register (API, write – needs OAuth and authority) |
| NZBN, trading names, GST number | NZBN API (have) |
| Which companies Ake acts for, roles, client manager | Ake tool (seeded from client cache / Ignition services) |
| Share ledger history, interests register, minutes, resolutions, certificates | Ake tool + documents in FYI or SharePoint |
| Inbound mail, inspection requests | Ake tool |
| AML CDD status | Ake tool, linked to AML evidence store |

**Personal information:** directors' and shareholders' residential addresses, dates of birth and ID details are the sensitive items. Keep them out of logs, Teams and dashboards; restrict who can see them.

---

## 6. Architecture (recommendation)

- **Build with Claude Code in a GitHub repo**, consistent with the Xero client services recommendation, so the code, tests and change history live in one place.
- **Statutory records need a durable, backed-up store with an audit trail.** n8n data tables are fine for workflow state but not as the system of record for statutory registers. Options for Orijhan and Matt to choose: a managed database (e.g. Azure, which Ake already uses for the connector gateway) or a SharePoint list/library with the "Ake - Retain" retention labels. Documents (signed minutes, resolutions, mail scans) go to FYI or SharePoint with retention.
- **n8n** keeps doing the scheduled jobs (weekly register check, monthly annual return list, alerts) and calls the Companies Register API, as now.
- **Front end:** a simple internal web page staff sign in to with Microsoft 365 (the gateway pattern already proven).
- Build in the sandbox/test register first; production only after the filing pilot approval.

---

## 7. Moving off CAS 360

1. **Before cancelling:** export everything – company details, share registers and transfer history, interests registers, document register, signed documents, AML records. CAS 360 is currently the only copy of some of this.
2. Check the five returns sent but not lodged (dashboard action) so nothing is left half-done.
3. Run both systems through one full annual return cycle (one filing month) before switching off.
4. Move lodgement authority from the individual CAS 360 agent login to Ake's Companies Office organisation account.
5. Check CAS 360's notice period and renewal date so the switch lines up.

---

## 8. Director decisions

1. **Registered office policy:** which clients may use Ake's address, the fee, the service standard for passing on legal documents, and when Ake will resign as registered office (e.g. unpaid fees, CDD not completed).
2. **Directors' alternative addresses:** will Ake offer its address under the new law?
3. **AML:** confirm the AML/CFT programme covers registered office services and who owns CDD reviews for these companies.
4. **System of record:** where statutory registers live (section 6).
5. **P0026:** the tool holds client personal information and files statutory documents – same two-director sign-off as the filing paper.
6. **CAS 360 exit date** and who runs the export.

---

## 8A. The service offer (profit improvement)

**Source (11 Dec):** the closest material found is an external adviser's fee suggestions (Nov 2026):

- Act as registered office for about **$495** a year. Position it as cutting directors' risk if MBIE audits or directors or shareholders fall out (records not kept → fines up to $10,000).
- Offer the same for **trusts**: trustees reduce liability if beneficiaries challenge incomplete records.
- Fold Companies Office and record-keeping into an overall **risk review** service. A solicitor still does shareholder current account security.
- Also from the same list: an onboarding fee (~$395 per entity) and a tax agency fee (~$75 per IRD number per year).

**Suggested structure (recommendation – prices to be set by directors):**

| Tier | What's included | Roles (s 2) |
|---|---|---|
| **Annual return only** | Due-date tracking, register check, annual return filed after client confirms | B |
| **Registered office** | Above, plus Ake's address as registered office and address for service, legal documents passed on same day, statutory records held at Ake, inspection requests handled, register kept up to date | A + B |
| **Company secretarial** | Above, plus share register, interests register, minutes and resolutions, director and shareholder changes | A + B + C |
| **Trust records** (separate) | Trust deed and variations, trustee resolutions, beneficiary and trustee registers, kept and reviewed yearly | Trust equivalent |

**Challenges before rolling it out:**
- **Being registered office is an AML/CFT captured activity.** Every company moved onto the service needs CDD and ongoing monitoring, so the price must cover that work, not just the address.
- **The service has to be real before it's sold.** The mail register, records storage and inspection process (section 3) should be working first, or the $495 buys liability, not risk reduction.
- **Size of the opportunity (facts):**
  - Ake's Companies Office organisation account extract (Office Drive > Admin & IT > Softwares > Companies Office, April 2026) lists about 70 companies Ake holds authority for. **19 use Ake's 88 The Strand address.** Five of those 19 are Ake's own or related companies.
  - Of the rest, about 15 belong to one group that uses its own office (not a target). Most of the remaining ~35 use a director's home address or another office.
  - The weekly NZBN check (client cache subset) shows 4 of 45 on Ake's address, so the cache doesn't yet hold the full company list.
  - Illustration only: if half of the ~35 took the registered office tier at $495, about $8,700 a year before AML and admin time.
  - The 2021 round (letters and a tracker spreadsheet) asked each company whether Ake should be the registered office, and tracked "Us / Them / linked at Companies Office / updated". Reuse that letter-and-tracker approach for the rollout.
- **Selling point:** companies using a director's home address publish that address on the public register. Using Ake's address avoids that for the registered office (directors' own residential addresses are a separate matter under the 18 Nov 2026 law).
- Engagement letter and Ignition service wording will need updating for each tier.

## 9. Plan

| Step | What | Who |
|---|---|---|
| 1 | Matt reviews this doc; directors take decisions 1–6 (can go with the filing paper to the AI hui) | Matt, directors |
| 2 | Confirm s 189/215/216 details and notice periods against the current Act | Matt or Claude |
| 3 | Get CAS 360 costs, notice period, export options | Ori or Orijhan |
| 4 | Claude Code builds MVP items 1, 2, 6 against the test register | Matt with Claude Code |
| 5 | Add items 3–5; one sandbox annual return cycle | Matt with Claude Code |
| 6 | Production pilot (2–3 companies), parallel with CAS 360 | Ops + approver |
| 7 | Export CAS 360, switch off | Ori |

---

## 10. Claude Code brief

Superseded. Use `CLAUDE.md` and `docs/build-stages.md` in this repository. In particular, this repository does not call the Companies Register API; that connection is built separately in n8n.

---

## 11A. Gap check against existing material (11 Dec 2026)

**What was searched:** Ake's mailbox and SharePoint/OneDrive for earlier Companies Office compliance material.

**Material found and used:**
- **Ake SOP — Company Administration** (Matt's OneDrive, 10 Oct 2026, built from CCH Practical Tools Hub ¶47-000 onwards). The most complete source. It already defines the statutory folder in FYI, the records table, formation, the annual cycle, change events with deadlines, distributions, LTC/QC and ceasing companies.
- **Companies Office extract, April/May 2026** (Office Drive): every company linked to Ake's organisation account, with filing month and registered office. Confirms Ake **already has a production organisation account with authority for about 70 companies** – this answers an open question in the filing design.
- **KREA annual return process** (KREA site, "Companies Office Annual Returns 2025.xlsx"): 12-step checklist with statuses, cover letter, questionnaire, prior-year signed resolutions and solvency certificate merged and e-signed, manager lodges, client confirmation, invoice.
- **2021 registered office round** (letters and tracker).
- An external adviser's fee ideas (Nov 2026), section 8A.

**Gaps in this design, now added to scope:**

| # | Gap | Where it comes from | Phase |
|---|---|---|---|
| 1 | **Annual resolutions travel with the return**: directors' resolution not to hold an annual meeting and shareholders' written resolution in lieu (s 120), remuneration fair-value certificates, solvency certificate for dividends. Generate them with the year-end accounts. | SOP annual cycle; KREA steps 4–5 | MVP (documents), with annual return |
| 2 | **Monthly reconciliation** of Ake's returns-due list against the Companies Office reminder email | SOP step 1 | MVP |
| 3 | **Client questionnaire / confirmation pack** before filing (KREA's cover letter + questionnaire), sent for e-sign, with a status per company | KREA checklist | MVP |
| 4 | **Change events with statutory deadlines**: directors 20 working days; constitution and share issues 10 working days; copy to non-signing shareholders 5 working days; name reservation used within 20 working days | SOP changes table | Phase 2 |
| 5 | **Formation workflow**: AML first, name check (IPONZ) and reservation, incorporation, director consents, IRD/GST/agent registration, statutory folder and registers opened | SOP formation | Phase 2 |
| 6 | **Ceasing companies**: s 318 removal, IRD no-objection (IR315A), PPSR check, bona vacantia warning, amalgamation, solvent liquidation; insolvent → referral | SOP ceasing | Phase 2 |
| 7 | **LTC/QC watch**: flag share transfers and ownership changes that could revoke LTC status | SOP LTC section | Phase 2 (alert from register sync) |
| 8 | **Interests register prompts** at share transfers, director appointments, remuneration and major transactions | SOP | Phase 2 |
| 9 | **Annual company administration review**: statutory folder vs records table vs Companies Office extract, plus PPSR search | SOP | MVP (checklist), automate later |
| 10 | **Authority linking**: tracking which companies are linked to Ake's organisation account, and the "please remove" list | 2021 tracker; April 2026 extract | MVP |
| 11 | **KREA (Pukekohe) companies** run a separate process and folder set; the tool must cover both offices | KREA site | MVP |
| 12 | **Where documents live**: the SOP chose a statutory folder per company in FYI. Keep FYI as the document store; the tool holds the structured registers and links to FYI. Supersedes the SharePoint suggestion in section 6 for documents. | SOP | Decision 4 |
| 13 | **Resolution and letter templates**: CCH's forms and letters were not extracted before the subscription ends. Ake needs its own templates (KREA's cover letter and questionnaire are a starting point). | SOP "items to confirm" | Before MVP documents |

**Already covered by this design:** registered office obligations (records location, inspection, legal documents served), AML for role A, the address law, register sync and mismatch alerts, API filing with approval and audit log.

## 11. Facts, assumptions, recommendations

- **Facts:** s 189 record list and 7-year retention (Companies Office guidance); inspection sections; penalties (Lane Neave summary); address law commenced 18 Nov 2026; registered office is an AML/CFT captured activity and is counted in the annual report; CAS 360 features (scan, 11 Dec).
- **Assumptions:** Ake is an AML reporting entity covering this service; the API supports the change types in phase 2; share register retention of 10 years (verify); CAS 360 data can be exported.
- **Recommendations:** roles A/B/C model, MVP scope, inbound mail register, separate durable record store, parallel run before exit.
