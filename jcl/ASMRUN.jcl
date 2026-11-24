//ASMRUN   JOB (ZLAB),'ASSEMBLE AND RUN',CLASS=A,MSGCLASS=X
//*--------------------------------------------------------------------
//* Day 1: assemble and run two Assembler programs. (Real JCL would
//* be ASMA90 + the binder + EXEC of the module; the lab's ASMRUN
//* does all three.) Expect RC=0 from both steps.
//*--------------------------------------------------------------------
//ADDNUMS  EXEC PGM=ASMRUN
//SYSIN    DD DSN=ZLAB.ASM.SOURCE(ADDNUMS),DISP=SHR
//SYSPRINT DD SYSOUT=*
//SYSOUT   DD SYSOUT=*
//PACKSUM  EXEC PGM=ASMRUN
//SYSIN    DD DSN=ZLAB.ASM.SOURCE(PACKSUM),DISP=SHR
//SYSPRINT DD SYSOUT=*
//SYSOUT   DD SYSOUT=*
