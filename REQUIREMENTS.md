# Requirement coverage: z/OS Connect Systems Programmer (TD, R_1503932)

Posting: "Sr z/Connect & IMS Systems Programmer", Mainframe & Database Services,
Mainframe Delivery, Infrastructure and Engineering. Toronto, hybrid.

Each row quotes a line from the posting, says which part of it the row covers,
the lab day, the files that do it, and the automated tests that prove it.
`python scripts/check_requirements.py` (also run by CI) fails if any listed
file or test is missing for the days built so far.

| ID  | Day | Posting says (aspect covered) | Evidence in this repo | Proven by tests |
|-----|-----|-------------------------------|-----------------------|-----------------|
| R01 | 1 | "a fundamental understanding of IBM's Mainframe and z/OS Platform" (data sets, catalog, JCL, JES, return codes) | `zlab/datasets.py` `zlab/jcl.py` `jcl/ALLOCDS.jcl` `docs/day1-zos-foundations.md` | `test_day1.Datasets.test_name_rules` `test_day1.Jcl.test_allocds_job` `test_day1.Jcl.test_cond_and_if` |
| R02 | 1 | "Maintain z/OS Connect and IMS Infrastructure on the z/OS platform" (RACF/SAF users, groups, EJBROLE and data set profiles) | `zlab/racf.py` `jcl/RACFDEF.jcl` | `test_day1.Racf.test_ejbrole_and_user_entry_beats_group` `test_day1.Racf.test_raclist_refresh_needed` `test_day1.Racf.test_generic_dataset_profile` |
| R03 | 1 | "Programming skills, Assembler ... knowledge is an asset" (HLASM, packed decimal, S0C7) | `zlab/hlasm.py` `asm/ADDNUMS.asm` `asm/PACKSUM.asm` `jcl/ASMRUN.jcl` | `test_day1.Assembler.test_addnums` `test_day1.Assembler.test_packsum_and_s0c7` |
| R04 | 1 | "Support z/OS Connect and IMS related products" (reading ABEND codes, SYSLOG and job output) | `zlab/abend.py` `zlab/state.py` | `test_day1.Jcl.test_missing_program_abends_s806` `test_day1.Assembler.test_abend_reference` |
| R05 | 2 | "Maintain z/OS Connect and IMS Infrastructure" (IMS DB: DBD, PSB/PCB, PROCOPT, DL/I status codes) | `ims/CUSTDB.dbd` `ims/ACCTPSB.psb` `ims/INQPSB.psb` `zlab/ims.py` | `test_day2.DLI.test_status_codes` `test_day2.DLI.test_gn_to_end_and_gnp` `test_day2.DLI.test_isrt_dlet_commit` |
| R06 | 2 | "Maintain z/OS Connect and IMS Infrastructure" (IMS TM: transactions, MPP regions, queues, commands, abends) | `zlab/ims.py` `ims/system.json` | `test_day2.IMSTM.test_inquiry` `test_day2.IMSTM.test_stopped_tran_queues` `test_day2.IMSTM.test_bad_data_abends_and_stops_tran` |
| R07 | 2 | "Programming skills, ... Cobol knowledge is an asset" (online and batch programs, copybooks, compile JCL) | `cobol/ACCTINQ.cbl` `cobol/ACCTUPD.cbl` `cobol/INTCALC.cbl` `jcl/COBCOMP.jcl` `jcl/INTCALC.jcl` | `test_day2.Batch.test_intcalc_job` `test_day2.TwinParity.test_acctinq` `test_day2.TwinParity.test_acctupd` |
| R08 | 2 | "Exposure to ... Db2 ... is an asset" (SQL, SQLCODEs, audit table) | `zlab/db2.py` `db2/ddl.sql` `db2/queries.sql` | `test_day2.DB2.test_sqlcodes` |
| R09 | 3 | "analysis, building, testing, and deployment of z/OS Connect" (server.xml, services, OpenAPI APIs, JSON-to-copybook mapping) | `zosconnect/server.xml` `zosconnect/services/acctinq.json` `zosconnect/apis/banking-v1/openapi.json` `zlab/zosconnect.py` `zlab/copybook.py` | `test_day3.Copybooks.test_round_trip_and_errors` `test_day3.Server.test_get_account` `test_day3.Server.test_list_accounts` |
| R10 | 3 | "Maintain z/OS Connect ... Infrastructure" (authentication, EJBROLE authorization, admin vs invoke, TLS) | `zlab/zosconnect.py` `zosconnect/server.xml` | `test_day3.Server.test_security` `test_day3.Server.test_admin_stop_start_api` `test_day3.Server.test_https` |
| R11 | 3 | "Exposure to ... CICS ... is an asset" (CSD, LINK + COMMAREA, CEMT, one unit of work) | `zlab/cics.py` `cics/csd.json` | `test_day3.Server.test_transfer_end_to_end` `test_day3.Server.test_insufficient_funds_changes_nothing` `test_day3.Server.test_cics_program_disabled` |
| R12 | 3 | "Exposure to ... MQ ... is an asset" (queues, syncpoint, backout, BOQ, reason codes) | `zlab/mq.py` | `test_day3.MQ.test_syncpoint_backout_and_boq` |
| R13 | 3 | "Exposure to ... TCP/IP is an asset" (ports, HTTP/HTTPS, API requester to outside services) | `zlab/zosconnect.py` | `test_day3.Server.test_openapi_metrics_and_api_requester` `test_day3.Server.test_https` |
| R14 | 3 | "Support z/OS Connect and IMS Business Analysts" / "Support ... Engineers and Application Developers" (API contract, status codes, request process) | `docs/developer-guide.md` `zosconnect/apis/banking-v1/openapi.json` | `test_day3.Server.test_bad_requests` |
| R15 | 4 | "Knowledge of SMP/E" (installing a product: RECEIVE, APPLY, ACCEPT) | `zlab/smpe.py` `smpe/mcs/HZCL300.mcs` `jcl/SMPINST.jcl` | `test_day4.SmpeRules.test_base_installed_by_init` |
| R16 | 4 | "Knowledge of SMP/E" (maintenance: PTFs, requisites, HOLDDATA, APPLY CHECK, RESTORE, REPORT ERRSYSMODS) | `smpe/mcs/UI90002.mcs` `jcl/SMPPTF.jcl` `jcl/SMPACC.jcl` `docs/day4-smpe-change.md` | `test_day4.SmpeRules.test_requisites_holds_restore_accept` `test_day4.ErrorHolds.test_report_errsysmods` `test_day4.Maintenance.test_ptf_fixes_error_mapping_after_restart` |
| R17 | 4 | "analysis, building, testing, and deployment of z/OS Connect, IMS systems and related products" (DEV, QAT, PROD with change records) | `zlab/deploy.py` `change/CHG-TEMPLATE.md` `change/CHG0001-zcee-ptf-ui90003.md` | `test_day4.ChangeControl.test_change_records` `test_day4.ChangeControl.test_promotion_gates` `test_day4.ChangeControl.test_bad_bundle_blocked` |
| R18 | 4 | "consultation services with Architects, Business Analyst and application developers on application design ... IMS, DB2, CICS ... and z/OS Connect" | `docs/architecture.md` | `test_day4.ChangeControl.test_bad_bundle_blocked` |
| R19 | 5 | "Knowledge of ... Omegamon" (situations, alerts, runbooks) | `zlab/omegamon.py` `monitoring/situations.json` | `test_day5.Monitoring.test_quiet_then_alerts` |
| R20 | 5 | "Knowledge of ... System Automation" (policy, dependencies, restart limits) | `zlab/sysauto.py` `sa/policy.json` | `test_day5.Automation.test_stop_and_start_in_dependency_order` `test_day5.Automation.test_restart_limit_then_broken` |
| R21 | 5 | "Exposure to Sysplex" (XCF, CF structures, Sysplex Distributor, failover) | `zlab/sysplex.py` | `test_day5.Sysplex.test_routing_failover_rebuild` |
| R22 | 5 | "off-hours support [7/24 on-call support on a rotating basis]" (diagnose and fix production problems) | `zlab/drills.py` `runbooks/RB01-zcee-down.md` `oncall/incident-template.md` `oncall/handover-template.md` | `test_day5.Drills.test_1_racf` `test_day5.Drills.test_2_ims_s0c7` `test_day5.Drills.test_3_cics` `test_day5.Drills.test_4_port_in_use` `test_day5.Drills.test_5_pe_ptf` `test_day5.Drills.test_6_mq` `test_day5.Drills.test_7_sysplex` `test_day5.Drills.test_8_sa_broken` |
| R23 | 5 | "Good written ... communication skills" / "self-starter, team player, and able to collaborate positively with other departments" (runbooks, incident notes, handovers, change records) | `README.md` `docs/day5-operations.md` `oncall/on-call-checklist.md` `scripts/collect_evidence.py` | `test_day5.Drills.test_8_sa_broken` |
| R24 | 6 | "an understanding of z/OS component and architecture" (address spaces, PARMLIB, IPL, APF, LINKLIST, SMF, subsystems) | `zlab/zos.py` `zlab/smf.py` `parmlib/PROG00.txt` `parmlib/IEASYS00.txt` `docs/day6-zos-architecture-performance.md` | `test_day6.Architecture.test_parmlib_and_ipl` `test_day6.Architecture.test_setprog_is_lost_at_ipl_unless_in_progxx` `test_day6.Architecture.test_parmlib_syntax_and_catalog_checks` `test_day6.Architecture.test_smf_types_from_smfprm` `test_day6.Apf.test_angel_needs_apf` |
| R25 | 6 | "Performance analysis skills is an asset" (SMF 123 / RMF-style reports, response-time breakdown, finding the bottleneck) | `zlab/perf.py` `perf/model.json` `runbooks/RB10-performance.md` | `test_day6.Performance.test_regions_are_the_bottleneck` `test_day6.Performance.test_reports_render` `test_day6.Day6Drills.test_9_regions` |
| R26 | 6 | "Exposure to ... z/OS Performance ... is an asset" (WLM service classes and PI, CPU contention, capacity planning) | `wlm/policy.json` `zlab/perf.py` | `test_day6.Performance.test_cpu_contention_and_wlm_reset` `test_day6.Day6Drills.test_11_cpu` `test_day6.Day6Drills.test_10_apf` |
| R27 | 6 | "consultation ... related to IMS, DB2, CICS, WAS z/OS, and z/OS Connect" (WAS z/OS and Liberty structure: angel, servers, scaling) | `docs/day6-zos-architecture-performance.md` `runbooks/RB11-apf-parmlib.md` | `test_day6.Architecture.test_address_spaces_and_wlm` |

## Not something a lab can cover

- **"5-10 years of Mainframe system or application experience"** and
  **"College / University or equivalent work experience"**: the lab is
  practice and evidence of self-directed learning, not experience. Say so
  plainly in interviews.
- **"verbal communication"**: practise by explaining a drill out loud, start
  to finish, in under three minutes (impact, cause, fix, follow-up).

Where the lab simulates instead of using IBM software, each day's guide says so.
The skills (JCL, DL/I status codes, SMP/E flow, RACF rules, CEMT, MQSC, XCF
and console commands, PARMLIB, WLM goals, the incident method) are the real ones.
