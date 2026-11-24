# Day 3: z/OS Connect, CICS, MQ and TCP/IP

**Goal:** run a z/OS Connect-style server that turns IMS and CICS programs
into REST APIs, secure it, and follow one request from JSON down to COBOL
and back.

**Posting requirements covered:** R09 to R14.

## 1. What z/OS Connect does

```
mobile app ──HTTPS/JSON──▶ z/OS Connect ──copybook record──▶ IMS transaction ACCTINQ (COBOL)
                             │  1 authenticate (RACF)      ──COMMAREA──▶ CICS program ACCTUPD (COBOL)
                             │  2 authorize (EJBROLE)                     ├─ IMS REPL (balances)
                             │  3 JSON → copybook                         ├─ DB2 INSERT (audit)
                             │  4 call IMS / CICS                         └─ MQ PUT (event)
                             │  5 copybook → JSON, return code → HTTP status
                             └─ API requester: mainframe → outside REST API
```

The three kinds of file (all in `zosconnect/`):

| File | Real product | What it holds |
|---|---|---|
| `server.xml` | Liberty `server.xml` | ports, TLS key store, security, IMS/CICS connections, API requester |
| `services/*.json` | service archive (`.sar`) | which transaction/program, which copybooks, return-code field, error mapping |
| `apis/banking-v1/openapi.json` | API archive (`.aar`) | the REST paths; `x-zcon-service` and `x-zcon-request` map each operation to a service |

## 2. Start it and make calls

```
python -m zlab zcee start
python -m zlab zcee call GET "/banking/v1/accounts/1000000001?customerNumber=00000001" -v
python -m zlab zcee call GET /banking/v1/customers/00000001/accounts
python -m zlab zcee call POST /banking/v1/transfers '{"fromAccount":"1000000002","toAccount":"1000000001","amount":25}'
python -m zlab zcee log
```

Or from any HTTP tool: `curl -u APIUSER:LAB2026 "http://127.0.0.1:9080/banking/v1/accounts/1000000001?customerNumber=00000001"`.

## 3. Follow one request

For `GET /banking/v1/accounts/1000000001?customerNumber=00000001`:

1. `openapi.json` path `/accounts/{accountNumber}` → service `acctinq`, and
   `x-zcon-request` fills `inqAcctNo` from the path and `inqCustNo` from the query.
2. `acctinq.json` says: IMS transaction ACCTINQ, request copybook INQREQ.
   `copybook.to_record` builds the 26-byte input message.
3. IMS queues it, schedules ACCTINQ, does the GU, runs the COBOL.
4. The 68-byte INQRSP record comes back; `from_record` turns it into JSON;
   `responseFields` renames the fields for the API.
5. `RSP-RETURN-CODE` → HTTP status through `errorMapping`. **But at this
   product level a missing account still returns 200.** Try
   `.../accounts/1999999999?...`. That's a product defect (APAR PH90002),
   fixed on Day 4 with a PTF.

`python -m zlab layout INQRSP` shows the byte offsets. When a mapping is
wrong, those offsets are where you look.

## 4. Security

- No credentials → **401**; wrong password → **401** (and `ICH408I` in SYSLOG).
- Valid user without EJBROLE READ (`--user NOROLE`) → **403**.
- `ZCINVOKE` may call APIs; only `ZCADMIN` may stop/start them:
  ```
  python -m zlab zcee call PUT "/zosConnect/apis/banking-v1?status=stopped"                  # 403
  python -m zlab zcee call PUT "/zosConnect/apis/banking-v1?status=stopped" --user APIADMIN  # 200
  python -m zlab zcee call GET "/banking/v1/accounts/1000000001?customerNumber=00000001"     # 503
  python -m zlab zcee call PUT "/zosConnect/apis/banking-v1?status=started" --user APIADMIN
  ```
- **TLS**: `python -m zlab tls gen` creates a certificate; HTTPS listens on
  9443 (TLS 1.2+). `python -m zlab zcee call GET /zosConnect/info --https`.
  Setting `requireSecure="true"` in server.xml makes plain HTTP refuse API calls.

## 5. CICS: the transfer

`POST /transfers` LINKs to CICS program ACCTUPD with the XFERCA COMMAREA.
The program decides (enough money? both accounts active?); the region then
does everything in **one unit of work**: REPL both IMS balances, ISRT two TXN
segments, INSERT the DB2 audit row. If any part fails, everything is backed
out. The MQ event is published *after* the commit, so a full or disabled
queue can't block payments. That trade-off is discussed in `docs/architecture.md`.

```
python -m zlab cics "CEMT I PROG(ACCTUPD)"
python -m zlab cics "CEMT S PROG(ACCTUPD) DISABLED"     # then try a transfer: 503, abend AEI0
python -m zlab cics "CEMT S PROG(ACCTUPD) ENABLED"
python -m zlab db2 "SELECT FROM_ACCT, TO_ACCT, AMOUNT, MESSAGE FROM BANK.TRANSFER_AUDIT"
```

## 6. MQ

```
python -m zlab mq "DISPLAY QLOCAL(BANK.*)"
python -m zlab mq consume
python -m zlab mq consume --fail-on BACKLOG     # watch backout counts and the BOQ
```

The rules: messages put under **syncpoint** are invisible until COMMIT; a
backed-out GET goes back with backout count + 1; past `BOTHRESH` the message
moves to the **backout queue**, so one poison message can't block everything.
Reason codes to know: 2033 no message, 2051 put inhibited, 2053 queue full,
2085 unknown queue.

## 7. TCP/IP and the API requester

- HTTP 9080, HTTPS 9443, and the FX mock on 9180. Everything binds to
  127.0.0.1 only.
- **API requester** is the other direction: a mainframe program calling an
  outside API. `python -m zlab zcee apireq fxrates USD`.
- `/metrics` publishes Prometheus-style counters; Omegamon reads them on Day 5.

## Checkpoint

- [ ] I can explain the job of server.xml, the service and the API, and trace one call.
- [ ] I can explain 401 vs 403 and which RACF profile decides.
- [ ] I can explain why the transfer is one unit of work and the MQ event is not part of it.
- [ ] I noticed the 200-for-not-found defect and can say why it matters to app teams.
- [ ] `python -m unittest tests.test_day3` passes.
