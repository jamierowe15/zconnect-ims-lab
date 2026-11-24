      *----------------------------------------------------------------
      * ACCTSEG  - IMS ACCOUNT segment (40 bytes). Must match the DBD
      *            ims/CUSTDB.dbd: ACCTNO 1-10, ACCTTYPE 11-13,
      *            BALANCE 14-25, STATUS 26, OPENED 27-36.
      *----------------------------------------------------------------
       01  ACCOUNT-SEGMENT.
           05  ACCT-NO             PIC X(10).
           05  ACCT-TYPE           PIC X(3).
           05  ACCT-BALANCE        PIC S9(9)V99 SIGN LEADING SEPARATE.
           05  ACCT-STATUS         PIC X(1).
           05  ACCT-OPENED         PIC X(10).
           05  FILLER              PIC X(4).
