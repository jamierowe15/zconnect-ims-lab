# Drill 14 - Db2 - lock timeout and bad access path

Symptom: Loans API GET /loans/{id} returned HTTP 500 SQLCODE -911 (reason 00C9008E); when it worked it took 2,412 ms against a 200 ms SLA.

Root cause: Two problems. 1) Batch job LNBATCH (thread 311) held an exclusive X lock on LOANDB.LOANTS for 42 minutes without COMMIT, so API requests timed out waiting. 2) A LOAD REPLACE ran without statistics (CARDF=-1), and the package ZCEEPKG was auto-rebound on those missing stats, so Db2 chose a table space scan (ACCESSTYPE=R) instead of index LOANIX1.

Fix: Cancelled thread 311 (uncommitted work rolled back, lock released). Ran RUNSTATS on LOANTS, then REBIND PACKAGE(ZCEECOLL.ZCEEPKG). EXPLAIN showed ACCESSTYPE=I on LOANIX1, MATCHCOLS=1. API back to 8 ms.

Prevention: Batch team to add regular COMMITs to LNBATCH. LOAD jobs to collect inline statistics (STATISTICS keyword) or run RUNSTATS before any rebind. Told the developer nothing in their API was wrong.

Explain it in 3 minutes: The developer saw -911 errors. That's a lock timeout, so I displayed the locks on the loans table space and found a batch job holding an exclusive lock for 42 minutes without committing. I cancelled its thread, which rolled back its work and freed the lock - in real life I'd confirm with the batch team first. The API then worked but took 2.4 seconds. EXPLAIN showed a table space scan instead of an index lookup. The catalog showed no statistics, because a LOAD had replaced the data without collecting them, and the package had been rebound with no stats. I ran RUNSTATS first, then REBIND - order matters, because rebinding without stats picks the scan again. Response time dropped to 8 ms.
