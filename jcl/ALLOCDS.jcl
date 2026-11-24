//ALLOCDS  JOB (ZLAB),'DAY1 DATA SETS',CLASS=A,MSGCLASS=X,NOTIFY=&SYSUID
//*--------------------------------------------------------------------
//* Day 1: allocate, load, sort and list data sets.
//*   CLEANUP  IDCAMS DELETE so the job can be rerun (SET MAXCC=0
//*            hides the RC 8 you get when the data set isn't there)
//*   ALLOC    IEFBR14 does nothing; the DD statement does the work
//*   COPY     IEBGENER copies in-stream records into the data set
//*   SORT     sorts by customer number (columns 1-8)
//*   LIST     LISTCAT + PRINT to see what you made
//*--------------------------------------------------------------------
//CLEANUP  EXEC PGM=IDCAMS
//SYSPRINT DD SYSOUT=*
//SYSIN    DD *
  DELETE ZLAB.DAY1.CUSTLIST
  DELETE ZLAB.DAY1.SORTED
  SET MAXCC = 0
/*
//ALLOC    EXEC PGM=IEFBR14
//NEWDS    DD DSN=ZLAB.DAY1.CUSTLIST,DISP=(NEW,CATLG,DELETE),
//            SPACE=(TRK,(1,1)),DCB=(RECFM=FB,LRECL=80)
//COPY     EXEC PGM=IEBGENER
//SYSPRINT DD SYSOUT=*
//SYSIN    DD DUMMY
//SYSUT1   DD *
00000003 PRIYA NAIR          BRAMPTON
00000001 AMARA OKAFOR        TORONTO
00000004 DEVON CAMPBELL      NORTH YORK
00000002 LIAM TREMBLAY       MONTREAL
/*
//SYSUT2   DD DSN=ZLAB.DAY1.CUSTLIST,DISP=OLD
//SORT     EXEC PGM=SORT,COND=(0,NE)
//SYSOUT   DD SYSOUT=*
//SORTIN   DD DSN=ZLAB.DAY1.CUSTLIST,DISP=SHR
//SORTOUT  DD DSN=ZLAB.DAY1.SORTED,DISP=(NEW,CATLG,DELETE),
//            SPACE=(TRK,(1,1)),DCB=(RECFM=FB,LRECL=80)
//SYSIN    DD *
  SORT FIELDS=(1,8,CH,A)
/*
//LIST     EXEC PGM=IDCAMS
//SYSPRINT DD SYSOUT=*
//SYSIN    DD *
  LISTCAT LEVEL(ZLAB.DAY1)
  PRINT INDATASET(ZLAB.DAY1.SORTED) CHARACTER
/*
