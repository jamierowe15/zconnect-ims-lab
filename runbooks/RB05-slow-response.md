# RB05: Response time high

**Situations:** ZCON_Response_Slow

## 1. Check impact
Is it customer facing right now? `python -m zlab zcee call GET "/banking/v1/accounts/1000000002?customerNumber=00000001"`. Tell the incident channel what you see in the first 10 minutes, even if it is "investigating".

## 2. Look (don't change anything yet)
```
python -m zlab omegamon
python -m zlab zcee call GET /zosConnect/info
python -m zlab smpe "SET BDY(GLOBAL). LIST SYSMODS."
```

## 3. Likely causes
What changed when it started? New maintenance, a deploy, a batch job holding locks, a back-end region shortage.

## 4. Fix
If maintenance: see RB06. If back end: add regions or find the long-running work. Confirm the average drops in Omegamon.

## 5. Verify and close
Rerun the check from step 1 and `python -m zlab omegamon` until the situation closes. Record the timeline in `oncall/incident-template.md`, and raise a problem record if the root cause isn't fixed yet.
