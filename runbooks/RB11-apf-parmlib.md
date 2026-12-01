# RB11: Authorized services / APF / PARMLIB problems

**Situations:** ZCON_SAF_Unavailable

## 1. Check impact
`python -m zlab zcee call GET "/banking/v1/accounts/1000000002?customerNumber=00000001"`.
HTTP 500 BAQR0410E on every call means nobody can authenticate: P1.

## 2. Look (don't change anything yet)
```
python -m zlab zcee log -n 20                 (CWWKB0104I: authorized service group not available)
python -m zlab zos "D PROG,APF"
python -m zlab zos "D IPLINFO"
python -m zlab zos parmlib show PROG00
python -m zlab syslog --grep IEA000I          (dynamic APF changes lost at the last IPL?)
```

## 3. Likely causes
The server's authorized code library isn't in the APF list. Usually it was
added with SETPROG at some point but never put in PROGxx, so the IPL removed it.
Or someone edited PROGxx without a change record.

## 4. Fix
1. Now: `python -m zlab zos "SETPROG APF,ADD,DSNAME=ZLAB.SBAQLIB,SMS"`
2. Permanent: `python -m zlab zos parmlib add PROG00 "APF ADD DSNAME(ZLAB.SBAQLIB) SMS"`, then `zos parmlib check PROG00`.
3. Restart the server; authorized services are checked at start: `zos "P ZCSRV1"`, `zos "S ZCSRV1"`.

## 5. Verify and close
API call returns 200; `zcee log` shows CWWKB0103I. Raise a problem record to
find who changed PROG00, and make PARMLIB edits change-controlled.
