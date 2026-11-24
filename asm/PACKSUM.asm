*---------------------------------------------------------------------*
* PACKSUM  - total account balances held in PACKED DECIMAL, the way   *
*            banking programs store money (no floating point!).       *
*            Prints the total, sets RC=0.                             *
*            Change BAL3 to DC C'12A' and rerun to see an S0C7.       *
*---------------------------------------------------------------------*
PACKSUM  CSECT
         STM   R14,R12,12(R13)
         ZAP   TOTAL,=P'0'         TOTAL = 0 (zero and add packed)
         AP    TOTAL,BAL1          add each balance (cents)
         AP    TOTAL,BAL2
         AP    TOTAL,BAL3
         CP    TOTAL,LIMIT         over the reporting limit?
         BH    OVER
         UNPK  OUTAMT,TOTAL        packed -> printable digits
         WTO   OUTLINE             print 'TOTAL CENTS=nnnnnnnnnnn'
         SR    R15,R15
         B     EXIT
OVER     WTO   'PACKSUM: TOTAL OVER LIMIT'
         LA    R15,4
EXIT     L     R14,12(,R13)
         BR    R14
BAL1     DC    PL6'125050'         $1,250.50
BAL2     DC    PL6'99999'          $999.99
BAL3     DC    PL6'-25049'         -$250.49 (a debit)
LIMIT    DC    PL6'100000000'
TOTAL    DS    PL6
OUTLINE  DS    0CL23
         DC    C'TOTAL CENTS='
OUTAMT   DC    CL11' '
         END   PACKSUM
