<a id="readme-top"></a>

<!-- HERO:START -->
<div align="center">

<img src="docs/assets/banner.svg" alt="z/OS Connect and IMS Systems Programming Lab" width="100%">

# z/OS Connect & IMS Systems Programming Lab

**Build, patch, monitor and recover IMS and z/OS Connect - a hands-on systems programming lab, with real jobs run on an IBM mainframe.**

<!-- BADGES:START -->
[![CI](https://github.com/jamierowe15/zconnect-ims-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/jamierowe15/zconnect-ims-lab/actions/workflows/ci.yml) [![Day 7 self-test](https://github.com/jamierowe15/zconnect-ims-lab/actions/workflows/day7-selftest.yml/badge.svg)](https://github.com/jamierowe15/zconnect-ims-lab/actions/workflows/day7-selftest.yml) [![Real z/OS jobs](https://img.shields.io/badge/real%20z%2FOS%20jobs-6%20passed-0B6E4F)](zxplore/README.md) [![IBM Z Xplore](https://img.shields.io/badge/IBM%20Z%20Xplore-Concepts%20%2B%20Advanced-1F3864)](#-authors-ibm-z-xplore-badges) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
<!-- BADGES:END -->

[**Ran on a real IBM mainframe**](#-ran-on-a-real-ibm-mainframe) · [**Quick start**](#-quick-start) · [**Architecture**](#-architecture) · [**Repository layout**](#-repository-layout) · [**License**](#-license)

</div>
<!-- HERO:END -->



A hands-on z/OS systems programming lab focused on IBM IMS and z/OS Connect - the kind of work done by Mainframe & Database Services teams that support banking-scale transaction systems. Most of the lab runs on an ordinary Windows, Linux or Mac PC with Python and Bash, using a simulated z/OS stack; selected exercises were run on real z/OS through [IBM Z Xplore](https://www.ibm.com/z/resources/zxplore). Over seven days you install, configure, secure, patch, deploy, monitor, tune and troubleshoot IMS, z/OS Connect, CICS, MQ and Db2, then handle System Automation, Parallel Sysplex failover and Assembler dump analysis, working realistic on-call incidents end to end:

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

<!-- GLANCE:START -->
| 📅 **7 days** | 🖥️ **6 real z/OS jobs** | 🚨 **15 on-call drills** | ✅ **73 automated tests** |
|:---:|:---:|:---:|:---:|
| IMS · z/OS Connect · CICS · MQ · Db2 · SMP/E | JCL · COBOL · REXX · HLASM on IBM Z Xplore | Sysplex failover · Db2 locks · S0C7 · key rings | Linux + Windows in GitHub Actions |
<!-- GLANCE:END -->

<!-- TOC:START -->
<details>
<summary><b>Contents</b></summary>

- [Prerequisites](#-prerequisites)
- [Ran on a real IBM mainframe](#-ran-on-a-real-ibm-mainframe)
- [Architecture](#-architecture)
- [Author's IBM Z Xplore badges](#-authors-ibm-z-xplore-badges)
- [Real z/OS vs simulated](#-real-zos-vs-simulated)
- [Quick start](#-quick-start)
- [A taste](#-a-taste)
- [Layout](#-layout)
- [What's real and what's simulated](#-whats-real-and-whats-simulated)
- [Repository layout](#-repository-layout)
- [License](#-license)

</details>
<!-- TOC:END -->

<!-- polish:toc:start -->
## 📑 Contents

- [Prerequisites](#-prerequisites)
- [Ran on a real IBM mainframe](#-ran-on-a-real-ibm-mainframe)
- [Architecture](#-architecture)
- [Author's IBM Z Xplore badges](#-authors-ibm-z-xplore-badges)
- [Real z/OS vs simulated](#-real-zos-vs-simulated)
- [Quick start](#-quick-start)
- [A taste](#-a-taste)
- [Layout](#-layout)
- [What's real and what's simulated](#-whats-real-and-whats-simulated)
- [Repository layout](#-repository-layout)
- [License](#-license)
- [Roadmap](#-roadmap)
<!-- polish:toc:end -->

## ✅ Prerequisites

- **IBM Z Xplore Concepts badge (required).** Earn the IBM Z Xplore Fundamentals and Concepts badges before starting this lab. The real z/OS exercises assume you have completed them, and IBM Z Xplore's Terms of Use apply to all work done on its systems. Sign up free at https://www.ibm.com/z/resources/zxplore.
- Python 3 and Bash (Git Bash, MSYS2 or WSL on Windows).
- Git, plus the GitHub CLI (`gh`) if you want the scripts to open pull requests.

<!-- REAL-ZOS:START -->
## 🖥️ Ran on a real IBM mainframe

These programs were compiled or assembled and run on **real z/OS through IBM Z Xplore** (December 2026). The full job output for every run - JES log, JCL, messages and return codes - is saved in [`zxplore/evidence/`](zxplore/evidence/). Source and JCL are in [`zxplore/`](zxplore/).

| Day | Program | What it shows | Job | Result | Full output |
|---|---|---|---|---|---|
| 1 | JCL: IEBGENER + IDCAMS LISTCAT | Data sets, utilities, catalog | `JOB05105` | **CC 0000** | [day1-jcl.txt](zxplore/evidence/day1-jcl.txt) |
| 2 | COBOL LOANSUM (bad data) | Compile, link, run; rejects the invalid record instead of abending | `JOB05106` | **CC 0004** | [day2-cobol-bad.txt](zxplore/evidence/day2-cobol-bad.txt) |
| 2 | COBOL LOANSUM (clean data) | Correct total: 518,105 | `JOB05107` | **CC 0000** | [day2-cobol-good.txt](zxplore/evidence/day2-cobol-good.txt) |
| 5 | REXX LOANCHK (TSO batch) | Pre-run data validation automation flags record 3 | `JOB05109` | **CC 0004** | [day5-rexx.txt](zxplore/evidence/day5-rexx.txt) |
| 7 | HLASM LOANCALC (bad data) | Real S0C7 data exception - the drill 15 scenario on real z/OS | `JOB05110` | **ABEND S0C7** | [day7-asm-bad.txt](zxplore/evidence/day7-asm-bad.txt) |
| 7 | HLASM LOANCALC (clean data) | Assembled with ASMA90, bound with IEWL, correct total | `JOB05112` | **CC 0000** | [day7-asm-good.txt](zxplore/evidence/day7-asm-good.txt) |

### What the real system taught me
- **Column 72 matters.** Two Assembler source lines were exactly 72 characters long, so z/OS treated them as continuations (`ASMA144E`, then `OUTDCB` undefined). The bad assembly still ran and abended `S0C4`. Fix: keep every line within column 71, and stop the job if the assembly fails (`COND=(4,LT,ASM)`).
- **Procedures differ between systems.** `ASMACLG` doesn't exist on this system (`IEFC612I`), so the job calls the assembler (`ASMA90`) and binder (`IEWL`) directly.
- **Storage policy can refuse allocations.** New data sets were rejected by SMS/ACS, so all members live in an existing PDSE library instead.
- **Security is deliberate.** Running Db2's `DSNTEP2` returned `CSV025I ... USER UNAUTHORIZED`: it is RACF program-controlled for learner IDs, so Db2 stays in the simulated lab.
<!-- REAL-ZOS:END -->

<!-- ARCH:START -->
## 🏗️ Architecture

```mermaid
flowchart LR
  subgraph PC["Your PC: simulated z/OS (zlab)"]
    direction TB
    D1["Day 1 · z/OS foundations"] --> D2["Day 2 · IMS + COBOL"]
    D2 --> D3["Day 3 · z/OS Connect, CICS, MQ"]
    D3 --> D4["Day 4 · SMP/E + change control"]
    D4 --> D5["Day 5 · Operations + on-call"]
    D5 --> D6["Day 6 · Architecture + performance"]
    D6 --> D7["Day 7 · Automation, Sysplex, Db2, HLASM"]
  end
  subgraph ZX["Real z/OS: IBM Z Xplore"]
    direction TB
    J["JCL utilities"]
    C["COBOL batch"]
    R["REXX automation"]
    A["HLASM: real S0C7"]
  end
  D1 -.-> J
  D2 -.-> C
  D5 -.-> R
  D7 -.-> A
```
<!-- ARCH:END -->

## 👤 Author's IBM Z Xplore badges

- [IBM Z Xplore - Concepts](https://www.credly.com/badges/e7149346-9b78-4f28-aed1-4855e8522ba0/public_url)
- [IBM Z Xplore - Advanced](https://www.credly.com/badges/615b3bf8-6326-41aa-a46f-4f7984e9947b/public_url)

## 🖥️ Real z/OS vs simulated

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

## 🚀 Quick start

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

## 💻 A taste

```bash
python -m zlab jcl submit jcl/INTCALC.jcl                       # IMS BMP + COBOL batch, COND and IF
python -m zlab ims "/DIS TRAN ALL"
python -m zlab zcee start
python -m zlab zcee call POST /banking/v1/transfers '{"fromAccount":"1000000002","toAccount":"1000000001","amount":25}'
python -m zlab smpe "SET BDY(ZLABT). APPLY CHECK SELECT(UI90003) GROUPEXTEND."
python -m zlab drill start 2                                     # you're paged: IMS transaction stopped
python -m zlab perf enable && python -m zlab perf run && python -m zlab perf report   # where is the time going?
```

## 📁 Layout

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

## ⚖️ What's real and what's simulated

The **skills** are real: JCL, IDCAMS, return and ABEND codes, RACF commands
and rules, DL/I calls and status codes, COBOL copybooks, CEMT, MQSC, SMP/E
commands and flow, XCF commands, and the incident method. The **software**
is a teaching simulation. The COBOL is real (compiled by GnuCOBOL in CI), but
the IMS, CICS, z/OS Connect, SMP/E, Omegamon, WLM and RMF pieces are Python models, and
the product, PTF and APAR names are invented. `docs/real-zos.md` maps each
lab command to its real-z/OS equivalent, and explains how to practise on a
real mainframe for free with IBM Z Xplore.

<!-- LAYOUT:START -->
## 📁 Repository layout

| Path | What it holds |
|---|---|
| `zlab/` | The z/OS simulator (Python standard library only) |
| `zxplore/` | Programs, JCL and job output from the real z/OS runs (IBM Z Xplore) |
| `jcl/` | JCL for batch, IMS and maintenance jobs |
| `asm/` | HLASM source |
| `cobol/` | COBOL batch and online programs |
| `ims/` | IMS DBD/PSB definitions and system settings |
| `db2/` | Db2 DDL and SQL |
| `cics/` | CICS definitions |
| `zosconnect/` | z/OS Connect server.xml, services and OpenAPI |
| `smpe/` | SMP/E maintenance (FUNCTION + PTFs) |
| `change/` | Change records |
| `sa/` | System Automation policy |
| `monitoring/` | Monitoring situations |
| `parmlib/` | SYS1.PARMLIB members |
| `wlm/` | WLM policy |
| `perf/` | Performance model |
| `oncall/` | On-call drills and incident notes |
| `runbooks/` | Runbooks: what to do when paged |
| `day7/` | Day 7: System Automation, Parallel Sysplex, Db2, HLASM |
| `evidence/` | Output of the end-to-end lab runs |
| `docs/` | Day-by-day guides |
| `tests/` | Automated tests (run in GitHub Actions) |
| `scripts/` | Helper scripts |
| `zconnect-ims-day7.sh` | Day 7 self-executing script |
<!-- LAYOUT:END -->

<!-- LICENSE:START -->
## 📄 License

[MIT](LICENSE) © 2026 Jamie Rowe.

IBM, IBM Z, z/OS, IMS, CICS, Db2 and IBM Z Xplore are trademarks of International Business Machines Corporation. This is an independent learning project and is not affiliated with or endorsed by IBM.
<!-- LICENSE:END -->

<!-- polish:roadmap -->
## 🗺️ Roadmap

- [ ] Scheduled runs on z/OS with result history
- [ ] More automated recovery rules
- [ ] Dashboard for job and message trends

<!-- polish:footer:start -->
---

<p align="center">Built by <a href="https://github.com/jamierowe15">Jamie Rowe</a> · <a href="https://github.com/jamierowe15?tab=repositories">More projects</a> · <a href="#readme-top">Back to top ↑</a></p>
<!-- polish:footer:end -->
