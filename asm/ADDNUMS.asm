*---------------------------------------------------------------------*
* ADDNUMS  - add a table of fullwords with a BCT loop                 *
*            RC=0 if the total matches EXPECT, RC=8 if not.           *
*---------------------------------------------------------------------*
ADDNUMS  CSECT
         STM   R14,R12,12(R13)     save caller's registers
         SR    R2,R2               R2 = running total = 0
         LA    R3,TABLE            R3 -> first table entry
         L     R4,COUNT            R4 = number of entries (loop count)
LOOP     A     R2,0(,R3)           add the entry R3 points at
         LA    R3,4(,R3)           step to the next fullword
         BCT   R4,LOOP             R4 = R4-1; loop while not zero
         ST    R2,TOTAL            keep the result
         C     R2,EXPECT           compare with the expected total
         BNE   BAD
         WTO   'ADDNUMS: TOTAL MATCHES EXPECTED VALUE'
         SR    R15,R15             RC = 0
         B     EXIT
BAD      WTO   'ADDNUMS: TOTAL DOES NOT MATCH'
         LA    R15,8               RC = 8
EXIT     L     R14,12(,R13)        restore return address
         BR    R14                 back to the caller (z/OS)
TABLE    DC    F'100'
         DC    F'250'
         DC    F'-50'
         DC    F'700'
COUNT    DC    F'4'
EXPECT   DC    F'1000'
TOTAL    DS    F
         END   ADDNUMS
