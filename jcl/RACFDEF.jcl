//RACFDEF  JOB (ZLAB),'RACF FOR ZCSRV1',CLASS=A,MSGCLASS=X
//*--------------------------------------------------------------------
//* Day 1: the security z/OS Connect needs, run as TSO batch.
//*   Groups   ZCINVOKE (may call APIs), ZCADMIN (may also manage them)
//*   Users    APIUSER, APIADMIN, NOROLE (no EJBROLE access: test 403)
//*            ZCSTC = the user ID the ZCSRV1 started task runs under
//*   EJBROLE  ...zosConnectAccess: every caller needs READ
//*   STARTED  maps started task ZCSRV1 to user ZCSTC
//*   DATASET  ZLAB.** protected, UACC(NONE)
//* EJBROLE and STARTED are RACLISTed: REFRESH makes changes active.
//*--------------------------------------------------------------------
//RACF     EXEC PGM=IKJEFT01
//SYSTSPRT DD SYSOUT=*
//SYSTSIN  DD *
  ADDUSER ZLABUSR NAME('LAB SYSPROG') DFLTGRP(SYS1) PASSWORD(LAB2026) +
          SPECIAL
  ADDGROUP ZCINVOKE
  ADDGROUP ZCADMIN
  ADDUSER APIUSER  NAME('API TEST USER') DFLTGRP(ZCINVOKE) +
          PASSWORD(LAB2026)
  ADDUSER APIADMIN NAME('API ADMIN') DFLTGRP(ZCADMIN) PASSWORD(LAB2026)
  ADDUSER NOROLE   NAME('NO EJBROLE') DFLTGRP(SYS1) PASSWORD(LAB2026)
  CONNECT NOROLE GROUP(ZCINVOKE)
  ADDUSER ZCSTC    NAME('ZCSRV1 STC') DFLTGRP(SYS1) PASSWORD(LAB2026)
  RDEFINE EJBROLE BBGZDFLT.zos.connect.access.roles.zosConnectAccess +
          UACC(NONE)
  PERMIT BBGZDFLT.zos.connect.access.roles.zosConnectAccess +
         CLASS(EJBROLE) ID(ZCINVOKE ZCADMIN) ACCESS(READ)
  PERMIT BBGZDFLT.zos.connect.access.roles.zosConnectAccess +
         CLASS(EJBROLE) ID(NOROLE) ACCESS(NONE)
  RDEFINE STARTED ZCSRV1.* STDATA(USER(ZCSTC) GROUP(SYS1))
  ADDSD 'ZLAB.**' UACC(NONE)
  PERMIT 'ZLAB.**' ID(ZLABUSR ZCSTC) ACCESS(ALTER)
  SETROPTS RACLIST(EJBROLE STARTED) REFRESH
  LISTUSER APIUSER
/*
