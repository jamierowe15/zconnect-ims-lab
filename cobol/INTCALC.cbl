       IDENTIFICATION DIVISION.
       PROGRAM-ID. INTCALC.
      *----------------------------------------------------------------
      * INTCALC - nightly batch: monthly interest on savings accounts.
      *   PARM     = annual rate in hundredths of a percent, e.g. 0150
      *              means 1.50% (the lab passes PARM on stdin)
      *   DD INFILE  = ACCOUNT segments unloaded from IMS (ACCTSEG)
      *   DD OUTFILE = one INTOUT record per savings account paid
      *   SYSOUT     = control totals (operations checks these)
      * A non-numeric balance abends S0C7, like a real data exception.
      *----------------------------------------------------------------
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT IN-FILE  ASSIGN TO INFILE
               ORGANIZATION IS LINE SEQUENTIAL
               FILE STATUS IS WS-IN-FS.
           SELECT OUT-FILE ASSIGN TO OUTFILE
               ORGANIZATION IS LINE SEQUENTIAL
               FILE STATUS IS WS-OUT-FS.
       DATA DIVISION.
       FILE SECTION.
       FD  IN-FILE.
       01  IN-REC                  PIC X(40).
       FD  OUT-FILE.
       01  OUT-REC                 PIC X(44).
       WORKING-STORAGE SECTION.
       01  WS-IN-FS                PIC X(2).
       01  WS-OUT-FS               PIC X(2).
       01  WS-EOF                  PIC X VALUE 'N'.
       01  WS-PARM                 PIC X(10).
       01  WS-RATE                 PIC 9(4) VALUE 0150.
       01  WS-READ                 PIC 9(7) VALUE 0.
       01  WS-PAID                 PIC 9(7) VALUE 0.
       01  WS-SKIPPED              PIC 9(7) VALUE 0.
       01  WS-TOTAL-INT            PIC S9(11)V99 VALUE 0.
       01  WS-INT                  PIC S9(9)V9(6).
       01  WS-DISP-TOTAL           PIC -(10)9.99.
           COPY ACCTSEG.
           COPY INTOUT.
       PROCEDURE DIVISION.
       MAIN-PARA.
           ACCEPT WS-PARM
           IF WS-PARM(1:4) IS NUMERIC
               MOVE WS-PARM(1:4) TO WS-RATE
           END-IF
           OPEN INPUT IN-FILE
           IF WS-IN-FS NOT = '00'
               DISPLAY 'INTCALC OPEN INFILE FAILED FS=' WS-IN-FS
               MOVE 12 TO RETURN-CODE
               STOP RUN
           END-IF
           OPEN OUTPUT OUT-FILE
           PERFORM UNTIL WS-EOF = 'Y'
               READ IN-FILE
                   AT END MOVE 'Y' TO WS-EOF
                   NOT AT END PERFORM PROCESS-ACCOUNT
               END-READ
           END-PERFORM
           CLOSE IN-FILE OUT-FILE
           MOVE WS-TOTAL-INT TO WS-DISP-TOTAL
           DISPLAY 'INTCALC RATE (BASIS PTS) : ' WS-RATE
           DISPLAY 'INTCALC RECORDS READ     : ' WS-READ
           DISPLAY 'INTCALC ACCOUNTS PAID    : ' WS-PAID
           DISPLAY 'INTCALC ACCOUNTS SKIPPED : ' WS-SKIPPED
           DISPLAY 'INTCALC TOTAL INTEREST   : ' WS-DISP-TOTAL
           IF WS-PAID = 0
               MOVE 4 TO RETURN-CODE
           END-IF
           STOP RUN.
       PROCESS-ACCOUNT.
           ADD 1 TO WS-READ
           MOVE IN-REC TO ACCOUNT-SEGMENT
           IF ACCT-BALANCE IS NOT NUMERIC
               DISPLAY 'ABEND=S0C7'
               DISPLAY 'INTCALC BAD BALANCE IN RECORD ' WS-READ
                   ' ACCT ' ACCT-NO
               STOP RUN
           END-IF
           IF ACCT-TYPE = 'SAV' AND ACCT-STATUS = 'A'
              AND ACCT-BALANCE > ZERO
               COMPUTE WS-INT ROUNDED =
                   ACCT-BALANCE * WS-RATE / 10000 / 12
               MOVE ACCT-NO      TO INT-ACCT-NO
               MOVE ACCT-BALANCE TO INT-OLD-BAL
               COMPUTE INT-INTEREST ROUNDED = WS-INT
               COMPUTE INT-NEW-BAL = ACCT-BALANCE + INT-INTEREST
               ADD INT-INTEREST TO WS-TOTAL-INT
               MOVE INT-RECORD TO OUT-REC
               WRITE OUT-REC
               ADD 1 TO WS-PAID
           ELSE
               ADD 1 TO WS-SKIPPED
           END-IF.
