//SMPPTF   JOB (ZLAB),'ZCON MAINTENANCE',CLASS=A,MSGCLASS=X
//*--------------------------------------------------------------------
//* Day 4: apply the maintenance planned in change CHG0001.
//*   1. RECEIVE the PTFs and HOLDDATA
//*   2. APPLY CHECK first: a dry run that lists requisites and HOLDs
//*   3. APPLY UI90001 + UI90002 (no holds)
//*   4. APPLY UI90003 with BYPASS(HOLDSYSTEM) - only because the change
//*      record plans the server restart the HOLD asks for
//* Do NOT ACCEPT yet: test first; ACCEPT is in SMPACC.
//*--------------------------------------------------------------------
//SMPE     EXEC PGM=GIMSMP
//SMPOUT   DD SYSOUT=*
//SMPCNTL  DD *
  SET BOUNDARY(GLOBAL).
  RECEIVE SELECT(UI90001 UI90002 UI90003).
  RECEIVE HOLDDATA.
  SET BOUNDARY(ZLABT).
  APPLY CHECK SELECT(UI90003) GROUPEXTEND BYPASS(HOLDSYSTEM).
  APPLY SELECT(UI90001 UI90002).
  APPLY SELECT(UI90003) BYPASS(HOLDSYSTEM).
  LIST SYSMODS.
/*
