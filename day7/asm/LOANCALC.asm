*---------------------------------------------------------------------*
* LOANCALC - total the loan amounts in a sequential file              *
*   INDD : FB 80  cols 1-8 loan id, cols 9-15 amount (zoned decimal)  *
*   OUTDD: FB 80  one line "TOTAL LOANS nnnnnnnnnnn"                   *
* A left-justified amount (trailing blank) gives an invalid packed    *
* sign and the AP instruction abends S0C7 - that is the drill.        *
*---------------------------------------------------------------------*
LOANCALC CSECT
LOANCALC AMODE 24
LOANCALC RMODE 24
         YREGS
         STM   R14,R12,12(R13)    save caller's registers
         BALR  R12,0              establish base register
         USING *,R12
         ST    R13,SAVE+4         chain save areas
         LA    R2,SAVE
         ST    R2,8(,R13)
         LR    R13,R2
         OPEN  (INDCB,(INPUT),OUTDCB,(OUTPUT))
LOOP     GET   INDCB,INREC        read next record (EOF -> EOF)
         PACK  PAMT,INAMT         zoned -> packed
         AP    PTOTAL,PAMT        add to running total  <- S0C7 here
         AP    PCOUNT,=P'1'
         B     LOOP
EOF      MVC   OUTREC,BLANKS
         MVC   OUTLBL,=CL12'TOTAL LOANS '
         UNPK  OUTTOT,PTOTAL      packed -> zoned
         OI    OUTTOT+L'OUTTOT-1,X'F0'  make last digit printable
         PUT   OUTDCB,OUTREC
         CLOSE (INDCB,,OUTDCB)
         L     R13,SAVE+4
         LM    R14,R12,12(R13)
         SR    R15,R15            RC=0
         BR    R14
*---------------------------------------------------------------------*
INDCB    DCB   DSORG=PS,MACRF=GM,DDNAME=INDD,EODAD=EOF,RECFM=FB,LRECL=80
OUTDCB   DCB   DSORG=PS,MACRF=PM,DDNAME=OUTDD,RECFM=FB,LRECL=80
SAVE     DS    18F
INREC    DS    0CL80
INID     DS    CL8
INAMT    DS    CL7
         DS    CL65
PAMT     DS    PL4
PTOTAL   DC    PL6'0'
PCOUNT   DC    PL3'0'
OUTREC   DS    0CL80
OUTLBL   DS    CL12
OUTTOT   DS    CL11
         DS    CL57
BLANKS   DC    CL80' '
         LTORG
         END   LOANCALC
