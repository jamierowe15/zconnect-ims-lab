       IDENTIFICATION DIVISION.
       PROGRAM-ID. ACCTUPD.
      *----------------------------------------------------------------
      * ACCTUPD - CICS program: transfer money between two accounts,
      *           called through z/OS Connect as
      *           POST /banking/v1/transfers
      *
      * Lab interface (stands in for EXEC CICS LINK ... COMMAREA):
      *   stdin line 1 = COMMAREA in   (copybook XFERCA)
      *   stdout       = COMMAREA out  (same copybook)
      * The program only decides; the CICS region applies the new
      * balances to IMS and writes the DB2 audit row in one unit of
      * work (all or nothing).
      *----------------------------------------------------------------
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-LINE                 PIC X(200).
           COPY XFERCA.
       PROCEDURE DIVISION.
       MAIN-PARA.
           ACCEPT WS-LINE
           MOVE WS-LINE TO XFER-COMMAREA
           MOVE SPACES TO XF-MESSAGE
           MOVE ZERO TO XF-NEW-FROM-BAL XF-NEW-TO-BAL
           EVALUATE TRUE
               WHEN XF-AMOUNT IS NOT NUMERIC
                   MOVE 12 TO XF-RETURN-CODE
                   MOVE 'INVALID AMOUNT' TO XF-MESSAGE
               WHEN XF-AMOUNT NOT > ZERO
                   MOVE 12 TO XF-RETURN-CODE
                   MOVE 'AMOUNT MUST BE POSITIVE' TO XF-MESSAGE
               WHEN XF-FROM-ACCT = XF-TO-ACCT
                   MOVE 12 TO XF-RETURN-CODE
                   MOVE 'FROM AND TO ACCOUNTS ARE THE SAME'
                       TO XF-MESSAGE
               WHEN XF-FROM-STATUS NOT = 'A' OR XF-TO-STATUS NOT = 'A'
                   MOVE 08 TO XF-RETURN-CODE
                   MOVE 'ACCOUNT NOT ACTIVE' TO XF-MESSAGE
               WHEN XF-FROM-BAL IS NOT NUMERIC
                    OR XF-TO-BAL IS NOT NUMERIC
                   DISPLAY 'ABEND=ASRA'
                   DISPLAY 'ACCTUPD BALANCE NOT NUMERIC'
                   STOP RUN
               WHEN XF-FROM-BAL < XF-AMOUNT
                   MOVE 08 TO XF-RETURN-CODE
                   MOVE 'INSUFFICIENT FUNDS' TO XF-MESSAGE
               WHEN OTHER
                   COMPUTE XF-NEW-FROM-BAL = XF-FROM-BAL - XF-AMOUNT
                   COMPUTE XF-NEW-TO-BAL   = XF-TO-BAL + XF-AMOUNT
                   MOVE 00 TO XF-RETURN-CODE
                   MOVE 'TRANSFER COMPLETE' TO XF-MESSAGE
           END-EVALUATE
           DISPLAY XFER-COMMAREA
           STOP RUN.
