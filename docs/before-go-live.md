# Before go-live

Things that are fine for development but must be done before real data goes in. Each needs a named person to tick it off. Add to this list as stages are built; don't remove a line without Matt's say-so.

## Sign-in

- [ ] **Match Entra ID sign-in on the permanent account ID (`oid`), not the email address.** Today `accounts/entra.py` matches a person to their account by email. An email address can be changed or reused; the `oid` claim can't. Store the `oid` on the user record at first sign-in and match on it from then on. (From the stage 1 review.)

## Database

- [ ] **The app's production database login must not own the tables, and must not be able to drop or disable the guard triggers.** The no-delete, append-only and lodged-filing rules are database triggers. A login that owns the tables can remove them. Use two logins: an owner login used only to run migrations, and a separate app login with SELECT, INSERT and UPDATE only (no DELETE, TRUNCATE, ALTER, DROP or TRIGGER rights). (From the stage 1 review.)

## n8n connection (added in stage 2)

- [ ] **Set a long random `N8N_SHARED_SECRET`** (32 characters or more) in Azure and in n8n's credential store, and nowhere else. The app refuses to start in production with a short one. Agree who can rotate it and how.
- [ ] **Rate limiting counts per server process and by the caller's network address.** That is fine on a laptop. On Azure, behind a proxy, every caller can look like the same address, and each copy of the app counts separately. Either restrict `/api/` to n8n's address at the Azure front door, or give the app a shared cache and the real caller address. Decide with Orijhan.
- [ ] **Stored snapshots keep the raw JSON.** When the register check starts sending director residential addresses, they will be inside that raw JSON. No screen shows it, but database access and backups must be treated as holding restricted personal information from that point.

## Annual returns (added in stage 3)

- [ ] **`FILING_SIMULATION_ENABLED` must be false in production.** The app refuses to start otherwise; check it is not set in Azure at all.
- [ ] **Set the real annual return filing fee** under Settings (Administrator). The made-up data uses $12.34, which is not the real fee. Decide whether the figure is recorded including or excluding GST and say so in the reason.
- [ ] **Give the Approver role only to the people named for the pilot** (Matt and Orijhan). An Administrator can't approve unless they also hold the Approver role.
- [ ] **Escalation at the 20th is a flag on the due list only.** Telling the client manager and a director is n8n's job and isn't connected yet. Until it is, someone must look at the list.
