# Day 7 on real z/OS (IBM Z Xplore)

**Before you start:** complete the IBM Z Xplore Fundamentals and Concepts badges first. These exercises are only for learners who have earned the Concepts badge, and IBM Z Xplore's Terms of Use apply.

These two parts run on a real mainframe, so they are real z/OS experience, not simulation.
Your Z Xplore user ID is assumed to be **Z67944** (set `ZX_USER=...` before building to change it).

## Assembler - LOANCALC (real S0C7)
1. In VS Code (Zowe Explorer), create two PDS data sets, both FB 80:
   `Z67944.DAY7.SOURCE` and `Z67944.DAY7.DATA`.
2. Upload `day7/asm/LOANCALC.asm` as member **LOANCALC** in DAY7.SOURCE.
3. Upload `LOANSBAD.txt` as member **LOANSBAD** and `LOANSGD.txt` as **LOANSGD** in DAY7.DATA.
4. Submit `LOANCALC.jcl`. The GO step should abend **S0C7**.
5. In the job output, find the PSW, ILC and the failing offset; compare with the real
   assembly listing (SYSPRINT of the C step). Note how it differs from the simplified one.
6. Change G.INDD to member LOANSGD, resubmit, expect RC=0 and `TOTAL LOANS 00000518105`.
7. Paste the key lines (abend, PSW, offset you worked out, RC=0 total) into
   `day7/evidence/zxplore-asm.txt`.

If `ASMACLG` is not found, take the assemble/bind/run JCL from your Z Xplore ASM challenge
and keep the SYSIN / INDD / OUTDD / SYSUDUMP DD statements from `LOANCALC.jcl`.

## Db2 - catalog queries
1. Open your Z Xplore Db2 challenge and use its SQL execution method.
2. Run the queries in `DB2PRACT.sql` (all read-only).
3. Paste results into `day7/evidence/zxplore-db2.txt`, with one line on what CARDF,
   STATSTIME, VALID and OPERATIVE tell a systems programmer.

If your Z Xplore account doesn't have a Db2 or ASM challenge, skip that part - the checklist
marks these as WARN, not FAIL.
