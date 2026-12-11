# Build stages

From section 11 of the design doc, split by who does what. **Claude Code builds the app. The Companies Register connection and filing workflow are built separately in Ake's n8n** and join up at the points marked below.

| Stage | Claude Code builds | Joined up with n8n work | Data used | Gate before the next stage |
|---|---|---|---|---|
| **1. Foundation** | Project set-up, database structure, sign-in and roles, audit log, company list and company page | None | Made-up companies | Matt reviews |
| **2. Register sync** | Ingestion endpoint, snapshot store, Passed/Mismatch view by section, change events | n8n posts register snapshots from MBIE's sandbox | Fixture files, then sandbox | Matt reviews |
| **3. Annual returns** | Due list, confirmation pack status, named approval, filing record, escalation rules. The filing call itself is a stub that n8n replaces | n8n filing workflow, sandbox only | Sandbox test company | Directors approve the pilot |
| **4. Registered office** | Records location per company, inbound legal documents log with same-day and 2-working-day rules, inspection request log, AML status and counts | Alerts sent by n8n | Made-up data | Matt reviews |
| **5. Import** | Import tools for the CAS 360 export and the Companies Office extract, with a dry-run report | Register data for the full list | Five real companies, then all | Azure hosting confirmed; two directors sign off |
| **6. Pilot** | Fixes only | Production filing for 2–3 companies | Live | Second approval |
| **7. Roll-out** | Templates and document generation, change events with deadlines | | Live | |

## Stage 1 – what "done" means

1. **Runs with one command** on a laptop with Docker installed, and the README explains how in plain English.
2. **Sign-in works** with seeded development users, one per role. Entra ID sign-in is wired up behind configuration, with the settings it needs listed in `.env.example` and a short note on what Orijhan must set up in Azure. It doesn't have to be connected yet.
3. **Company list:** name, company number, NZBN, status, office (Whakatāne or KREA), client manager, roles A/B/C, annual return month, next return due. Search, filter by month, office, role and client manager, and sort.
4. **Company page:** details, roles with start and end dates, officers, shareholdings, addresses (registered office, address for service, address for records, each flagged if it's Ake's address), and the company's audit history.
5. **Create and edit** for the above, by the roles allowed to.
6. **Audit log:** every change recorded with who, when, before and after. A screen to view and filter it. No way to change or remove entries.
7. **No hard deletes** anywhere. Ending or archiving asks for a date and a reason.
8. **Permissions:** each role sees and does only what the roles table allows. Restricted personal fields are hidden from other roles and absent from logs. Tests prove both.
9. **Seed command** that loads about 20 made-up companies covering every mix of roles A, B and C, both offices, and return months February to November only. December and January are allowed in the data but flagged for checking.
10. **Database structure** for the full data model in design section 5 is created now, even where stage 1 has no screen for a table, so later stages don't need a rebuild. Where a table's detail is uncertain, keep it minimal and note it.
11. **Tests pass** in GitHub Actions. Linting is clean.
12. **No secrets and no real data** in the repository.

## Stage 1 – what to hand back

- A summary of what was built, in plain English.
- How Matt can see it running, step by step.
- Anything stubbed, skipped or uncertain.
- Questions that need an answer before stage 2.
- What Orijhan needs to do for Entra ID sign-in.

Then stop and wait.
