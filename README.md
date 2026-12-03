# z/OS Connect & IMS Systems Programmer Lab

A hands-on z/OS systems programming lab focused on IBM IMS and z/OS Connect - the kind of work done by Mainframe & Database Services teams that support banking-scale transaction systems. Most of the lab runs on an ordinary Windows, Linux or Mac PC with Python and Bash, using a simulated z/OS stack; selected exercises are designed to run on real z/OS through [IBM Z Xplore](https://www.ibm.com/z/resources/zxplore). Over seven days you install, configure, secure, patch, deploy, monitor, tune and troubleshoot IMS, z/OS Connect, CICS, MQ and Db2, then handle System Automation, Parallel Sysplex failover and Assembler dump analysis, working realistic on-call incidents end to end:

```
REST client ─▶ z/OS Connect (ZCSRV1) ─▶ IMS IMSA  (CUSTDB, transactions ACCTINQ / CUSTLST, COBOL)
                │ RACF security         CICS CICSA (ACCTUPD transfer, COBOL) ─▶ DB2 DSNA audit + MQ QM01 events
                │ TLS, metrics          SMP/E-managed product level (HZCL300 + PTFs)
                └ Sysplex Distributor ─▶ SYSA / SYSB, CF01 / CF02     watched by Omegamon, run by System Automation
```

| Day | Topic | Role requirements |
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

## Prerequisites

- **IBM Z Xplore Concepts badge (required).** Earn the IBM Z Xplore Fundamentals and Concepts badges before starting this lab. The real z/OS exercises assume you have completed them, and IBM Z Xplore's Terms of Use apply to all work done on its systems. Sign up free at https://www.ibm.com/z/resources/zxplore.
- Python 3 and Bash (Git Bash, MSYS2 or WSL on Windows).
- Git, plus the GitHub CLI (`gh`) if you want the scripts to open pull requests.

## Author's IBM Z Xplore badges

- [IBM Z Xplore - Concepts](https://www.credly.com/badges/e7149346-9b78-4f28-aed1-4855e8522ba0/public_url)
- [IBM Z Xplore - Advanced](https://www.credly.com/badges/615b3bf8-6326-41aa-a46f-4f7984e9947b/public_url)

## Real z/OS vs simulated

| Part | Where it runs |
|---|---|
| Day 1 z/OS foundations (data sets, JCL, utilities) | Real z/OS - IBM Z Xplore (Dec 2026) |
| Day 2 IMS and COBOL | COBOL batch: Real z/OS - IBM Z Xplore (Dec 2026); IMS: simulated on PC |
| Day 3 z/OS Connect, CICS, MQ | Simulated on PC |
| Day 4 SMP/E and change control | Simulated on PC |
| Day 5 operations, monitoring, on-call | REXX automation: Real z/OS - IBM Z Xplore (Dec 2026); on-call drills: simulated on PC |
| Day 6 z/OS architecture and performance | Simulated on PC |
| Day 7 System Automation and Parallel Sysplex | Simulated on PC |
| Day 7 Assembler (LOANCALC, real S0C7) | Real z/OS - IBM Z Xplore (Dec 2026) |
| Day 7 Db2 | Simulated on PC |

Real z/OS jobs, source and output: [`zxplore/`](zxplore/).

This is an independent learning project. It is not affiliated with or endorsed by IBM.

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
