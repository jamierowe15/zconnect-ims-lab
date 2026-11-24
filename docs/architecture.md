# Architecture notes: Banking API on z/OS Connect

Written the way a systems programmer would brief architects: what we built,
the decisions, the trade-offs, and what we would do at full scale.

## Picture

```
 clients ─▶ API gateway / LB ─▶ Sysplex Distributor (one VIPA)
                                   ├─▶ ZCSRV1 on SYSA ─┐
                                   └─▶ ZCSRV1 on SYSB ─┤─▶ IMS (data sharing, shared queues in CF)
                                                       ├─▶ CICS (IPIC) ─▶ IMS DBCTL + DB2 + MQ
                                                       └─▶ API requester ─▶ outside REST services
```

## Decisions and trade-offs

1. **One z/OS Connect server per LPAR, behind the Sysplex Distributor.**
   Survives the loss of an LPAR (drill 7). Cost: config must be identical on
   both, which is why deploys go through a hashed bundle (`zlab/deploy.py`).
2. **Copybooks are the contract between API and program.** The service maps
   JSON onto the same copybook the COBOL uses. Changing a copybook means a
   new service version, tested with the app team; `deploy DEV` refuses
   mappings that don't match the copybook.
3. **Program return codes map to HTTP status in the service** (after
   UI90002): 04→404, 08→409, 12→400. App teams get standard HTTP behaviour
   without parsing text.
4. **Money movement is one unit of work; the event is not.** The transfer
   updates IMS and DB2 together and commits; the MQ event goes out after.
   Choice: an MQ outage can't stop payments. Cost: an event can be lost if
   the put fails after commit, so we log `DFHMQ0001` and alert. At full scale:
   put the event under the same syncpoint (RRS) or use an outbox table in DB2
   that a separate task drains, so events are never lost.
5. **Security in RACF, not in the API layer.** Authentication and
   authorization use SAF (EJBROLE + groups), so the bank's existing access
   reviews and audit cover the APIs. TLS 1.2+ on the HTTPS port; at full scale
   use AT-TLS and client certificates for service-to-service calls.
6. **Operations designed in, not added later.** Every failure mode has an
   Omegamon situation and a runbook, and SA owns start/stop order and
   restarts with limits.

## Capacity and resilience questions to answer before PROD

- Peak TPS per operation, and IMS region count / CICS MAXTASKS to match.
- Timeouts at each hop (client > gateway > z/OS Connect > IMS), each shorter
  than the one before, so a slow back end doesn't tie up every thread.
- What the client does on 503/504 (retry with backoff, idempotency key for POST /transfers).
- DR: which site runs what, and how API traffic fails over.
