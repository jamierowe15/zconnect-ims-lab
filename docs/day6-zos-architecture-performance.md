# Day 6: z/OS architecture and performance analysis

**Goal:** know how z/OS is put together underneath IMS and z/OS Connect, and
be able to answer "why is it slow?" with numbers instead of guesses.

**Posting lines covered:** "an understanding of z/OS component and architecture",
"Performance analysis skills", "Exposure to ... z/OS Performance", and the
"WAS z/OS" part of the consulting sentence (R24 to R27).

## 1. Address spaces: what is actually running

```
python -m zlab zos "D A,L"
python -m zlab zos "D A,IMSA*"
```

Each started task (STC), batch job and TSO user has its own **address space**
(ASID): its own virtual storage, its own CPU accounting, its own service class.
What to recognise:

| Address space | What it is |
|---|---|
| `*MASTER*`, `PCAUTH`, `RASP`, `TRACE`, `XCFAS`, `GRS`, `WLM`, `SMF`, `CONSOLE` | z/OS itself; start at IPL |
| `JES2` | the job entry subsystem: queues, runs and prints batch jobs |
| `OMVS` | z/OS UNIX, which Liberty (and so z/OS Connect) runs on |
| `IMSA`, `IMSADLI`, `IMSADBRC`, `IMSAMPP1/2` | IMS control region, DL/I address space, DBRC, and one per message region |
| `DSNAMSTR`, `DSNADBM1`, `DSNADIST` | DB2: system services, database services, remote access |
| `CICSA` | the CICS region |
| `QM01MSTR`, `QM01CHIN` | MQ queue manager and channel initiator |
| `BBGZANGL` | the **Liberty angel**: lets unauthorized Liberty servers use authorized z/OS services (SAF/RACF, WLM, SMF) |
| `ZCSRV1` | the z/OS Connect server, a Liberty server |

**WAS z/OS and Liberty.** Classic WebSphere Application Server for z/OS splits
each server into a *controller* and one or more *servant* address spaces, with
WLM starting servants as load grows. Liberty, which z/OS Connect runs on, is one
address space per server and uses the angel for authorized services. Architects
ask "can it scale?": the answers are more servants (WAS), more Liberty servers
behind the Sysplex Distributor (z/OS Connect), more IMS regions, and CICS MAXTASKS.

## 2. PARMLIB and the IPL

An IPL (initial program load) is z/OS booting. Its configuration is in
`SYS1.PARMLIB`; `IEASYS00` says which other members to use:

```
python -m zlab zos parmlib list
python -m zlab zos parmlib show IEASYS00
python -m zlab zos parmlib show PROG00
python -m zlab zos "D IPLINFO"
```

| Member | Controls | See it with |
|---|---|---|
| `PROG00` | APF list and LINKLIST | `zos "D PROG,APF"`, `zos "D PROG,LNKLST"` |
| `SMFPRM00` | which SMF record types are written | `zos "D SMF"` |
| `IEFSSN00` | subsystems (JES2, DB2 DSNA, MQ QM01, IMSA) | `zos "D SSI"` |
| `BPXPRM00` | z/OS UNIX limits (processes, threads) that cap Liberty | `zos "D OMVS,O"` |
| `COMMND00` | commands issued at the end of IPL (`S ZCSRV1`) | |

**APF** (authorized program facility): code loaded from an APF library may run
authorized, as powerful as the operating system. So the list is short and
every change is a security-reviewed change. z/OS Connect needs its authorized
code library (`ZLAB.SBAQLIB` here) APF authorized, or the angel won't give it
SAF services and every call fails.

**Dynamic vs permanent** is the lesson that bites people:

```
python -m zlab zos "SETPROG APF,ADD,DSNAME=ZLAB.LOADLIB,SMS"   # works now...
python -m zlab zos ipl                                          # ...and is gone after the next IPL
```

A `SETPROG` changes the running system only. If PROGxx isn't updated as well,
the next IPL (often a weekend maintenance window) quietly undoes it. Always do
both, and run `zos parmlib check` before the IPL rather than finding out during it.

**LINKLIST**: where `EXEC PGM=` looks after STEPLIB/JOBLIB. A program found
nowhere gives an **S806**: look at STEPLIB, then `D PROG,LNKLST`.

## 3. SMF: the data behind every performance answer

