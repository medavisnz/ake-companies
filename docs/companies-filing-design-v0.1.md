# Companies Office annual return filing – design and P0026 approval paper

> **Repository copy.** Client and staff names have been removed from this copy. The full version is in Ake's Claude Project.

**Version:** v0.1 draft · **Date:** 10 December 2026 · **For:** Directors, at the AI hui · **Prepared by:** Claude for Matt Davis
**Status:** design only. Nothing is built beyond a read-only sandbox connection test.

---

## 1. Decision sought

The directors are asked to approve, under P0026 section 8:

1. **Build in the sandbox.** Build the annual return filing workflow against MBIE's **test** Companies Register only, using made-up test companies.
2. **Controls.** Agree the controls in section 5. The main one: nothing is ever filed without a named staff member approving that specific return.
3. **Pilot.** After a clean sandbox cycle, move to a **production pilot of 2–3 client companies**. This needs a second approval at the hui once the sandbox results are in.

The approval matters because this is Ake's first automation that **changes statutory records** and **spends money**. P0026 section 8 says that needs Matt or Orijhan sign-off **plus a Director**. Matt is building it, so a second director should sign off as well.

---

## 2. Why do this

| | |
|---|---|
| **Scope today** | At least **14 active clients** are flagged in the client cache for Ake to file their Companies Office annual return. The flag may be incomplete. Some clients have an annual return or Registered Companies Office service in Ignition but no flag. |
| **Fee** | **Fact:** filing by API costs $46.74 excl GST, compared with $49.74 online (Companies Office schedule effective 1 July 2022). The Companies Office portion is $18 by API and $21 online. The saving is small, about $3 per return, so cost isn't the reason to do this. |
| **Main benefits** | Returns don't get missed. Each company is prompted in its own filing month, details are checked against the register every time, and every filing is logged. |
| **Prompt for this paper** | The 10 December register check found a client company shown as *Removed*, although Ake holds its annual return service. The cause isn't confirmed yet. It's being checked separately, but it shows the kind of miss this would prevent. |
| **Staff time saved** | Not measured. **Assumption:** the bigger gain is fewer missed or late returns rather than time saved per return. |

---

## 3. What has already been done (facts)

- **MBIE approvals:** the Companies Register API was approved by MBIE on 9 December 2026, sandbox and production (case 00095156). Ake signed the MBIE API Access Agreement on 8 December.
- **Test account:** a test RealMe login and a test organisation account ("Ake Chartered Accountants TEST", ID 137885) are set up on MBIE's test register.
- **n8n sign-in:** the sandbox sign-in credential is set up in the Ake Restricted n8n project.
- **Connection test:** a read-only connection test passed on 10 December (run 16649).
- **MBIE still to reply on:**
  - a test direct debit
  - a test company with an annual return due
  - how long a sign-in lasts before it has to be renewed

---

## 4. How it would work

```
Monthly (start of month)
  1. List client companies whose annual return month is this month
     (client cache flag + Ignition service + NZBN register data)
  2. For each: read current register details via the API
     (company, addresses, directors, shareholding)            ← read only
  3. Build a review pack per company and create a task for the
     client manager: "Annual return due – review details"
  4. Client manager checks the details (with the client if needed)
     and records any changes required
  5. Named approver clicks Approve for that company            ← human step
  6. Workflow files the annual return and pays by Ake's
     direct debit                                              ← the only write
  7. Log: who approved, what was filed, MBIE reference, fee;
     note saved to FYI; fee on-charged via Ignition
```

**MBIE's "end to end" rule:** software that files annual returns must let the user review the current register details and decide whether an update is needed before filing. Steps 2–5 meet this.

**Later phases**, separate approval needed: director and shareholder changes and address changes. Director appointments still need signed consent forms.

---

## 5. Controls

