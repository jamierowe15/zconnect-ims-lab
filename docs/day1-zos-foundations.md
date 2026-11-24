# Day 1: z/OS foundations (data sets, JCL, RACF, ABENDs, Assembler)

**Goal:** be able to read and run JCL, explain what a return code or ABEND
means, and set up the RACF security that z/OS Connect needs.

**Posting requirements covered:** R01 to R04 (see `REQUIREMENTS.md`).

## 1. Data sets and the catalog

z/OS has no folders. Everything is a **data set** with a name like
`ZLAB.DAY1.CUSTLIST`: up to 44 characters, made of qualifiers of 1 to 8
characters that start with a letter or `# $ @`. The **catalog** records
where each one lives and its attributes:

| Attribute | Meaning | Lab examples |
|---|---|---|
| DSORG | PS = one sequential file, PO = partitioned (a library of *members*) | `ZLAB.JCL.CNTL` is PO |
| RECFM | FB = fixed-length records, VB = variable | almost everything here is FB |
| LRECL | record length in bytes | 80, the old punched-card width |

```
python -m zlab ds list ZLAB
python -m zlab ds members ZLAB.JCL.CNTL
python -m zlab ds print "ZLAB.JCL.CNTL(ALLOCDS)"
```

**Try it:** write a 90-character record into an LRECL=80 data set
(`zlab/datasets.py`, function `write`). What happens and why is that the
same as an S001 in real life?

## 2. JCL and JES

A job is a `JOB` card, then one or more `EXEC` steps, each with `DD`
statements. The key idea: **programs open DD names, not file names.** The JCL
connects `//SYSUT1 DD DSN=...` to the data the program reads. Change the JCL
and the same program runs against different data.

Read `jcl/ALLOCDS.jcl` from top to bottom, then run it:

```
python -m zlab jcl submit jcl/ALLOCDS.jcl
python -m zlab spool              # list recent jobs
python -m zlab spool JOB00005     # the full job log
```

Things to spot in the output:

- `IEF142I ... COND CODE 0000`: the step ran and its return code (RC).
- `IDC0001I ... HIGHEST CONDITION CODE WAS 8` from the DELETE of a data set
  that isn't there, followed by `SET MAXCC = 0`. This is the standard trick
  that makes a job rerunnable.
- `DISP=(NEW,CATLG,DELETE)`: create it; catalog it if the step ends well;
  delete it if the step abends.
- `COND=(0,NE)` on SORT: *skip this step if 0 is not equal to any earlier
  RC.* COND reads backwards, which is why many shops now use `IF (RC = 0) THEN`.

Return codes by convention: **0** fine, **4** warning, **8** error,
**12** severe, **16** disaster.

**Try it:**
1. Remove the `SET MAXCC = 0` line, rerun, and explain the new job RC.
2. Change `PGM=SORT` to `PGM=SORTX` and rerun. Read the S806 explanation.
3. Point `SORTIN` at a data set that doesn't exist. Why is that a JCL error
   (IEF212I) and not an ABEND?

## 3. ABEND codes

An ABEND (abnormal end) stops a step. `Sxxx` codes come from the system or
the hardware (hex); `Unnnn` come from programs or products such as IMS.

```
python -m zlab abend S0C7
python -m zlab abend S806
python -m zlab abend S322
```

The ones you'll meet most in this job: **S0C7** (bad packed data),
**S0C4** (bad address), **S806** (module not found), **S322** (CPU time,
usually a loop), **Sx37** (out of space), and in CICS **AEI0** and **ASRA**.

## 4. RACF security for z/OS Connect

Read `jcl/RACFDEF.jcl`, then:

```
python -m zlab racf "LISTUSER APIUSER"
python -m zlab racf "RLIST EJBROLE BBGZDFLT.zos.connect.access.roles.zosConnectAccess"
```

Rules this lab enforces, the same way RACF does:

- Every z/OS Connect caller needs **READ** on the EJBROLE profile
  `<prefix>.zos.connect.access.roles.zosConnectAccess`.
- A user's **own** access-list entry wins over their groups. `NOROLE` is in
  group ZCINVOKE (READ) but has `ACCESS(NONE)` for themself, so they get 403.
- EJBROLE is a **RACLISTed** class: RACF serves it from an in-memory copy.
  After a `PERMIT` nothing changes until `SETROPTS RACLIST(EJBROLE) REFRESH`.
  Forgetting that is a classic 2 a.m. mistake (on-call drill 1).
- Generic profiles: `ZLAB.**` covers every data set starting `ZLAB.`.
  The most specific profile wins.
- Violations are logged as `ICH408I` in SYSLOG:
  `python -m zlab syslog --grep ICH408I`

**Try it:** give `NOROLE` access properly (PERMIT, then REFRESH), and prove it
with `racf.check_access` or, on Day 3, with a real API call.

## 5. Assembler (an asset in the posting)

Systems programmers read Assembler far more than they write it: in product
exits, in dumps, and at the failing instruction. Open `asm/ADDNUMS.asm`.
Each line has a comment. Then:

```
python -m zlab asm asm/ADDNUMS.asm
python -m zlab jcl submit jcl/ASMRUN.jcl
```

`asm/PACKSUM.asm` adds money held in **packed decimal**: two digits per byte,
with the sign in the last half-byte (`C` = +, `D` = -). That's how COBOL
`COMP-3` fields store balances. Change `BAL3` to `DC C'12A'` and run it: you
get an **S0C7** at the `AP` instruction. Real S0C7s happen the same way:
someone puts characters into a numeric field.

The interpreter (`zlab/hlasm.py`) runs a teaching subset of instructions; the
list is at the top of that file.

## Checkpoint

- [ ] I can explain DSORG, RECFM, LRECL and DISP=(NEW,CATLG,DELETE).
- [ ] I can read a job log and say which step failed and why.
- [ ] I know why a PERMIT "didn't work" until REFRESH.
- [ ] I can explain what S0C7, S806 and S322 mean and what to check first.
- [ ] `python -m unittest tests.test_day1` passes.

**Interview line:** "I built a JES-style job runner and RACF model to practise:
COND vs IF, rerunnable jobs with IDCAMS, RACLIST REFRESH, generic profiles,
and how an S0C7 comes from packed-decimal data."
