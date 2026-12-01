# z/OS Connect & IMS Systems Programmer Lab

A hands-on lab built around the TD **z/OS Connect Systems Programmer**
posting (Sr z/Connect & IMS, Mainframe & Database Services, R_1503932). It runs
on an ordinary Windows, Linux or Mac PC with Python: no mainframe needed. Over
six days you install, configure, secure, patch, deploy, monitor, tune and
troubleshoot a simulated z/OS stack:

```
REST client ─▶ z/OS Connect (ZCSRV1) ─▶ IMS IMSA  (CUSTDB, transactions ACCTINQ / CUSTLST, COBOL)
                │ RACF security         CICS CICSA (ACCTUPD transfer, COBOL) ─▶ DB2 DSNA audit + MQ QM01 events
                │ TLS, metrics          SMP/E-managed product level (HZCL300 + PTFs)
                └ Sysplex Distributor ─▶ SYSA / SYSB, CF01 / CF02     watched by Omegamon, run by System Automation
```

| Day | Topic | Posting requirements |
|---|---|---|
| 1 | z/OS foundations: data sets, JCL/JES, RACF, ABEND codes, Assembler | R01-R04 |
| 2 | IMS DB (DL/I) and IMS TM, COBOL online + batch, DB2 | R05-R08 |
| 3 | z/OS Connect: services, OpenAPI, copybook mapping, security, TLS; CICS; MQ; TCP/IP | R09-R14 |
| 4 | SMP/E install and maintenance (PTFs, HOLDs, RESTORE), change records, DEV→QAT→PROD | R15-R18 |
| 5 | Omegamon, System Automation, Parallel Sysplex, eight on-call drills, runbooks | R19-R23 |
| 6 | z/OS architecture (address spaces, PARMLIB, IPL, APF, SMF) and performance (WLM, bottlenecks, capacity), three more drills | R24-R27 |

`REQUIREMENTS.md` maps every requirement to files and tests; CI checks it on
every pull request. Each day has a guide in `docs/` with exercises and a
checkpoint list.

## Quick start

Needs **Python 3.9+** and **Git**. Optional: **GnuCOBOL** (`cobc`) to compile
the COBOL locally (without it, each program runs a Python twin that CI proves
identical), and **openssl** for HTTPS (Git for Windows includes it).

```bash
python -m zlab init            # build the simulated system (about a second)
python -m zlab demo            # tour: IMS, CICS transfer, security, DB2, MQ, Omegamon
python -m zlab help            # every command
python -m unittest discover -s tests -t .
```

Everything the lab creates lives in `.zos/` (ignored by Git).
`python -m zlab reset` removes it.

## A taste

```bash
python -m zlab jcl submit jcl/INTCALC.jcl                       # IMS BMP + COBOL batch, COND and IF
python -m zlab ims "/DIS TRAN ALL"
python -m zlab zcee start
python -m zlab zcee call POST /banking/v1/transfers '{"fromAccount":"1000000002","toAccount":"1000000001","amount":25}'
python -m zlab smpe "SET BDY(ZLABT). APPLY CHECK SELECT(UI90003) GROUPEXTEND."
python -m zlab drill start 2                                     # you're paged: IMS transaction stopped
python -m zlab perf enable && python -m zlab perf run && python -m zlab perf report   # where is the time going?
```

## Layout

```
zlab/          the simulator (Python standard library only): datasets, jcl, racf, hlasm, ims,
               db2, copybook, programs, zosconnect, cics, mq, smpe, deploy, omegamon,
               sysauto, sysplex, drills, zos, smf, perf, cli
jcl/ asm/ cobol/ ims/ db2/     real-looking source: JCL, HLASM, COBOL + copybooks, DBD/PSB, SQL
zosconnect/    server.xml, services, OpenAPI        cics/  CSD        smpe/  MCS for FUNCTION + PTFs
change/        change-record template + CHG0001      monitoring/ sa/   situations, SA policy
parmlib/ wlm/ perf/   SYS1.PARMLIB members, WLM policy, performance model
runbooks/ oncall/   what to do when paged           docs/  day guides, architecture, developer guide
tests/         73 tests, one file per day            evidence/  output of an end-to-end run
```

## What's real and what's simulated

The **skills** are real: JCL, IDCAMS, return and ABEND codes, RACF commands
and rules, DL/I calls and status codes, COBOL copybooks, CEMT, MQSC, SMP/E
commands and flow, XCF commands, and the incident method. The **software**
is a teaching simulation. The COBOL is real (compiled by GnuCOBOL in CI), but
the IMS, CICS, z/OS Connect, SMP/E, Omegamon, WLM and RMF pieces are Python models, and
the product, PTF and APAR names are invented. `docs/real-zos.md` maps each
lab command to its real-z/OS equivalent, and explains how to practise on a
real mainframe for free with IBM Z Xplore.
