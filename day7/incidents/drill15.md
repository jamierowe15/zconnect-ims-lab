# Drill 15 - Assembler - S0C7 dump analysis

Symptom: Nightly job LNTOTAL (program LOANCALC) abended S0C7.

Root cause: Record LN000003 had a left-justified amount "12345  ". PACK turned the trailing blank into sign nibble X'4' (PAMT = 12345004), which is not a valid packed sign, so AP PTOTAL,PAMT at offset 00003A raised a data exception.

Fix: Calculated the failing instruction from the dump: PSW 00007040 - ILC 6 = 0000703A; minus entry point 00007000 = offset 00003A, which the listing shows is AP PTOTAL,PAMT. INREC showed record LN000003. Corrected the amount to 0012345 and reran: RC=0, TOTAL LOANS 00000518105.

Prevention: The upstream job that builds the file should validate numeric fields (right-justified, zero-filled). LOANCALC could also test the field is numeric before AP and write bad records to an error file instead of abending.

Explain it in 3 minutes: The job abended S0C7, a data exception, which means a packed decimal field had an invalid digit or sign. In the dump, the PSW points to the instruction after the one that failed, so I subtracted the instruction length (6) to get 703A, then the load point 7000 to get offset 3A. The listing showed that's the AP that adds each loan to the total. The input record in INREC was LN000003, and its amount was left-justified with trailing blanks. PACK turned the last blank into a sign of 4 - valid signs are C, D or F - so the AP failed. I fixed the record to 0012345 and the rerun ended RC=0 with the correct total.
