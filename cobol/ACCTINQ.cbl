       IDENTIFICATION DIVISION.
       PROGRAM-ID. ACCTINQ.
      *----------------------------------------------------------------
      * ACCTINQ - IMS message processing program (MPP): account
      *           inquiry, called through z/OS Connect as
      *           GET /banking/v1/accounts/{acctNo}
      *
      * Lab interface (stands in for CALL 'CBLTDLI'):
      *   stdin line 1 = DL/I status code of GU ACCOUNT ('  ' or 'GE')
      *   stdin line 2 = input message      (copybook INQREQ)
      *   stdin line 3 = ACCOUNT segment    (copybook ACCTSEG)
      *   stdout       = output message     (copybook INQRSP)
      * Bad (non-numeric) balance data raises a simulated S0C7.
      *----------------------------------------------------------------
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-DLI-STATUS           PIC X(2).
       01  WS-LINE                 PIC X(200).
           COPY INQREQ.
           COPY ACCTSEG.
           COPY INQRSP.
       PROCEDURE DIVISION.
       MAIN-PARA.
           ACCEPT WS-DLI-STATUS
           ACCEPT WS-LINE
           MOVE WS-LINE TO INQ-REQUEST
           MOVE SPACES TO WS-LINE
           ACCEPT WS-LINE
           MOVE WS-LINE TO ACCOUNT-SEGMENT
           MOVE SPACES TO INQ-RESPONSE
           MOVE ZERO TO RSP-BALANCE
           MOVE INQ-ACCT-NO TO RSP-ACCT-NO
           EVALUATE TRUE
               WHEN WS-DLI-STATUS = 'GE'
                   MOVE 04 TO RSP-RETURN-CODE
                   MOVE 'ACCOUNT NOT FOUND' TO RSP-MESSAGE
               WHEN WS-DLI-STATUS NOT = SPACES
                   MOVE 12 TO RSP-RETURN-CODE
                   STRING 'IMS STATUS CODE ' WS-DLI-STATUS
                       DELIMITED BY SIZE INTO RSP-MESSAGE
               WHEN ACCT-BALANCE IS NOT NUMERIC
                   DISPLAY 'ABEND=S0C7'
                   DISPLAY 'ACCTINQ BALANCE NOT NUMERIC FOR ' ACCT-NO
                   STOP RUN
               WHEN OTHER
                   MOVE ACCT-TYPE    TO RSP-ACCT-TYPE
                   MOVE ACCT-BALANCE TO RSP-BALANCE
                   MOVE ACCT-STATUS  TO RSP-STATUS
                   IF ACCT-STATUS = 'C'
                       MOVE 08 TO RSP-RETURN-CODE
                       MOVE 'ACCOUNT IS CLOSED' TO RSP-MESSAGE
                   ELSE
                       MOVE 00 TO RSP-RETURN-CODE
                       MOVE 'OK' TO RSP-MESSAGE
                   END-IF
           END-EVALUATE
           DISPLAY INQ-RESPONSE
           STOP RUN.
