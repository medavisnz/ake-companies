# Before go-live

Things that are fine for development but must be done before real data goes in. Each needs a named person to tick it off. Add to this list as stages are built; don't remove a line without Matt's say-so.

## Sign-in

- [ ] **Match Entra ID sign-in on the permanent account ID (`oid`), not the email address.** Today `accounts/entra.py` matches a person to their account by email. An email address can be changed or reused; the `oid` claim can't. Store the `oid` on the user record at first sign-in and match on it from then on. (From the stage 1 review.)

## Database

- [ ] **The app's production database login must not own the tables, and must not be able to drop or disable the guard triggers.** The no-delete, append-only and lodged-filing rules are database triggers. A login that owns the tables can remove them. Use two logins: an owner login used only to run migrations, and a separate app login with SELECT, INSERT and UPDATE only (no DELETE, TRUNCATE, ALTER, DROP or TRIGGER rights). (From the stage 1 review.)
