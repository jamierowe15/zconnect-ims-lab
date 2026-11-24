//SMPACC   JOB (ZLAB),'ACCEPT ZCON PTFS',CLASS=A,MSGCLASS=X
//*--------------------------------------------------------------------
//* Day 4: after testing in DEV and QAT, ACCEPT makes the PTFs the new
//* "known good" level in the distribution libraries. After this they
//* can no longer be RESTOREd, so run REPORT ERRSYSMODS first.
//*--------------------------------------------------------------------
//SMPE     EXEC PGM=GIMSMP
//SMPOUT   DD SYSOUT=*
//SMPCNTL  DD *
  SET BOUNDARY(GLOBAL).
  RECEIVE HOLDDATA.
  REPORT ERRSYSMODS.
  SET BOUNDARY(ZLABD).
  ACCEPT SELECT(UI90001 UI90002 UI90003).
/*
