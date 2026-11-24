# RB06: SMP/E maintenance problems: restart pending, PE PTF applied

**Situations:** ZCON_Restart_Pending, SMPE_PE_PTF_Applied

## 1. Check impact
Is it customer facing right now? `python -m zlab zcee call GET "/banking/v1/accounts/1000000002?customerNumber=00000001"`. Tell the incident channel what you see in the first 10 minutes, even if it is "investigating".

## 2. Look (don't change anything yet)
```
python -m zlab smpe "SET BDY(GLOBAL). RECEIVE HOLDDATA. REPORT ERRSYSMODS."
python -m zlab smpe "SET BDY(GLOBAL). LIST HOLDDATA."
```

## 3. Likely causes
Restart pending = a PTF is APPLYed but the server still runs the old level. PE = IBM marked an APPLYed PTF in error.

## 4. Fix
Restart in a window. For a PE PTF not yet ACCEPTed: RESTORE SELECT(ptf) and restart; if ACCEPTed, apply the fixing PTF. Open a case with IBM for the APAR.

## 5. Verify and close
Rerun the check from step 1 and `python -m zlab omegamon` until the situation closes. Record the timeline in `oncall/incident-template.md`, and raise a problem record if the root cause isn't fixed yet.
