# Banking API: guide for developers and business analysts

This is the page a systems programmer hands to the app teams who call the
mainframe through z/OS Connect. Keep it short, accurate and current.

## Where and how

| | |
|---|---|
| Base URL | `http://127.0.0.1:9080/banking/v1` (HTTPS: `https://127.0.0.1:9443/banking/v1`) |
| Auth | HTTP Basic. Your RACF user ID must be in group `ZCINVOKE` and have READ on the zosConnectAccess EJBROLE. Ask the z/OS Connect team; don't share IDs. |
| Contract | OpenAPI 3: `GET /openapi/banking-v1` (no auth). Import it into Postman, Swagger UI or your code generator. |
| Health | `GET /zosConnect/health` (from service level 3.0.1) |

## Operations

| Operation | Back end | Notes |
|---|---|---|
| `GET /accounts/{accountNumber}?customerNumber=` | IMS transaction ACCTINQ (COBOL) | both numbers required; account is 10 digits, customer 8 |
| `GET /customers/{customerNumber}/accounts` | IMS transaction CUSTLST | |
| `POST /transfers` `{"fromAccount","toAccount","amount"}` | CICS program ACCTUPD | amount > 0, 2 decimals max; same-account transfers refused |

## Status codes (from service level 3.0.2, PTF UI90002)

| HTTP | Meaning | What to do |
|---|---|---|
| 200 / 201 | done | |
| 400 | bad input: missing field, value too long for the record, invalid amount | fix the request; the message says which field |
| 401 | not authenticated | check user ID / password |
| 403 | authenticated but not authorized | ask for EJBROLE access / group ZCINVOKE |
| 404 | account or customer not found | |
| 409 | business rule: insufficient funds, account closed / not active | show the message to the user |
| 413 | payload too large | |
| 503 | back end unavailable (IMS/CICS down, program disabled, API stopped) | retry with backoff; it's on us, we're paged |
| 504 | back end didn't answer in time (e.g. IMS transaction stopped) | retry later; don't retry in a tight loop |

Before UI90002, business errors came back as **200** with a message. If your
app was written then, check `message` as well as the status.

## Field rules that come from the COBOL copybooks

- Account number: `PIC X(10)`. Longer values are rejected (400), not truncated.
- Amounts: `PIC S9(9)V99`: up to 999,999,999.99, two decimals.
- Text fields are fixed width; trailing blanks are trimmed in responses.

## Asking for a new API or a change

Open a request with: the business need, the IMS transaction or CICS program
(if you know it), sample request/response, expected volume and peak TPS,
and who consumes it. We'll agree the OpenAPI contract first, build the service
from the program's copybooks, test in DEV and QAT with you, and schedule PROD
through a change record.
