# Running the lab on real z/OS (IBM Z Xplore)

**Before you start:** complete the IBM Z Xplore Fundamentals and Concepts badges first.
These exercises are only for learners who have earned the Concepts badge, and IBM Z Xplore's
Terms of Use apply. Keep to small, one-off jobs like these.

| Day | Job | What it shows | Expected result |
|---|---|---|---|
| 1 | `jcl/DAY1.jcl` | IEBGENER copy and IDCAMS LISTCAT | CC 0000 |
| 2 | `jcl/DAY2BAD.jcl` | COBOL LOANSUM rejects the bad record instead of abending | CC 0004, `LOANSUM REJECTED LN000003` |
| 2 | `jcl/DAY2GD.jcl` | COBOL LOANSUM on clean data | CC 0000, `TOTAL LOANS 00000518105` |
| 5 | `jcl/DAY5.jcl` | REXX LOANCHK validates data in TSO batch | `LOANCHK BAD RECORD 3` |
| 7 | `jcl/DAY7BAD.jcl` | HLASM LOANCALC (ASMA90 + IEWL) hits the bad packed field | ABEND S0C7 |
| 7 | `jcl/DAY7GD.jcl` | HLASM LOANCALC on clean data | CC 0000, `TOTAL LOANS 00000518105` |
| 7 | `../day7/zxplore/DB2PRACT.sql` | Db2 catalog queries | Rows from SYSIBM tables |

All members (data, COBOL, REXX, HLASM) go into one existing library, `Z67944.SOURCE` (PDSE, FB 80), so no new data sets are allocated.

The real job output is saved in `evidence/` (and `../day7/evidence/zxplore-*.txt`).
