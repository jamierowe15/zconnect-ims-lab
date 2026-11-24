# Requirement coverage: Sr z/OS Connect & IMS Systems Programmer (TD R_1503932)

Each row is one thing the posting asks for, the day of the lab that covers it,
the files that do it, and the automated tests that prove it works.
`python scripts/check_requirements.py` (also run by CI) fails if any listed
file or test is missing for the days you have built so far.

| ID  | Day | Requirement (from the posting) | Evidence in this repo | Proven by tests |
|-----|-----|--------------------------------|-----------------------|-----------------|
| R01 | 1 | z/OS fundamentals: data sets, catalog, JCL, JES job flow, return codes | `zlab/datasets.py` `zlab/jcl.py` `jcl/ALLOCDS.jcl` `docs/day1-zos-foundations.md` | `test_day1.Datasets.test_name_rules` `test_day1.Jcl.test_allocds_job` `test_day1.Jcl.test_cond_and_if` |
| R02 | 1 | Security: RACF / SAF users, groups, EJBROLE and data set profiles for z/OS Connect | `zlab/racf.py` `jcl/RACFDEF.jcl` | `test_day1.Racf.test_ejbrole_and_user_entry_beats_group` `test_day1.Racf.test_raclist_refresh_needed` `test_day1.Racf.test_generic_dataset_profile` |
| R03 | 1 | Asset: Assembler (read and run HLASM, packed decimal, S0C7) | `zlab/hlasm.py` `asm/ADDNUMS.asm` `asm/PACKSUM.asm` `jcl/ASMRUN.jcl` | `test_day1.Assembler.test_addnums` `test_day1.Assembler.test_packsum_and_s0c7` |
| R04 | 1 | Troubleshooting: ABEND codes, SYSLOG, job output | `zlab/abend.py` `zlab/state.py` | `test_day1.Jcl.test_missing_program_abends_s806` `test_day1.Assembler.test_abend_reference` |
| R05 | 2 | IMS DB: DBD, PSB/PCB, PROCOPT, DL/I calls and status codes | `ims/CUSTDB.dbd` `ims/ACCTPSB.psb` `ims/INQPSB.psb` `zlab/ims.py` | `test_day2.DLI.test_status_codes` `test_day2.DLI.test_gn_to_end_and_gnp` `test_day2.DLI.test_isrt_dlet_commit` |
| R06 | 2 | IMS TM: transactions, MPP regions, queues, operator commands, abend handling | `zlab/ims.py` `ims/system.json` | `test_day2.IMSTM.test_inquiry` `test_day2.IMSTM.test_stopped_tran_queues` `test_day2.IMSTM.test_bad_data_abends_and_stops_tran` |
| R07 | 2 | Asset: COBOL (online + batch programs, copybooks, compile JCL) | `cobol/ACCTINQ.cbl` `cobol/ACCTUPD.cbl` `cobol/INTCALC.cbl` `jcl/COBCOMP.jcl` `jcl/INTCALC.jcl` | `test_day2.Batch.test_intcalc_job` `test_day2.TwinParity.test_acctinq` `test_day2.TwinParity.test_acctupd` |
| R08 | 2 | Asset: DB2 (SQL, SQLCODEs) | `zlab/db2.py` `db2/ddl.sql` `db2/queries.sql` | `test_day2.DB2.test_sqlcodes` |
| R09 | 3 | Configure z/OS Connect: server.xml, services, APIs (OpenAPI), JSON-to-copybook mapping | `zosconnect/server.xml` `zosconnect/services/acctinq.json` `zosconnect/apis/banking-v1/openapi.json` `zlab/zosconnect.py` `zlab/copybook.py` | `test_day3.Copybooks.test_round_trip_and_errors` `test_day3.Server.test_get_account` `test_day3.Server.test_list_accounts` |
| R10 | 3 | z/OS Connect security: authentication, EJBROLE authorization, admin vs invoke, TLS | `zlab/zosconnect.py` `zosconnect/server.xml` | `test_day3.Server.test_security` `test_day3.Server.test_admin_stop_start_api` `test_day3.Server.test_https` |
| R11 | 3 | Asset: CICS (CSD, LINK + COMMAREA, CEMT, unit of work) | `zlab/cics.py` `cics/csd.json` | `test_day3.Server.test_transfer_end_to_end` `test_day3.Server.test_insufficient_funds_changes_nothing` `test_day3.Server.test_cics_program_disabled` |
| R12 | 3 | Asset: MQ (queues, syncpoint, backout, BOQ, reason codes) | `zlab/mq.py` | `test_day3.MQ.test_syncpoint_backout_and_boq` |
| R13 | 3 | Asset: TCP/IP (ports, HTTP/HTTPS, API requester to outside services) | `zlab/zosconnect.py` | `test_day3.Server.test_openapi_metrics_and_api_requester` `test_day3.Server.test_https` |
| R14 | 3 | Support developers, engineers and business analysts | `docs/developer-guide.md` `zosconnect/apis/banking-v1/openapi.json` | `test_day3.Server.test_bad_requests` |
| R15 | 4 | Install IBM software with SMP/E (RECEIVE, APPLY, ACCEPT) | `zlab/smpe.py` `smpe/mcs/HZCL300.mcs` `jcl/SMPINST.jcl` | `test_day4.SmpeRules.test_base_installed_by_init` |
| R16 | 4 | Maintain: PTFs, requisites, HOLDDATA, APPLY CHECK, RESTORE, REPORT ERRSYSMODS | `smpe/mcs/UI90002.mcs` `jcl/SMPPTF.jcl` `jcl/SMPACC.jcl` `docs/day4-smpe-change.md` | `test_day4.SmpeRules.test_requisites_holds_restore_accept` `test_day4.ErrorHolds.test_report_errsysmods` `test_day4.Maintenance.test_ptf_fixes_error_mapping_after_restart` |
| R17 | 4 | Test and deploy through environments with change management | `zlab/deploy.py` `change/CHG-TEMPLATE.md` `change/CHG0001-zcee-ptf-ui90003.md` | `test_day4.ChangeControl.test_change_records` `test_day4.ChangeControl.test_promotion_gates` `test_day4.ChangeControl.test_bad_bundle_blocked` |
| R18 | 4 | Consult with architects on design | `docs/architecture.md` | `test_day4.ChangeControl.test_bad_bundle_blocked` |
| R19 | 5 | Monitoring with Omegamon: situations, alerts, runbooks | `zlab/omegamon.py` `monitoring/situations.json` | `test_day5.Monitoring.test_quiet_then_alerts` |
| R20 | 5 | System Automation: policy, dependencies, restart limits | `zlab/sysauto.py` `sa/policy.json` | `test_day5.Automation.test_stop_and_start_in_dependency_order` `test_day5.Automation.test_restart_limit_then_broken` |
| R21 | 5 | Asset: Parallel Sysplex (XCF, CF structures, distributor, failover) | `zlab/sysplex.py` | `test_day5.Sysplex.test_routing_failover_rebuild` |
| R22 | 5 | 24/7 on-call: diagnose and fix production problems | `zlab/drills.py` `runbooks/RB01-zcee-down.md` `oncall/incident-template.md` `oncall/handover-template.md` | `test_day5.Drills.test_1_racf` `test_day5.Drills.test_2_ims_s0c7` `test_day5.Drills.test_3_cics` `test_day5.Drills.test_4_port_in_use` `test_day5.Drills.test_5_pe_ptf` `test_day5.Drills.test_6_mq` `test_day5.Drills.test_7_sysplex` `test_day5.Drills.test_8_sa_broken` |
| R23 | 5 | Self-starter: independent, documented, repeatable work | `README.md` `docs/day5-operations.md` `scripts/collect_evidence.py` | `test_day5.Drills.test_8_sa_broken` |

Where the lab simulates instead of using IBM software, the docs for that day
say so. The skills (reading JCL, DL/I status codes, SMP/E flow, RACF rules,
CEMT, MQSC, XCF commands, incident handling) are the real ones.
