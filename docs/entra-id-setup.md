# Microsoft 365 sign-in – what Orijhan needs to set up

Ake Companies signs people in with their own Microsoft 365 account (Microsoft Entra ID, single tenant, OpenID Connect). The app side is built and switched off. It needs one app registration in Ake's Entra tenant and three values.

Nothing here needs to be done to run the app on a laptop. It is needed before the app goes onto Azure.

## 1. Create the app registration

In the [Entra admin centre](https://entra.microsoft.com) → **Applications** → **App registrations** → **New registration**.

| Setting | Value |
|---|---|
| Name | Ake Companies |
| Supported account types | **Accounts in this organizational directory only** (single tenant) |
| Redirect URI – platform | **Web** |
| Redirect URI – address | `https://<the app's address>/oidc/callback/` |

The address isn't decided until hosting is set up. For a test on a laptop, also add `http://localhost:8000/oidc/callback/`.

## 2. Create a client secret

In the registration → **Certificates & secrets** → **New client secret**. Choose an expiry and put a reminder in the calendar to renew it before then; sign-in stops when it expires.

Copy the secret's **Value** (not the Secret ID) straight away. It is shown once.

## 3. Check the permissions

**API permissions** should show Microsoft Graph delegated permissions `openid`, `profile` and `email` (plus the default `User.Read`). Click **Grant admin consent for Ake** so staff aren't each asked.

No application permissions are needed. The app only reads the name and email address of the person signing in.

## 4. Recommended: limit who can sign in

**Enterprise applications** → Ake Companies → **Properties** → set **Assignment required?** to **Yes**, then under **Users and groups** add the staff (or a group) who should have access.

This is a second lock. Even without it, a person who signs in has no role and sees nothing until an Administrator gives them one inside the app.

## 5. Hand over three values

| Setting name | Where to find it |
|---|---|
| `ENTRA_TENANT_ID` | Registration → **Overview** → Directory (tenant) ID |
| `ENTRA_CLIENT_ID` | Registration → **Overview** → Application (client) ID |
| `ENTRA_CLIENT_SECRET` | The secret **Value** from step 2 |

**Do not put these in email, Teams, chat with Claude or the code repository.** The tenant and client IDs are not sensitive, but the client secret is. On Azure it goes into Key Vault / the App Service settings. For a laptop test it goes in the `.env` file, which never leaves the laptop.

Then set:

```
ENTRA_ENABLED=true
FIRST_ADMIN_EMAIL=<Matt's Microsoft 365 email address>
DEV_LOGIN_ENABLED=false
```

## How it behaves once switched on

- The sign-in page shows **Sign in with Microsoft 365**.
- A person is matched to their user record by email address. The first time someone signs in, a user record is created with **no role**.
- The person named in `FIRST_ADMIN_EMAIL` is made an Administrator the first time they sign in. They give everyone else a role under **Users and roles**. Every role change is in the audit log.
- Multi-factor authentication and conditional access are whatever Ake's tenant already enforces. The app adds nothing and removes nothing.

## Not yet tested

The sign-in code can't be tested end to end until the registration exists. It is covered by automated tests up to the point of talking to Microsoft. Expect a short test-and-fix session once the three values are available.
