# Day 5: operations and 24/7 on-call (Omegamon, System Automation, Sysplex, drills)

**Goal:** monitor the platform, let automation keep it up, survive an LPAR
or CF failure, and work eight realistic incidents from page to fix.

**Posting requirements covered:** R19 to R23.

## 1. Omegamon: situations and alerts

```
python -m zlab omegamon              # one snapshot (exit code 2 = something CRITICAL)
python -m zlab omegamon --watch 5    # live
python -m zlab omegamon --json       # raw attributes
```

`monitoring/situations.json` defines each situation: an attribute, a
threshold, a severity and **a runbook**. An alert without a runbook just
means whoever is paged starts from nothing. Alerts open and close in
`.zos/omegamon/alerts.log` and SYSLOG (`KO4ALERT`).

## 2. System Automation

`sa/policy.json`: each resource, what it depends on, its goal state, and a
restart limit.

```
python -m zlab sa status
python -m zlab sa stop IMS        # takes ZCEE and CICS down first (dependants)
python -m zlab sa start ZCEE      # brings IMS, CICS up first (dependencies)
python -m zlab zcee stop          # simulate a crash...
python -m zlab sa recover         # ...automation restarts it
```

After `restart_limit` failures inside `restart_window_s`, SA marks the
resource **BROKEN** and stops trying. Restarting a crash loop forever hides
the real problem and fills the logs. A human has to fix the cause and
`sa reset` it (drill 8).

## 3. Parallel Sysplex

```
python -m zlab sysplex "D XCF,SYSPLEX"
python -m zlab sysplex "D XCF,STR"
python -m zlab zcee call GET "/banking/v1/accounts/1000000001?customerNumber=00000001" -v   # X-ZCON-System
```

The Sysplex Distributor spreads API connections over SYSA and SYSB. Take SYSB
out (`V XCF,SYSB,OFFLINE`) and every call goes to SYSA: customers don't
notice. Fail CF01 and the structures in it are lost until you rebuild them
in CF02 (`SETXCF START,REBUILD,STRNAME=*,LOCATION=OTHER`).

## 4. The on-call drills

```
python -m zlab drill list
python -m zlab drill start 1
python -m zlab drill hint 1       # each call reveals one more hint
python -m zlab drill check 1      # RESOLVED writes evidence/drill1.txt
python -m zlab drill solve 1      # only after you've tried
```

| # | Page | What it teaches |
|---|---|---|
| 1 | every API call 403 | RACF PERMIT + RACLIST REFRESH |
| 2 | lookups 504, IMS tran stopped | S0C7 from bad data, suspend queue, fix data *before* /STA |
| 3 | transfers 503 | CICS AEI0 / CEMT; find out *who* disabled it |
| 4 | server won't start after IPL | CWWKO0221E port in use, NETSTAT, find the owner |
| 5 | slow after PTFs | ERROR HOLDDATA, REPORT ERRSYSMODS, RESTORE a PE PTF |
| 6 | events missing downstream | MQ PUT(DISABLED), queue depth, draining |
| 7 | CF failure + lost LPAR | check customer impact first, rebuild structures, re-IPL |
| 8 | SA says BROKEN | don't fight automation; fix the bad config deploy, then reset |

**How to work an incident** (the order matters; see `oncall/incident-template.md`):

1. **Impact first:** are customers affected? Call the API yourself.
2. **Look before touching:** Omegamon, SYSLOG (`python -m zlab syslog`), the
   product log, displays (`/DIS`, `CEMT I`, `D XCF`, `DISPLAY QLOCAL`).
3. **What changed?** Most incidents follow a change: PTFs, a deploy, a data fix.
4. **Fix the cause, not the symptom:** restarting a stopped IMS transaction
   without fixing the data just abends again.
5. **Verify** with the same check that showed the problem.
6. **Write it up** while it's fresh: timeline, cause, fix, follow-ups.
   Hand over with `oncall/handover-template.md`.

Do every drill at least once without hints, then write a real incident note
for two of them in `oncall/` and commit it. That's good material for an interview.

## Checkpoint

- [ ] I can say which situation fires for each drill and which runbook it points to.
- [ ] I can explain why SA gives up (BROKEN), and what I do next.
- [ ] I can explain what a CF structure is and what rebuild does.
- [ ] I've resolved all 8 drills (`evidence/drill*.txt`) and written two incident notes.
- [ ] `python -m unittest tests.test_day5` passes.
