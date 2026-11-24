# RB07: MQ queue near full, put inhibited, messages on backout queue

**Situations:** MQ_Queue_Near_Full, MQ_Put_Inhibited, MQ_Backout_Queue_Msgs

## 1. Check impact
Is it customer facing right now? `python -m zlab zcee call GET "/banking/v1/accounts/1000000002?customerNumber=00000001"`. Tell the incident channel what you see in the first 10 minutes, even if it is "investigating".

## 2. Look (don't change anything yet)
```
python -m zlab mq "DISPLAY QLOCAL(BANK.*)"
python -m zlab syslog --grep CSQ
python -m zlab syslog --grep DFHMQ
```

## 3. Likely causes
Consumer stopped or slow; someone set PUT(DISABLED); a poison message keeps backing out.

## 4. Fix
ALTER QLOCAL(q) PUT(ENABLED); restart or speed up the consumer (python -m zlab mq consume); look at BOQ messages before deleting them.

## 5. Verify and close
Rerun the check from step 1 and `python -m zlab omegamon` until the situation closes. Record the timeline in `oncall/incident-template.md`, and raise a problem record if the root cause isn't fixed yet.
