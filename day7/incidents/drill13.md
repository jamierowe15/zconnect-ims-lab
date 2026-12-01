# Drill 13 - Parallel Sysplex - LPAR failure and VIPA takeover

Symptom: SYSA check-stopped. Loans API (10.1.1.100:9443) failed for all clients even though SYSB was up.

Root cause: Two problems. 1) SYSA was not partitioned out of the sysplex - IXC402D was waiting for an operator reply, so IMS retained locks were still held. 2) Change CHG0041980 had removed the VIPABACKUP line from SYSB's TCP/IP profile, so no stack could take over VIPA 10.1.1.100.

Fix: Confirmed with the ticket that SYSA had been SYSTEM RESET, replied DOWN to IXC402D (SYSA partitioned, IMSB backed out IMSA work and released 37 retained locks). Added VIPABACKUP 100 10.1.1.100 to SYSB's profile and applied it with OBEYFILE. VIPA moved to SYSB; route test 20/20 (100%).

Prevention: Review TCP/IP profile changes for failover impact; test VIPA takeover regularly (planned failover drills); consider SFM policy so partitioning doesn't wait on an operator.

Explain it in 3 minutes: SYSA crashed. The sysplex was waiting for me to confirm it was really down before removing it - replying DOWN to a system that's still running can corrupt shared data, so I checked the ticket confirmed the system reset first. Once SYSA was partitioned, IMS on SYSB backed out its in-flight work and released the retained locks. But the API was still down because nobody owned the dynamic VIPA. SYSB's profile had lost its VIPABACKUP line in an earlier clean-up change, so it had no instruction to take over. I added it back, reloaded the profile with OBEYFILE, and SYSB took over the address - all test requests succeeded. Lesson: failover configuration has to be tested, not just assumed.


