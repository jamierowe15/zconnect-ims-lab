      *----------------------------------------------------------------
      * INTOUT   - one output record of batch job INTCALC (44 bytes)
      *----------------------------------------------------------------
       01  INT-RECORD.
           05  INT-ACCT-NO         PIC X(10).
           05  INT-OLD-BAL         PIC S9(9)V99 SIGN LEADING SEPARATE.
           05  INT-INTEREST        PIC S9(7)V99 SIGN LEADING SEPARATE.
           05  INT-NEW-BAL         PIC S9(9)V99 SIGN LEADING SEPARATE.
