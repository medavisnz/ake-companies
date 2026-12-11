# Ake Companies

Ake Chartered Accountants' internal company secretarial tool. Private repository.

**Status:** stages 1 (foundation), 2 (register sync) and 3 (annual returns) are built. It runs on a laptop with made-up companies. The app never calls the Companies Register: it receives register snapshots that n8n posts to it. Nothing here files anything, pays a fee or holds real data: returns are filed by hand on the Companies Office website and recorded here.

- **Rules and background for anyone working on this:** `CLAUDE.md`
- **Design:** `docs/`
- **Stages and what "done" means:** `docs/build-stages.md`
- **Microsoft 365 sign-in set-up (for Orijhan):** `docs/entra-id-setup.md`

## See it running on a Windows laptop

You need two free programs. Both are one-off installs.

### One-off set-up

1. **Install Git for Windows** from <https://git-scm.com/download/win>. Accept the defaults.
2. **Install Docker Desktop** from <https://www.docker.com/products/docker-desktop/>. You need admin rights.
   - Accept the defaults (it uses "WSL 2"). If it asks to install or update WSL, say yes.
   - Restart the laptop when asked.
   - Open **Docker Desktop** from the Start menu and wait until the bottom-left corner says **Engine running**. You can skip signing in.
3. **Get the code.** Open **PowerShell** (Start menu → type `powershell`) and paste:

   ```powershell
   git clone https://github.com/medavisnz/ake-companies C:\code\ake-companies
   ```

   Keep the folder outside OneDrive and Office Drive. Syncing tools interfere with it.

### Every time

1. Make sure Docker Desktop is open and says **Engine running**.
2. In PowerShell:

   ```powershell
   cd C:\code\ake-companies
   docker compose up --build
   ```

   The first run takes a few minutes while it downloads what it needs. Later runs take seconds. It is ready when you see a line containing `Listening at: http://0.0.0.0:8000`.
3. Open <http://localhost:8000> in your browser.
4. Under **Development sign-in**, click a test user. There is one for each role, plus one with no role:

   | Test user | What to try |
   |---|---|
   | Test Administrator | Everything, including **Users and roles** |
   | Test Company Secretarial | Add and edit companies, people, shareholdings |
   | Test Client Manager (Whakatāne / KREA) | Sees the whole list, opens only their own companies |
   | Test Approver | Can look, can't edit. Approves annual returns that someone else prepared |
   | Test AML Officer | Can look, including restricted personal information |
   | Test Read-only | The company list only |
   | Test No Role Yet | Sees a "waiting for access" page and nothing else |

   To switch user, click **Sign out** (top right).
5. **To stop:** click the PowerShell window and press `Ctrl` + `C`. Your test changes are kept for next time.

### Useful commands

| To do this | Paste this in PowerShell (in `C:\code\ake-companies`) |
|---|---|
| Get the latest version of the code | `git pull` then `docker compose up --build` |
| Wipe the test data and start fresh | `docker compose down -v` then `docker compose up --build` |
| Run the automated tests | `docker compose run --rm web sh -c "pip install -q -r requirements-dev.txt && python -m ruff check . && python -m pytest -p no:cacheprovider"` |

### If something goes wrong

- **"docker is not recognized"** – Docker Desktop isn't installed, or PowerShell was opened before it was. Close PowerShell and open it again.
- **"cannot connect to the Docker daemon" / "pipe ... not found"** – Docker Desktop isn't running. Open it and wait for **Engine running**.
- **"port is already allocated"** – something else is using port 8000. Close the other copy (another PowerShell window running the app), or restart the laptop.
- **The page won't load** – wait for the `Listening at` line, then refresh.

## What's in the box (stage 1)

