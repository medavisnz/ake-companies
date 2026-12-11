# Data contract – register snapshots (v0)

**Status:** draft. The Companies Register connection is being built separately in Ake's n8n. This file says what the app should expect so the two sides meet. It will change; build the ingestion to tolerate it.

## How data arrives

- n8n reads a company from the Companies Register (MBIE) and **posts a snapshot** to this app. The app never calls MBIE itself.
- Endpoint (stage 2): `POST /api/ingest/register-snapshot`
- Authentication: a shared secret in a request header, read from an environment variable. Reject anything without it. Rate-limit and log attempts (without logging the body).
  - **As built (stage 2):** header `X-Ake-Secret`, value from the app's `N8N_SHARED_SECRET` environment variable. Replies: `201` stored, `200` already stored, `400` can't be stored, `401` missing or wrong secret, `429` too many requests, `503` no secret configured on the app.
  - Only `nzbn` (13 digits) and `checked_at` are required. A value the app can't read (for example a month name it doesn't know) is kept in the raw JSON, treated as not supplied, and named in the reply under `fields_not_understood`.
- One company per request. JSON body as below.
- **Idempotent:** the same `nzbn` and `checked_at` posted twice is stored once.
- **Store the raw JSON** as received, as well as the parsed fields, so nothing is lost when the shape grows.
- **Unknown fields are kept, not rejected.** Missing optional fields are treated as "not supplied", not as "empty on the register".

## Snapshot v0 – fields available today

These come from Ake's existing weekly register check. A made-up example is in `fixtures/register-snapshot-example.json`.

| Field | Type | Notes |
|---|---|---|
| `nzbn` | string, 13 digits | Primary match key |
| `company_number` | string | Companies Office number |
| `legal_name` | string | |
| `trading_names` | list of strings | May be empty |
| `entity_type` | string | For example "NZ Limited Company" |
| `entity_type_code` | string | For example "LTD" |
| `entity_status` | string | "Registered", "Removed" and so on |
| `status_code` | string | Register's own code |
| `registration_date` | date, yyyy-mm-dd | |
| `gst_number` | string | Often empty |
| `registered_address` | string | One line, as the register shows it |
| `annual_return_month` | string | Month name |
| `annual_return_last_filed` | date, yyyy-mm-dd | |
| `directors_count` | integer | |
| `shareholders_count` | integer | |
| `total_shares` | integer | |
| `companies_office_url` | string | Public register page |
| `checked_at` | date-time, ISO 8601, UTC | When n8n read the register |

## Coming later (shape not final)

When the Companies Register API work lands, snapshots will add:
- `addresses`: registered office, address for service, address for records, each with a start date
- `directors`: name, appointment date, and (restricted) residential address
- `shareholdings`: share allocations with holder names and number of shares
- `ultimate_holding_company`, `constitution_filed`

Treat director residential addresses as restricted personal information from the moment they arrive.

## Mismatch view (stage 2)

Compare the latest snapshot with Ake's own record, section by section: company details, addresses, directors, shareholdings, annual return. Show each section as **Passed** or **Mismatch**, with the two values side by side. With v0 data, only company details, registered address, counts and annual return can be compared; show the other sections as "Not yet available" rather than Passed.

A change between two snapshots that Ake's records don't explain opens an event for the company secretarial role to review.

**As built (stage 2):**

- A fourth result, **Partly checked**, is used where the supplied part of a section agrees and the rest isn't supplied yet (addresses, directors, shareholdings).
- Names and addresses are compared ignoring capitals, punctuation and spacing.
- `shareholders_count` is compared with the number of current shareholdings in Ake's record (a joint holding counts once). **To confirm** against what the register check actually counts.
- `annual_return_last_filed` is compared by year with Ake's latest lodged return. If Ake holds no lodged return at all, it is shown as "nothing recorded to compare", not as a mismatch.
- A snapshot whose NZBN matches no company is stored and listed for Company secretarial to link, create a company from, or ignore with a reason.

## Filing hand-off (stage 3, for information)

After a named approval is recorded, the app will ask n8n to file. The app sends the filing's ID and nothing personal; n8n reads what it needs, files, and posts the result back (MBIE reference, fee, time, or the error). In this repository that call is a stub until the n8n side exists.

**As built (stage 3):**

- The request side is a stub. "Request filing" refuses with "the filing connection isn't set up" unless the development-only simulation is switched on, and even then nothing is sent anywhere.
- Results: `POST /api/filing-result`, same `X-Ake-Secret` header and rate limits as the snapshot endpoint. Body `{"filing_id": 12, "outcome": "lodged", "mbie_reference": "...", "fee": "0.00", "lodged_at": "<ISO 8601>"}` or `{"filing_id": 12, "outcome": "failed", "error": "..."}`.
- Replies: `200` recorded (or already recorded, when the same lodged result is sent twice), `400` body not understood, `404` no such filing, `409` no filing request is waiting on that filing.
- Still to design with the n8n work: how n8n reads what it needs for a filing ID, and how the request is sent.
