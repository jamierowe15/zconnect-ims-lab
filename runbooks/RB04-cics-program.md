# RB04: CICS program disabled / transfers failing

**Situations:** CICS_Program_Disabled

## 1. Check impact
Is it customer facing right now? `python -m zlab zcee call GET "/banking/v1/accounts/1000000002?customerNumber=00000001"`. Tell the incident channel what you see in the first 10 minutes, even if it is "investigating".

## 2. Look (don't change anything yet)
```
python -m zlab cics "CEMT I PROG(*)"
python -m zlab cics "CEMT I CONN(*)"
python -m zlab syslog --grep DFHAC
```

## 3. Likely causes
AEI0 = PGMIDERR (disabled or not installed); AEY9 = DBCTL/DB2 connection down; ASRA = program check.

## 4. Fix
CEMT S PROG(x) ENABLED (or NEWCOPY after a fix), CEMT S CONN(IMSA) ACQUIRED. Find out who disabled it before closing.

## 5. Verify and close
Rerun the check from step 1 and `python -m zlab omegamon` until the situation closes. Record the timeline in `oncall/incident-template.md`, and raise a problem record if the root cause isn't fixed yet.