- **Company list** with search, filters (return month, office, role, client manager, status, overdue) and sorting on every column.
- **Company page:** details, roles A/B/C with dates, addresses (flagged when they are Ake's address), officers, shareholdings with a share ledger, the history of the annual return month, and the company's audit history.
- **Create and edit** for the Administrator and Company secretarial roles. Nothing can be deleted. Ending or archiving asks for a date and a reason.
- **Audit log:** every change with who, when, before and after, and a screen to filter it. Entries can't be changed or removed, including by administrators, and the database itself enforces that.
- **Roles and permissions** checked on the server and covered by tests. Roles are given inside the app by an Administrator.
- **Restricted personal information** (date of birth, residential address, identity details) shown only to the Administrator, Company secretarial and AML compliance officer roles, and kept out of the audit log. The audit log says which restricted field changed, without the values. The values' history is kept separately, is append-only, and is visible only to those three roles.
- **The full database structure** from section 5 of the design, including tables for later stages.

## Register check (stage 2)

Ake's register check in n8n posts one **snapshot** per company to this app. The app stores every snapshot and compares the latest one with Ake's own record.

- **Register check** (top menu): unmatched snapshots, companies with a mismatch, open events, and companies never checked.
- **Each company's page** has a Register check card. Open it for the side-by-side view: Company details, Addresses, Directors, Shareholdings and Annual return, each shown as **Passed**, **Mismatch**, **Partly checked** or **Not yet available**. The register check doesn't yet supply director names, shareholders or the other two addresses, so those parts say "Not yet available" rather than Passed.
- **On a mismatch**, an Administrator or Company secretarial user can:
  - **Accept the register's value** – one field at a time, with a reason, recorded in the audit log. Offered only for name, company number, status, incorporation date and annual return month. Never for shares (use a share ledger entry), addresses (end the old one and add the new one) or the director and shareholding counts.
  - **Our record is right** – opens an event to get the register corrected. The mismatch stays until a later snapshot agrees, and the event then closes itself.
- **Events** are also opened automatically when the register changes between two snapshots and Ake's record doesn't explain the change.
- **Unmatched snapshots** (no company with that NZBN) are kept. An Administrator or Company secretarial user can link one to an existing company, create a company from it, or ignore it with a reason.

### Try it

The made-up data already includes snapshots: most companies pass, four have mismatches, two snapshots are unmatched and one company has never been checked. To see a snapshot arrive the way n8n will send it, start the app, then in a second PowerShell window paste:

```powershell
cd C:\code\ake-companies
curl.exe -X POST http://localhost:8000/api/ingest/register-snapshot -H "X-Ake-Secret: development-only-not-a-secret" -H "Content-Type: application/json" --data-binary "@fixtures/register-snapshot-example.json"
```

It replies `"status": "stored"`. Open **Kōwhai Test Holdings Limited** → **Open the register check**: the example disagrees with the made-up record on purpose, so you'll see mismatches and new events. Paste the command again and it replies `"already_stored"`. Leave out the `-H "X-Ake-Secret: ..."` part and it is refused.

### For whoever builds the n8n side

- `POST /api/ingest/register-snapshot`, JSON body as in `docs/data-contract.md`, one company per request.
- Header `X-Ake-Secret` must carry the value of the app's `N8N_SHARED_SECRET` setting. Without it the reply is `401`. If the app has no secret set, every request gets `503`.
- Replies: `201` stored, `200` already stored (same NZBN and `checked_at`), `400` can't be stored (the reply says which field), `429` slow down (default limit 600 requests a minute from one address; ten wrong secrets in a minute locks that address out for the rest of the minute).
- The app logs the time, address and outcome of each call. It never logs the body or the secret.

## Annual returns (stage 3)

**Annual returns** (top menu) is the monthly due list. Every role can see it.

- Pick a month. It lists each company due that month with its roles, due date, confirmation pack status and return status.
- **CO reminder received** is a tick box per company, for reconciling the list against the Companies Office reminder emails.
- Anything not lodged by the **20th** of the month is flagged "Not filed by the 20th" (the point at which it escalates to the client manager and a director). After month end it also shows Overdue.
- **Still not lodged from earlier months** sits underneath, so nothing drops out of sight when the month rolls over.

Each return has its own page with four steps:

| Step | Who | What is recorded |
|---|---|---|
| 1. Prepare | Administrator, Company secretarial | Who prepared it; the confirmation pack's status (status only – documents come in stage 7) |
| 2. Client confirmation | Administrator, Company secretarial, or the company's own client manager | Date, method (e-sign, email, phone, in person), who recorded it, link to the document |
| 3. Named approval | **Approver role only** (pilot rule) | Who approved and when |
| 4. Lodgement | Administrator, Company secretarial | Date, reference, who lodged, fee, link to the evidence |

The rules the app enforces (each has tests):

- The approver **can't be the person who prepared** the filing.
- **No approval while the company has an unresolved register mismatch.** Saying "our record is right" doesn't clear it; the register has to agree.
- **An approval lapses if the company's details change afterwards** (name, numbers, status, return month, addresses, directors, a director's residential address, shareholdings). The filing goes back to "awaiting approval" and the audit log says why.
- **Record as lodged manually** is for a return Ake filed by hand on the Companies Office website. It needs the named approval first.
- **Record as filed outside Ake** is for a return someone else filed. It needs no Ake approval, but says who filed it.
- **A lodged filing can't be changed**, by anyone. The database itself refuses.
- **Request filing is a stub.** It refuses and says the filing connection isn't set up. On a laptop only (`FILING_SIMULATION_ENABLED=true`, which the app refuses to start with in production) it can be given a made-up result so the later steps can be tried. This app never files anything.
- The **filing fee** is a setting an Administrator changes under **Settings** (with a reason, audited). No fee is built into the code. The made-up data sets it to $12.34, which is not the real fee.

