-- Db2 for z/OS practice queries (read-only catalog queries).
-- Run with the SQL JCL / Zowe Db2 tooling from your Z Xplore Db2 challenge.
-- 1. Your tables and their statistics (CARDF = -1 means never RUNSTATSed)
SELECT CREATOR, NAME, CARDF, NPAGESF, STATSTIME
  FROM SYSIBM.SYSTABLES
 WHERE CREATOR = USER AND TYPE = 'T'
 FETCH FIRST 20 ROWS ONLY;
-- 2. Indexes and how selective they are
SELECT TBNAME, NAME, FULLKEYCARDF, CLUSTERRATIOF, STATSTIME
  FROM SYSIBM.SYSINDEXES
 WHERE TBCREATOR = USER
 FETCH FIRST 20 ROWS ONLY;
-- 3. Packages: when they were bound and whether they are valid/operative
SELECT COLLID, NAME, BINDTIME, VALID, OPERATIVE
  FROM SYSIBM.SYSPACKAGE
 FETCH FIRST 10 ROWS ONLY;
-- 4. Table spaces in a database
SELECT DBNAME, NAME, NTABLES, LOCKRULE
  FROM SYSIBM.SYSTABLESPACE
 FETCH FIRST 10 ROWS ONLY;
