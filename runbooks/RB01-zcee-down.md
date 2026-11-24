# RB01: z/OS Connect server down or won't start

**Situations:** ZCON_Server_Down

## 1. Check impact
Is it customer facing right now? `python -m zlab zcee call GET "/banking/v1/accounts/1000000002?customerNumber=00000001"`. Tell the incident channel what you see in the first 10 minutes, even if it is "investigating".

## 2. Look (don't change anything yet)
```
python -m zlab zcee status
python -m zlab zcee log -n 40
python -m zlab tcpip netstat
python -m zlab sa status
```

## 3. Likely causes
CWWKO0221E: port in use (find the owner with NETSTAT; on Windows netstat -ano), or bad host in server.xml; CWPKI keystore errors; product not installed (BAQR0001E).

## 4. Fix
Start through SA so its state stays right: python -m zlab sa start ZCEE. Confirm with GET /zosConnect/health and one real API call.

## 5. Verify and close
Rerun the check from step 1 and `python -m zlab omegamon` until the situation closes. Record the timeline in `oncall/incident-template.md`, and raise a problem record if the root cause isn't fixed yet.