### Try it

The made-up data has three 2026 returns part-way through: one awaiting client confirmation, one awaiting approval, one approved. Open **Annual returns**, choose **August 2026**, and work from there. To see the whole cycle:

1. As **Test Company Secretarial**: open a company → **Start the … return** → set the pack to **Sent to client** → **Record client confirmation**.
2. As **Test Approver**: open the same return → **Approve this filing**.
3. As **Test Company Secretarial**: **Record as lodged manually**. Try to change it afterwards: you can't.
4. To see an approval lapse: approve a return, then edit the company's name. The return goes back to awaiting approval.

### For whoever builds the n8n filing workflow

- Results come back to `POST /api/filing-result`, protected exactly like the snapshot endpoint (`X-Ake-Secret` header, same rate limits, nothing from the body logged).
- Body: `{"filing_id": 12, "outcome": "lodged", "mbie_reference": "...", "fee": "0.00", "lodged_at": "2026-12-10T02:30:00Z"}` or `{"filing_id": 12, "outcome": "failed", "error": "..."}`.
- A result is accepted only for a filing whose filing was requested (`409` otherwise). Until the request side is connected, that can only happen in the laptop simulation.

### How "next return due" works

- A return is due by the end of the company's annual return month each year.
- No return is due in the calendar year the company was incorporated.
- Once this year's return is recorded as lodged, the next one shown is next year's.
- If a return's month has passed with no lodged return, it shows as **Overdue**. It isn't rolled forward: if an earlier year's return was never lodged, that earlier year is the one shown as Overdue, with a count of how many returns are outstanding.
- If no lodged return is on record at all, the app starts from the current year (it can't tell what was missed before).
- December and January can be entered as a return month but are flagged **Check month**.

## For developers (and Claude Code)

- **Stack:** Python 3.13, Django 5.2 (LTS), PostgreSQL 16, server-rendered templates, pytest, ruff, GitHub Actions.
- **Layout:**
  - `config/` – settings (everything from environment variables) and URLs
  - `accounts/` – users, roles, permissions (`access.py`), sign-in, Entra ID
  - `audit/` – the audit log and the helpers every save goes through (`services.py`)
  - `registry/` – the data model, screens, forms, the return-due rule, the seed command
  - `registry/migrations/0002_database_guards.py` – database triggers: no deletes, append-only tables, lodged filings frozen
  - `tests/` – permissions, audit, restricted information, guards, return dates, seed
- **Saving records:** never call `.save()` on a record from a view. Use `audit.services.save_new`, `save_changes` or `end_record` so the audit entry is written in the same transaction.
- **Permissions:** all rules are in `accounts/access.py`. Views call them; templates only use them to hide buttons.
- **Settings:** see `.env.example`. Docker Compose has safe development defaults, so no `.env` file is needed on a laptop.
- **Running without Docker:** `pip install -r requirements-dev.txt`, set the variables from `.env.example` (with `DATABASE_HOST=localhost`), then `python manage.py migrate`, `python manage.py seed_demo`, `python manage.py runserver`.

No real company or personal data belongs in this repository.