```
python -m zlab smf list
python -m zlab smf dump 123 -n 3
python -m zlab smf dump 30 -n 5
python -m zlab perf batch
```

Type 30 is job/step accounting; type 123 is a z/OS Connect request record. In
the lab each 123 record splits the response time into **WAIT** (queued for an
IMS region or CICS task) and **EXEC** (running in it). Only the types in
`SMFPRM00` are written. **Try it:** remove `123` from SMFPRM00, IPL, run load,
and see `perf report` come back empty. That's what it's like when someone has
"tidied up" SMF.

## 4. WLM: goals, not knobs

```
python -m zlab perf wlm
```

The Workload Manager runs work to **goals** written in business terms:
`ONLINE_API` = 90% of requests within 300 ms, importance 1. Batch has a
lower-importance *velocity* goal. *Classification rules* decide which class each
piece of work lands in. The **performance index (PI)** says how a class is doing:
PI ≤ 1 means the goal is met, PI > 1 means it's missed. (Real WLM computes PI
from response-time buckets; the lab uses p90 ÷ goal, which behaves the same way.)

When the CPU is busy, WLM gives it to the most important work that's missing
its goal. Work in a class **as important as yours** competes with you as an
equal. That's why a looping task that lands in a high class is so damaging,
and why "every unknown started task goes to STCHIGH" is a bad rule.

## 5. Performance analysis, step by step

Turn on the performance model (transactions cost real time, capacity is real),
start the server, and generate load:

```
python -m zlab perf enable
python -m zlab zcee start
python -m zlab perf run                     # 24 requests/second, arriving at random, for 6 seconds
python -m zlab perf report                  # the last run (add --minutes N for a time window)
python -m zlab perf cpu --minutes 1
```

The report times are the **modelled mainframe** response (z/OS Connect + waiting
for a region + running in it). Your PC's own Python and file overhead is shown
on a separate line and never counted, so a slow laptop can't fake a slowdown.

Read the report in this order, every time:

1. **Is the goal met?** PI and %GOAL for ONLINE_API.
2. **Where does the time go?** If WAIT is large while EXEC is normal, you're
   short of servers (IMS regions, CICS tasks). If EXEC itself is slow, the
   work is short of CPU (or waiting on I/O or locks on a real system), and the
   queueing is a knock-on effect.
3. **Who's using the resource?** `perf cpu` and `zos "D A,L"`: which address
   space, in which service class.
4. **Change one thing, measure again.** Same load, same window length.

Experiments to run:

```
python -m zlab ims "/STO REGION 2"      # half the IMS capacity: watch WAIT and PI jump
python -m zlab perf run ; python -m zlab perf report
python -m zlab ims "/STA REGION 2"
python -m zlab perf capacity --growth 50     # how many regions for 50% more business? (uses the last perf run)
```

`perf capacity` uses **Little's law**: busy servers = arrival rate × service time.
At 24 tps × about 60 ms, about 1.5 regions are busy on average. Plan for about 70%
utilization, so 3 regions for growth. Edit `perf/model.json` (service times,
CPs, MAXTASKS, `rate_tps`) and watch the answers change. Try `perf run --rate 40`.

## 6. Drills 9 to 11

| # | Page | What it teaches |
|---|---|---|
| 9 | ONLINE_API PI 1.4 at lunchtime | WAIT-dominated response time means a capacity shortage; count the regions |
| 10 | every call HTTP 500 after the weekend IPL | APF list built from PROG00 at IPL; dynamic SETPROG plus a permanent PARMLIB fix; restart the server |
| 11 | LPAR 95% busy, online collapsing | EXEC-dominated response time means CPU starvation; find the address space, see the misclassification, RESET or cancel it |

```
python -m zlab drill start 9
```

## Checkpoint

- [ ] I can name the address spaces of IMS, DB2, MQ and z/OS Connect and say what each does.
- [ ] I can explain what the angel is for and why APF matters to it.
- [ ] I can explain dynamic vs permanent changes (SETPROG vs PROGxx) and why IPLs expose the difference.
- [ ] I can read a workload report: PI, WAIT vs EXEC, and say what to check next.
- [ ] I can size regions with Little's law and explain the 70% target.
- [ ] I resolved drills 9-11 myself (`evidence/drill9.txt` ...).
- [ ] `python -m unittest tests.test_day6` passes.
