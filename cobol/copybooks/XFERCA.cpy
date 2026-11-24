      *----------------------------------------------------------------
      * XFERCA   - COMMAREA for CICS program ACCTUPD (transfer).
      *            The same area goes in and comes back out.
      *----------------------------------------------------------------
       01  XFER-COMMAREA.
           05  XF-FROM-ACCT        PIC X(10).
           05  XF-TO-ACCT          PIC X(10).
           05  XF-AMOUNT           PIC S9(9)V99 SIGN LEADING SEPARATE.
           05  XF-FROM-BAL         PIC S9(9)V99 SIGN LEADING SEPARATE.
           05  XF-FROM-STATUS      PIC X(1).
           05  XF-TO-BAL           PIC S9(9)V99 SIGN LEADING SEPARATE.
           05  XF-TO-STATUS        PIC X(1).
           05  XF-RETURN-CODE      PIC 9(2).
           05  XF-MESSAGE          PIC X(40).
           05  XF-NEW-FROM-BAL     PIC S9(9)V99 SIGN LEADING SEPARATE.
           05  XF-NEW-TO-BAL       PIC S9(9)V99 SIGN LEADING SEPARATE.
