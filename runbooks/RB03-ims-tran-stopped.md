# RB03: IMS transaction stopped / queue building / database stopped

**Situations:** IMS_Tran_Stopped, IMS_Queue_Depth_High, IMS_DB_Stopped, IMS_Not_Active

## 1. Check impact
Is it customer facing right now? `python -m zlab zcee call GET "/banking/v1/accounts/1000000002?customerNumber=00000001"`. Tell the incident channel what you see in the first 10 minutes, even if it is "investigating".

## 2. Look (don't change anything yet)
```
python -m zlab ims "/DIS TRAN ALL"
python -m zlab ims "/DIS DB ALL"
python -m zlab syslog --grep DFS554A
python -m zlab ims suspended <TRAN>
```

## 3. Likely causes
An abend (S0C7 bad data is the classic) stopped the transaction and suspended the message. Restarting without fixing the cause abends again.

## 4. Fix
Fix the data or program first (lab: python -m zlab ims fix-balance; real: a repair BMP under an emergency change), then /STA TRAN. Use /DEQ only to discard a message you've saved and agreed to drop.

## 5. Verify and close
Rerun the check from step 1 and `python -m zlab omegamon` until the situation closes. Record the timeline in `oncall/incident-template.md`, and raise a problem record if the root cause isn't fixed yet.