| Risk | Control |
|---|---|
| **Wrong return filed, or filed without the client agreeing** | No automatic filing. Each return needs a named approver, and the approval is recorded. The client confirms their details first; the method (email or Content Snare) is still to agree. |
| **Filing for a company Ake has no authority over** | Only companies where Ake's organisation account holds authority, the client has an active annual return service, and the approver confirms. |
| **Duplicate filing or payment** | MBIE rejects a return filed within 12 months. The log is also checked before every submission. |
| **Fees** | Direct debit from Ake's organisation account, on-charged to the client. Monthly fee total reported. |
| **Credentials** | Production client secret and subscription key are held so that only the filing workflow can use them (section 6). The filing login belongs to a named person. |
| **Personal information** | Director and shareholder names are read only to show the reviewer. Residential addresses aren't stored. Nothing personal goes into logs or Teams. This follows the business register rules already in use. |
| **Māori data** | This covers companies only. Māori authorities and trusts that aren't companies are out of scope. |
| **Unattended runs** | Steps 1–4 can run on a schedule. Step 6 only ever runs after step 5. |
| **Errors** | MBIE errors are logged and the reviewer is alerted. No automatic retries on submissions. |
| **Audit** | A permanent log, plus a copy of each filing note in FYI. A monthly check like the Xero run log review. |

---

## 6. Questions the directors need to decide

1. **Who holds the filing authority?**
   - **Fact:** filing uses a person's RealMe login, which must be linked to Ake's Companies Register organisation account.
   - **Not confirmed:** whether Ake has a production organisation account, and which client companies it holds authority over.
   - **Recommendation:** Ori, who already does company secretarial work, holds the login. Matt or Orijhan approves until the pilot ends.
2. **Who confirms with the client, and how?** Recommendation: the client manager emails a summary of the register details and records the client's OK in FYI before approval.
3. **Direct debit.** Ake's production organisation account needs direct debit set up, with filing fees on-charged to clients. Agree with the finance owner.
4. **Production key storage.** In the sandbox, the subscription key sits in an n8n project variable. That's fine for test data, but too visible for production. Options:
   - n8n external secrets (check the plan)
   - a dedicated credential scoped to the filing workflow
   - Orijhan to recommend
5. **Sign-in lifetime.**
   - **Fact:** MBIE's current documentation says the refresh token lasts 14 days. Older documentation said 14 months.
   - If it's 14 days, the filer re-signs in with RealMe every fortnight, or before each monthly run. That's workable for a monthly process.
   - We're waiting on MBIE to confirm.
6. **P0026 policy.** Does a statutory filing count as "client records … or money" under section 8? Recommendation: yes, so it needs **two directors' sign-off** for the production pilot.

---

## 7. Plan

| Step | What | Who | Needs |
|---|---|---|---|
| 1 | Directors approve the sandbox build (this paper) | Directors | AI hui |
| 2 | Build steps 1–7 in the sandbox, in Ake Restricted. Draft only. | Matt with Claude | MBIE's test company and direct debit |
| 3 | One full test cycle, including a deliberate error case | Matt | Step 2 |
| 4 | Production setup: organisation account, direct debit, authorities, credentials | Ori and Orijhan | Decisions 1, 3 and 4 |
| 5 | Production pilot: 2–3 consenting clients, each filing approved individually | Matt or Orijhan plus a director | Second approval at the hui |
| 6 | Roll out to all clients with the annual return service, with monthly review | Ops | A clean pilot |

---

## 8. Facts, assumptions and recommendations

- **Facts:** the MBIE approvals and test setup (section 3), the fee figures, MBIE's end-to-end rule, the 12-month rule, and the 14 flagged clients.
- **Assumptions:**
  - the main benefit is fewer missed returns rather than time saved
  - the test register behaves like production
  - Ake's organisation account can hold authority for client companies through company authority codes or director approval
- **Recommendations:** the flow in section 4, the approvals in section 6, and a pilot before rollout.

*Related: claude/business-register-nzbn-setup.md (NZBN and Companies Register setup and test log).*
