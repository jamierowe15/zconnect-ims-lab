      *----------------------------------------------------------------*
      * LOANSUM - Day 2 companion: total loan amounts in COBOL.        *
      * Validates each amount with IS NUMERIC instead of abending, so  *
      * the bad record that causes S0C7 in LOANCALC is rejected here.  *
      *----------------------------------------------------------------*
       IDENTIFICATION DIVISION.
       PROGRAM-ID. LOANSUM.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT LOAN-FILE ASSIGN TO INDD.
       DATA DIVISION.
       FILE SECTION.
       FD  LOAN-FILE RECORDING MODE F.
       01  LOAN-REC.
           05  LOAN-ID          PIC X(8).
           05  LOAN-AMT         PIC 9(7).
           05  FILLER           PIC X(65).
       WORKING-STORAGE SECTION.
       01  WS-EOF               PIC X     VALUE 'N'.
       01  WS-COUNT             PIC 9(5)  VALUE 0.
       01  WS-BAD               PIC 9(5)  VALUE 0.
       01  WS-TOTAL             PIC 9(11) VALUE 0.
       PROCEDURE DIVISION.
           OPEN INPUT LOAN-FILE
           PERFORM UNTIL WS-EOF = 'Y'
              READ LOAN-FILE
                 AT END MOVE 'Y' TO WS-EOF
                 NOT AT END
                    IF LOAN-AMT IS NUMERIC
                       ADD LOAN-AMT TO WS-TOTAL
                       ADD 1 TO WS-COUNT
                    ELSE
                       ADD 1 TO WS-BAD
                       DISPLAY 'LOANSUM REJECTED ' LOAN-ID
                    END-IF
              END-READ
           END-PERFORM
           CLOSE LOAN-FILE
           DISPLAY 'LOANSUM RECORDS ' WS-COUNT ' REJECTED ' WS-BAD
           DISPLAY 'LOANSUM TOTAL LOANS ' WS-TOTAL
           IF WS-BAD > 0
              MOVE 4 TO RETURN-CODE
           END-IF
           GOBACK.
