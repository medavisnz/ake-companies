# CAS 360 scan – what it does for Companies Office work, and what Ake could build

> **Repository copy.** Client and staff names have been removed from this copy. The full version is in Ake's Claude Project.

**Date:** 11 December 2026 · **By:** Claude, for Matt Davis · **Status:** Reference (read-only scan; nothing changed in CAS 360)

Purpose: understand what's possible, not copy it. Read alongside `claude/companies-filing-design-v0.1.md` and `claude/business-register-nzbn-setup.md`.

## 1. How CAS 360 is structured (facts seen 11 Dec 2026)

**Left menu:** Company · Trust · Contacts · Returns · Multiple · Freeform · Documents · Messages · Reports · Settings.

**Company list** – 17 current companies (51 deactivated). Columns: name, company no., jurisdiction, label, alert icons, annual return month, notes. Alert filters: Annual Return alert (15), AML/CDD compliance alert (0), Health Check alert (14). Tabs: Company Selection, Company Registrations, Search Registers.

**Company record** – tabs: General Details · Name Registrations · Addresses · Officers · Shareholders · Company Info · Relationships · Documents · Compliance.
- Each section is compared with the Companies Register and marked **Passed** or **Mismatch** (the "Health Check").
- "Authorised Account": the company is linked to one person's Companies Office login, with a Refresh button that pulls register data.
- Officers: position, status, meeting role, appointed/ceased, "Request ID Verification", "Prepare Form".
- Shareholders: share classes, a transaction ledger (balance, transfer, issue), pie chart, dividends, and a warning when CAS 360's share ledger and the register disagree.
- Company Info: client flag, ANZSIC business activity, tax numbers, trading names.
- Relationships: prescribed interests (e.g. for related-party/interest registers).
- Compliance: AML/CFT CDD checklist with next review date and evidence upload.

**Returns (annual returns, NZ)** – filter by return month; counts of due/upcoming; "Comparison Report" Passed/Failed per company; bulk "Prepare Documents" and "Lodge Annual Returns".

**Documents** – a register of every document: due date, penalty, trace number, number of changes, status (Prepared → Sent to client via FuseSign/Adobe Sign → Signed by client → Lodged / Manually filed / Lodgement rejected / Voided). Filters for overdue, due within 7/14 days, to be lodged, awaiting signature.

**Multiple** – one change applied across many companies (e.g. an address change). **Freeform** – custom document templates.

**Reports** – annual return listing, companies listing, company debt, outstanding documents, registrable controllers, succession directors; statutory registers (members, officers, director interests, charges, prescribed interests etc.); AML reports (compliance status, ID verification, identity expiry).

**Settings** – lodgement agents (linked Companies Office logins, with revoke), document/email/SMS templates, e-signing set-up, automated reminders.

## 2. Things the scan surfaced (to verify, not conclusions)

- **Annual return documents sent for signing but not lodged in CAS 360:** five companies showed as sent for e-signing with no lodgement, and one as prepared. These may have been filed outside CAS 360.
- CAS 360 covers 17 companies. Ake's client cache flags at least 14 for the Companies Office return service, and the weekly NZBN check covers 54 entities, so CAS 360 is not the complete list.
- Lodgement depends on one staff member's Companies Office authorisation (key-person risk).

## 3. Capability map – CAS 360 vs what Ake can do with its own APIs

| Capability | CAS 360 | Ake today / possible | API needed |
|---|---|---|---|
| Company list, return months | Yes | Client cache + NZBN weekly check (live) | NZBN (have) |
| Register comparison / health check | Yes (Passed/Mismatch) | Weekly change check detects changes; a "compare to our records" view is a small step | NZBN (have) |
| Annual return preparation and lodgement | Yes, bulk | Designed (filing design v0.1), sandbox connected | Companies Register 3-legged OAuth (sandbox working; production pending) |
| Director/shareholder/address changes | Yes, with forms | Possible later via the same API | Companies Register OAuth |
| Share ledger and statutory registers | Yes, full set | Not built; would need Ake's own data store | Our own database |
| E-signing workflow | FuseSign / Adobe Sign | Ake already has e-sign options (check P0026) | E-sign provider API |
| Document tracking with penalty/due dates | Yes | Build Board/FYI could track; a simple tracker is easy | n/a |
| AML/CDD tracking and ID verification | Yes | Separate question – likely stays elsewhere | ID provider |
| Trusts module, registers | Yes | Out of scope | – |
| Name reservations, incorporations | Yes | Possible later | Companies Register OAuth |

## 4. Recommendation

- **Build the narrow part ourselves; don't rebuild CAS 360.** The valuable, automatable parts for Ake are: knowing what's due, checking the register against our records, preparing and lodging annual returns with an approval step, and change alerts. Those sit on APIs Ake already has.
- **Statutory registers, share ledgers, AML/ID verification and trusts are where CAS 360 earns its fee.** Rebuilding those means owning legal records – high maintenance and liability for modest saving. Decide whether Ake still needs them before deciding to exit CAS 360.
- **Claude Code fits if the scope becomes an app** (a "Ake Companies" page with a database, approvals and audit trail). For the annual-return pilot alone, n8n plus the filing design is enough. Suggested order: (1) verify the unlodged returns now; (2) sandbox filing in n8n per the design; (3) only then brief Claude Code for a small front end, using sections 1 and 3 as the feature list.
- **Commercial check first:** get CAS 360's annual cost and how much of it is registers/AML vs annual returns. That decides whether a build saves money or just adds a second system.

## Facts, assumptions, recommendations

- **Facts:** sections 1 and 2, as seen in CAS 360 on 11 Dec 2026.
- **Assumptions:** that unlodged CAS 360 documents may have been filed by other means; that the Companies Register API supports the change types listed (confirmed for annual returns in design v0.1; others to confirm with MBIE docs).
- **Recommendations:** section 4.
