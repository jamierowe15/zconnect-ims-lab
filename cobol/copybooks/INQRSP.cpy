      *----------------------------------------------------------------
      * INQRSP   - output message from ACCTINQ (68 bytes)
      *            RSP-RETURN-CODE 00 ok, 04 not found, 08 closed,
      *            12 error
      *----------------------------------------------------------------
       01  INQ-RESPONSE.
           05  RSP-RETURN-CODE     PIC 9(2).
           05  RSP-MESSAGE         PIC X(40).
           05  RSP-ACCT-NO         PIC X(10).
           05  RSP-ACCT-TYPE       PIC X(3).
           05  RSP-BALANCE         PIC S9(9)V99 SIGN LEADING SEPARATE.
           05  RSP-STATUS          PIC X(1).
