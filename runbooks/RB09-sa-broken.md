# RB09: System Automation marked a resource BROKEN

**Situations:** SA_Resource_Broken

## 1. Check impact
Is it customer facing right now? `python -m zlab zcee call GET "/banking/v1/accounts/1000000002?customerNumber=00000001"`. Tell the incident channel what you see in the first 10 minutes, even if it is "investigating".

## 2. Look (don't change anything yet)
```
python -m zlab sa status
python -m zlab syslog --grep AOF
the resource's own log (python -m zlab zcee log)
```

## 3. Likely causes
It failed more than restart_limit times in restart_window_s. More restarts won't help.

## 4. Fix
Fix the cause (often a bad config deploy: python -m zlab deploy status / deploy DEV with the known-good bundle), then python -m zlab sa reset <res> and python -m zlab sa recover.

## 5. Verify and close
Rerun the check from step 1 and `python -m zlab omegamon` until the situation closes. Record the timeline in `oncall/incident-template.md`, and raise a problem record if the root cause isn't fixed yet.
