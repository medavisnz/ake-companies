# Ake Companies

Internal company secretarial tool for **Ake Chartered Accountants** (Whakatāne and Pukekohe, New Zealand). It replaces CAS 360, which Ake stopped using on 11 December 2026. It tracks the companies Ake acts for, keeps statutory records to the standard the Companies Act 1993 requires of a registered office, and runs the annual return cycle with a named approval before anything is filed.

**Owner:** Matt Davis (Director). Matt is a Chartered Accountant, not a developer. **Status:** stage 1 (foundation) reviewed and approved. Stages 2 (register sync) and 3 (annual returns) built, waiting for Matt's review. Stage 4 has not been started. See `README.md` to run it; `docs/before-go-live.md` lists what must be done before real data goes in.

## Read these first

| File | What it gives you |
|---|---|
| `docs/ake-companies-design-v0.1.md` | Decisions, phases, roles, data model, architecture, workflows, build plan. The main document. |
| `docs/ake-companies-tool-requirements-v0.1.md` | The statutory requirements behind the design (section 3) and the service tiers. |
| `docs/companies-filing-design-v0.1.md` | How annual return filing and its controls will work. Background for stage 3. |
| `docs/cas360-companies-office-scan.md` | What CAS 360 did. Feature ideas only; don't copy it. |
| `docs/data-contract.md` | The shape of register data the app will receive. |
| `docs/build-stages.md` | What each stage includes and what "done" means. |

If the documents disagree, the design doc wins. If something is unclear or looks wrong, ask Matt rather than guessing.

## How to work with Matt

- **One stage at a time.** Build only the stage you've been asked for. When it's done, stop, summarise and wait. Don't start the next stage until Matt says so.
- **Plain English.** Explain what you did and why without assuming coding knowledge. When Matt has to do something, give the exact steps or the exact command to paste.
- **Ask before deciding** anything that changes scope, cost, where data is stored, or who can see what.
- **Say what you didn't do.** If a test fails, something is stubbed, or you couldn't check something, say so plainly in the summary.
- New Zealand English. Macrons correct (Whakatāne, Māori, Ōhope). Dates shown as dd/mm/yyyy. Time zone `Pacific/Auckland`.

## Rules that don't change

1. **No real data in this repository.** No real companies, people, addresses or documents in code, tests, fixtures, screenshots or commit messages. Use obviously made-up companies (for example "Kōwhai Test Holdings Limited").
2. **No secrets in code, commits or chat.** Read them from environment variables. Commit a `.env.example` with names only. `.env` stays out of git. If Matt needs to supply a secret, tell him which variable and where to put it; never ask him to paste it to you.
3. **Out of scope for this repository:** calling the Companies Register or NZBN APIs, building n8n workflows, and anything that files a return, pays a fee or writes to a production system. That work is done separately in Ake's n8n. This app receives register data through an ingestion endpoint (see `docs/data-contract.md`) and, later, asks n8n to file after an approval is recorded. If a task seems to need a live API call, stop and ask.
4. **Statutory records are tamper-evident.**
   - Every create, change, approval and filing writes an audit log entry: who, when, what, before and after.
   - The audit log is append-only. No update or delete path, including for administrators.
   - Nothing is hard-deleted. Records are ended or archived with a date and a reason.
   - A filing can't be edited once it's marked lodged.
   - The share ledger is append-only; corrections are new entries.
5. **Restricted personal information.** Residential addresses, dates of birth and identity details are visible only to the Administrator, Company secretarial and AML compliance officer roles. They never appear in logs, error messages, list views, exports for other roles or test output.
6. **Permissions are enforced on the server**, not just hidden in the page, and are covered by tests.
7. **Tests with every stage.** Automated tests run in GitHub Actions on each push. A stage isn't done if tests fail.

## Stack (recommended)

Chosen for a small internal records app that a non-developer owns and Claude Code maintains. If you see a strong reason to differ, say so and get Matt's agreement **before** writing code.

- **Python with Django** (current long-term-support release) and **PostgreSQL**.
- Server-rendered pages. Use Django's built-in admin for back-office screens where it's good enough; build proper pages for the screens staff use daily.
- **Docker Compose** for local running, so the whole thing starts with one command.
- **pytest** for tests, **ruff** for linting, **GitHub Actions** for CI.
- **Sign-in:** Microsoft Entra ID (single tenant, OpenID Connect) in production. For local development only, seeded test users for each role, enabled only when a development flag is set and never in production.
- **Hosting later:** Azure in New Zealand (App Service and Azure Database for PostgreSQL). Not part of stage 1. Keep configuration in environment variables so the move is simple.

## Roles

| Role | Can do |
|---|---|
| Administrator | Everything, including users and settings |
| Company secretarial | Maintain companies, prepare returns and documents, log mail and inspections, AML follow-up |
| Client manager | See their own companies, record client confirmation, approve filings (after the pilot) |
| Approver | Approve each filing (Matt or Orijhan during the pilot) |
| AML compliance officer | Sign off due diligence reviews, see the AML list and counts |
| Read-only | Company list and due dates, no restricted personal information |

## Look and feel

Clean, plain, professional. Ake brand: Ake Blue `#00AEEF`, Charcoal `#231F20`, Deep Teal `#235E73`, Navy `#1C2640`; secondary Teal `#089DAF`, Grey `#6D6E71`, Pale Blue `#E3F3F8`. Typeface Poppins, with Arial as the fallback. Don't add a logo file unless Matt supplies one.

## Words used here

- **Role A / B / C:** A = Ake is the company's registered office; B = Ake files its annual return; C = Ake keeps its registers and minutes. A company can have any mix.
- **Annual return month:** the month each year the company's annual return is due at the Companies Office.
- **CDD:** customer due diligence under New Zealand's AML/CFT Act. Being a registered office is a captured activity, so role A companies need it kept current.
- **KREA:** Ake's Pukekohe office.
- **FYI:** Ake's document management system. Signed documents live there; this app stores links to them.
- **s 189:** the Companies Act section listing the records a company must keep at its registered office.
