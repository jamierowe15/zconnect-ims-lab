# From the lab to a real mainframe

The lab simulates z/OS on your PC. When you can, practise the same things on a
real system. IBM's free **IBM Z Xplore** programme gives you a z/OS user ID,
VS Code with Zowe, and challenges that earn digital badges (good resume material).

| Lab command | Real z/OS equivalent |
|---|---|
| `python -m zlab jcl submit jcl/ALLOCDS.jcl` | `zowe zos-jobs submit local-file jcl/ALLOCDS.jcl --view-all-spool-content` (change the high-level qualifier to your user ID first) |
| `python -m zlab ds list ZLAB` | `zowe zos-files list data-set "Z12345.*"` or ISPF 3.4 |
| `python -m zlab racf "LISTUSER X"` | TSO `LISTUSER`, or `zowe zos-tso issue command "LU"` (you'll only see your own) |
| `python -m zlab ims "/DIS TRAN ALL"` | IMS command via the operations console, IMS Explorer or the type-2 command interface |
| `python -m zlab cics "CEMT I PROG(X)"` | CEMT on a CICS terminal, or the CICS Explorer |
| `python -m zlab smpe "..."` | a GIMSMP batch job, or the SMP/E ISPF dialogs |
| `python -m zlab omegamon` | OMEGAMON enhanced 3270 UI or the Tivoli Enterprise Portal |
| `python -m zlab sysplex "D XCF,STR"` | the same command on the MVS console (SDSF `/D XCF,STR`) |
| `python -m zlab zos "D A,L"`, `"D PROG,APF"`, `"D SMF"` | the same commands on the console (SDSF `/D A,L`) |
| `python -m zlab zos parmlib show PROG00` | ISPF browse of `SYS1.PARMLIB(PROG00)` (read-only for most people, rightly) |
| `python -m zlab perf report` | RMF Workload Activity report (post-processor `ERBRMFPP`) or RMF Monitor III |
| `python -m zlab smf dump 123` | SMF dump program `IFASMFDP` / `IFASMFDL`, then a reporting tool |

Things that are real and transferable: JCL, IDCAMS, return codes and ABEND
codes, RACF command syntax and rules, DL/I calls and status codes, COBOL
copybooks, MQSC, CEMT, SMP/E commands and the RECEIVE/APPLY/ACCEPT flow,
XCF commands, and the incident method.

Things the lab simplifies: no real EBCDIC, dumps or VSAM; z/OS Connect's
tooling (the API toolkit / Designer) is replaced by hand-written JSON; IMS
programs get their segment from the region instead of calling CBLTDLI; the
product, PTF and APAR names are invented.
