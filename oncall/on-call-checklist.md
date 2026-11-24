# Start-of-shift checklist

1. `python -m zlab omegamon`: any open situations? Read the alerts log since the last handover.
2. `python -m zlab sa status`: anything not in its desired state, or BROKEN?
3. `python -m zlab ims "/DIS TRAN ALL"` and `python -m zlab cics "CEMT I PROG(*)"`.
4. `python -m zlab mq "DISPLAY QLOCAL(BANK.*)"`: depths normal? Anything on a BOQ?
5. `python -m zlab sysplex "D XCF,SYSPLEX"` and `"D XCF,STR"`.
6. `python -m zlab smpe "SET BDY(GLOBAL). RECEIVE HOLDDATA. REPORT ERRSYSMODS."` after any new HOLDDATA.
7. Check the change calendar for your shift. Know the backout plan before the window opens.
8. Make sure your pager/phone works and you can log on, before you need to.
