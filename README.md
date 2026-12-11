# Ake Companies

Ake Chartered Accountants' internal company secretarial tool. Private repository.

**Status:** stage 1 (foundation) is built. It runs on a laptop with made-up companies. Nothing here connects to the Companies Register, files anything or holds real data.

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
   | Test Approver | Can look, can't edit (approving comes in stage 3) |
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
