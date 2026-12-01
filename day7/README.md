# Day 7 - System Automation, Parallel Sysplex, Db2 and Assembler (v1.2)

Day 7 closes the remaining gaps in the posting's skills list:
System Automation, Sysplex, Db2 and Assembler.
Everything runs from one script: `bash zconnect-ims-day7.sh <command>`.
Tip: `alias d7='bash zconnect-ims-day7.sh'` and then `d7 status`.

## What is real and what is simulated
| Module | Where it runs |
|---|---|
| A. System Automation | Simulated on PC (SA z/OS isn't available on Z Xplore) |
| B. Parallel Sysplex | Simulated on PC (a 2-system sysplex needs real hardware) |
| C. Db2 | Simulated drill on PC + real read-only catalog queries on Z Xplore |
| D. Assembler | Real HLASM program on Z Xplore + simulated dump drill on PC |

Message IDs marked `(sim)` are modelled on real z/OS messages but simplified.

## Modules
**A. System Automation** - `sa list | start | stop | reset | log | policy | table | pages`
Resources start in dependency order and stop in reverse order (`day7/sa/policy.txt`).
Messages are trapped by the automation table and trigger restarts up to a restart limit,
after which the resource goes to PROBLEM and on-call is paged.

**B. Parallel Sysplex** - `plex d xcf | cf | vipa | r | locks`, `plex reply`, `plex obey`, `plex route`, `plex ipl`
Two systems (SYSA, SYSB), two coupling facilities, IMS data sharing (IRLM lock structure,
OSAM/VSAM cache, shared message queues), and z/OS Connect behind Sysplex Distributor
on dynamic VIPA 10.1.1.100.

**C. Db2** - `db2 display thread | locks`, `cancel`, `api`, `explain`, `catalog`, `runstats`, `rebind`

**D. Assembler** - `asm run | dump | listing | source | data | answer`
`day7/asm/LOANCALC.asm` is a real HLASM program - see `day7/zxplore/README.md`.

## Drills (30-minute target, one hint at a time)
| Drill | Incident |
|---|---|
| 12 | z/OS Connect server in a restart loop after a certificate change |
| 13 | SYSA fails; sysplex partitioning and VIPA takeover to SYSB |
| 14 | API gets SQLCODE -911, then slow SQL after a LOAD without RUNSTATS |
| 15 | Batch job abends S0C7; read the dump, find the instruction and record |

```
bash zconnect-ims-day7.sh drill start 12     # or: drill random
bash zconnect-ims-day7.sh drill hint
bash zconnect-ims-day7.sh drill check        # writes evidence + incident note template
bash zconnect-ims-day7.sh watch              # Omegamon-style status window (second terminal)
bash zconnect-ims-day7.sh check              # requirements checklist (PASS/WARN/FAIL)
```
After each drill, fill in `day7/incidents/drillNN.md` and practise explaining it aloud in under 3 minutes.

## Requirements covered
See `day7/REQUIREMENTS-DAY7.md` and run `bash zconnect-ims-day7.sh check`.
