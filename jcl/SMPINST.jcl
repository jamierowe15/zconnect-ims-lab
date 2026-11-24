//SMPINST  JOB (ZLAB),'INSTALL ZCON BASE',CLASS=A,MSGCLASS=X
//*--------------------------------------------------------------------
//* Install the z/OS Connect (lab) base FUNCTION HZCL300:
//* RECEIVE it into the global zone, APPLY it to the target libraries
//* (SBAQLIB, which the server runs from) and ACCEPT it into the DLIBs.
//*--------------------------------------------------------------------
//SMPE     EXEC PGM=GIMSMP
//SMPOUT   DD SYSOUT=*
//SMPCNTL  DD *
  SET BOUNDARY(GLOBAL).
  RECEIVE SELECT(HZCL300).
  SET BOUNDARY(ZLABT).
  APPLY SELECT(HZCL300).
  SET BOUNDARY(ZLABD).
  ACCEPT SELECT(HZCL300).
/*
