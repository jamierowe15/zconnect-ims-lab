//INTCALC  JOB (ZLAB),'MONTHLY INTEREST',CLASS=A,MSGCLASS=X
//*--------------------------------------------------------------------
//* Day 2: the classic batch pattern  extract -> process -> apply.
//*   CLEANUP  delete last run's output (rerunnable job)
//*   UNLOAD   IMS BMP: GN loop over ACCOUNT segments -> temp data set
//*   CALC     COBOL INTCALC: interest for active savings accounts
//*   APPLY    IMS BMP: GHU + REPL each balance, ISRT a TXN segment,
//*            commit (CHKP) every 2 updates. Runs only if CALC RC=0.
//*--------------------------------------------------------------------
//CLEANUP  EXEC PGM=IDCAMS
//SYSPRINT DD SYSOUT=*
//SYSIN    DD *
  DELETE ZLAB.INTEREST.MONTHLY
  SET MAXCC = 0
/*
//UNLOAD   EXEC PGM=DFSRRC00,PARM='BMP,ACCTXTR,ACCTPSB'
//ACCTOUT  DD DSN=&&ACCTS,DISP=(NEW,PASS),DCB=(RECFM=FB,LRECL=40)
//SYSPRINT DD SYSOUT=*
//CALC     EXEC PGM=INTCALC,PARM='0150',COND=(0,NE)
//STEPLIB  DD DSN=ZLAB.LOADLIB,DISP=SHR
//INFILE   DD DSN=&&ACCTS,DISP=(OLD,DELETE)
//OUTFILE  DD DSN=ZLAB.INTEREST.MONTHLY,DISP=(NEW,CATLG,DELETE),
//            DCB=(RECFM=FB,LRECL=44)
//SYSOUT   DD SYSOUT=*
//         IF (CALC.RC = 0) THEN
//APPLY    EXEC PGM=DFSRRC00,PARM='BMP,ACCTAPL,ACCTPSB'
//ACCTIN   DD DSN=ZLAB.INTEREST.MONTHLY,DISP=SHR
//SYSPRINT DD SYSOUT=*
//         ENDIF
