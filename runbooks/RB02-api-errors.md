# RB02: API error rate high (4xx/5xx)

**Situations:** ZCON_Error_Rate_High

## 1. Check impact
Is it customer facing right now? `python -m zlab zcee call GET "/banking/v1/accounts/1000000002?customerNumber=00000001"`. Tell the incident channel what you see in the first 10 minutes, even if it is "investigating".

## 2. Look (don't change anything yet)
```
python -m zlab zcee log -n 40
python -m zlab syslog --grep ICH408I
python -m zlab omegamon --json
```

## 3. Likely causes
401 = bad credentials; 403 = EJBROLE/group (ICH408I tells you which profile); 503 = back end or API stopped; 504 = IMS not answering (check /DIS TRAN).

## 4. Fix
Fix RACF with PERMIT + SETROPTS RACLIST(EJBROLE) REFRESH; restart a stopped API with PUT /zosConnect/apis/{name}?status=started (admin).

## 5. Verify and close
Rerun the check from step 1 and `python -m zlab omegamon` until the situation closes. Record the timeline in `oncall/incident-template.md`, and raise a problem record if the root cause isn't fixed yet.
