//ZLDAY2B JOB ,'DAY2 COBOL'
//*  Day 2 - compile, link and run LOANSUM (COBOL) against LOANSBAD
//*  If IGYWCLG is not found, use the compile JCL from your Z Xplore
//*  COBOL challenge and keep the COBOL.SYSIN and GO.INDD lines.
//CLG      EXEC IGYWCLG
//COBOL.SYSIN DD DISP=SHR,DSN=Z67944.SOURCE(LOANSUM)
//GO.INDD  DD DISP=SHR,DSN=Z67944.SOURCE(LOANSBAD)
