# CHG0001 - z/OS Connect maintenance: PTFs UI90001, UI90002, UI90003

```
id:             CHG0001
title:          Apply z/OS Connect PTFs UI90001-UI90003 (health endpoint, HTTP error mapping, 256 KB payloads)
change_type:    NORMAL
risk:           MEDIUM
cab_approved:   yes
environment:    DEV, QAT, PROD
window:         2026-11-29 01:00-03:00 ET (Sunday change window)
implementer:    Jamie Rowe
approver:       Mainframe Delivery team lead
status:         APPROVED
sysmods:        UI90001 UI90002 UI90003 (APARs PH90001 PH90002 PH90003)
test_evidence:  evidence/day4-smpe.txt, evidence/day4-tests.txt (CI run on the day-4 PR)
backout_plan:   Before ACCEPT: SET BDY(ZLABT). RESTORE SELECT(UI90003 UI90002 UI90001). then restart ZCSRV1. After ACCEPT: apply the fixing PTF instead (RESTORE is no longer possible).
validation:     GET /zosConnect/health returns UP; GET unknown account returns 404 (was 200); /zosConnect/info shows 3.0.3 and restartNeeded=false; Omegamon quiet for 30 minutes.
```

## Description
APAR PH90002: business errors from IMS/CICS programs (not found, insufficient
funds) come back to API clients as HTTP 200, so mobile apps cannot tell a
failed transfer from a good one without parsing the message text. UI90002
maps program return codes to 404/409/400. UI90001 (prerequisite) adds the
`/zosConnect/health` endpoint used by the load balancer. UI90003 raises the
payload limit and carries a SYSTEM HOLD: the server must be restarted.

## Implementation steps
1. `jcl/SMPPTF.jcl`: RECEIVE, RECEIVE HOLDDATA, APPLY CHECK, APPLY (BYPASS(HOLDSYSTEM) for UI90003 because step 2 is the action the HOLD asks for).
2. Restart ZCSRV1 (`python -m zlab sa stop ZCEE`, `python -m zlab sa start ZCEE`).
3. Validate (see `validation`). Promote the config bundle DEV -> QAT -> PROD.
4. After one week clean in PROD: `jcl/SMPACC.jcl` (REPORT ERRSYSMODS, then ACCEPT).

## Backout steps
1. `python -m zlab smpe "SET BDY(ZLABT). RESTORE SELECT(UI90003 UI90002 UI90001)."`
2. Restart ZCSRV1, confirm `/zosConnect/info` shows 3.0.0.

## Communication
Mobile and payments app teams: HTTP status codes for errors change from 200 to 4xx (they asked for this).
Service desk and on-call: told before the window; on-call carries the pager for the window.
