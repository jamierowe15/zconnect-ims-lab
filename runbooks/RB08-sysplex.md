# RB08: System partitioned out / CF structure lost

**Situations:** Sysplex_System_Down, Sysplex_Structure_Lost

## 1. Check impact
Is it customer facing right now? `python -m zlab zcee call GET "/banking/v1/accounts/1000000002?customerNumber=00000001"`. Tell the incident channel what you see in the first 10 minutes, even if it is "investigating".

## 2. Look (don't change anything yet)
```
python -m zlab sysplex "D XCF,SYSPLEX"
python -m zlab sysplex "D XCF,STR"
call the API with -v to see which system serves it
```

## 3. Likely causes
Hardware/CF failure or an LPAR loss. Data sharing structures must be rebuilt in a surviving CF.

## 4. Fix
First confirm customer impact. SETXCF START,REBUILD,STRNAME=*,LOCATION=OTHER; bring the system back (lab: IPL SYSB); open the hardware call for the CF.

## 5. Verify and close
Rerun the check from step 1 and `python -m zlab omegamon` until the situation closes. Record the timeline in `oncall/incident-template.md`, and raise a problem record if the root cause isn't fixed yet.
