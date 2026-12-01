# Day 2: IMS (DB and TM), COBOL and DB2

**Goal:** understand how IMS stores data and runs transactions, read the
COBOL programs the API will call, and run the classic nightly batch pattern.

**Posting requirements covered:** R05 to R08.

## 1. IMS DB: a hierarchy, not tables

`ims/CUSTDB.dbd` defines the database as a tree of **segments**:

```
CUSTOMER   key CUSTNO (8)                     60 bytes
  └─ ACCOUNT   key ACCTNO (10)                40 bytes  = copybook ACCTSEG
       └─ TXN     key TXNSEQ (6)              50 bytes
```

Programs never see the whole database. They see the **PCB** in their
**PSB**: `ims/INQPSB.psb` gives ACCTINQ read-only access (`PROCOPT=G`) to
CUSTOMER and ACCOUNT. `ims/ACCTPSB.psb` gives full access (`PROCOPT=A`) for
the update programs.

## 2. DL/I calls and status codes

Every DL/I call returns a two-character status code, and good programs check
it after every call. Try them by hand (the lab's version of the DFSDDLT0 test
program):

```
python -m zlab ims dli ACCTPSB "GU CUSTOMER(CUSTNO=00000001)" "GNP ACCOUNT" "GNP ACCOUNT" "GNP ACCOUNT"
python -m zlab ims dli INQPSB "GHU ACCOUNT(ACCTNO=1000000001)" "REPL DATA=x"
python -m zlab ims dli ACCTPSB "REPL DATA=x"
```

| Code | Meaning | When you'll see it |
|---|---|---|
| (blank) | success | |
| GE | segment not found | GU for a missing key; GNP has no more children |
| GB | end of database | unqualified GN ran off the end |
| II | duplicate key on ISRT | |
| DJ | REPL/DLET with no hold | you used GU, not GHU |
| AM | not allowed by PROCOPT | REPL through a read-only PCB |
| DA | REPL tried to change the key | |

The **GU + GNP loop** (read a parent, then each child until GE) is the most
common IMS pattern. `py_custlst` in `zlab/ims.py` is that loop in about ten
lines.

## 3. IMS TM: transactions, queues, regions

`ims/system.json` defines transactions (code → program + PSB + class) and
MPP regions (which classes each region serves). An input message is queued
by transaction code, then scheduled into a free region.

```
python -m zlab ims "/DIS TRAN ALL"
python -m zlab ims "/DIS ACTIVE"
python -m zlab ims "/STO TRAN ACCTINQ"     # stop scheduling: messages pile up
python -m zlab ims "/DIS Q"
python -m zlab ims "/STA TRAN ACCTINQ"     # queued messages run now
```

When a program abends, IMS **stops the transaction** so one bad message
can't crash every region. The message goes to the suspend queue
(`python -m zlab ims suspended ACCTINQ`). `/STA TRAN` requeues it, so fix
the cause first or it abends again. That's on-call drill 2.

## 4. COBOL

Read `cobol/ACCTINQ.cbl` with `cobol/copybooks/INQREQ.cpy`, `ACCTSEG.cpy`
and `INQRSP.cpy` next to it. Things to notice:

- Fixed format: columns 1-6 sequence, 7 indicator (`*` = comment), 8-72 code.
- `COPY INQREQ.` pulls in the copybook: the shared record layout. z/OS
  Connect uses the **same copybooks** to build its JSON mapping (Day 3).
- `PIC S9(9)V99 SIGN LEADING SEPARATE` = 9 integer digits, 2 implied decimals,
  sign as its own character, 12 bytes. Money is never floating point.
- `IF ACCT-BALANCE IS NOT NUMERIC`: the check that prevents a real S0C7.

```
python -m zlab layout ACCTSEG        # offsets and lengths, handy when reading dumps
python -m zlab jcl submit jcl/COBCOMP.jcl
```

COBCOMP compiles with GnuCOBOL if it's installed (`cobc`); otherwise each
program is linked to its **Python twin** in `zlab/programs.py`. CI on GitHub
always compiles the real COBOL and checks that the twins give byte-for-byte
the same output (`tests/test_day2.py`, class `TwinParity`).

On a real system, the IMS program would `CALL 'CBLTDLI'` itself. In the lab
the region does the GU and hands the segment to the program on stdin, which
keeps the COBOL short and portable. The header comment in each program says so.

## 5. Batch: extract → process → apply

`jcl/INTCALC.jcl` is the shape of most nightly batch:

1. **CLEANUP**: IDCAMS DELETE + `SET MAXCC=0` (rerunnable).
2. **UNLOAD** (IMS BMP): GN loop over ACCOUNT segments → temporary `&&ACCTS`.
3. **CALC** (COBOL INTCALC): monthly interest for active savings accounts.
   Control totals go to SYSOUT; operations check them.
4. **APPLY** (IMS BMP, only `IF (CALC.RC = 0)`): GHU + REPL each balance,
   ISRT a TXN segment, and commit (CHKP) every 2 updates so a failure late
   in the run doesn't undo everything.

```
python -m zlab jcl submit jcl/INTCALC.jcl
python -m zlab ds print ZLAB.INTEREST.MONTHLY
python -m zlab ims dli ACCTPSB "GU ACCOUNT(ACCTNO=1000000001)" "GNP TXN" "GNP TXN"
```

**Try it:** stop the database (`/STO DB CUSTDB`) and rerun. Which step fails,
with which ABEND, and why do the later steps not run?

## 6. DB2

DB2 sits next to IMS. The transfer API (Day 3) writes an audit row to
`BANK.TRANSFER_AUDIT` (`db2/ddl.sql`). What you mostly read is the SQLCODE:

```
python -m zlab db2 "SELECT * FROM BANK.TRANSFER_AUDIT"
python -m zlab db2 "SELECT * FROM BANK.NOPE"              # -204
```

0 ok, +100 no rows, -803 duplicate key, -811 more than one row for a
singleton SELECT, -204 no such table, -911 deadlock/timeout.

## Checkpoint

- [ ] I can draw CUSTDB and explain PSB, PCB and PROCOPT.
- [ ] I know GE, GB, II, DJ, AM without looking.
- [ ] I can explain why IMS stops a transaction after an abend.
- [ ] I can walk through INTCALC.jcl step by step, including COND and IF.
- [ ] `python -m unittest tests.test_day2` passes.
