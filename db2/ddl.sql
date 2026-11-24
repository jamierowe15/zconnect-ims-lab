-- BANK.TRANSFER_AUDIT: one row per transfer attempt made through
-- POST /banking/v1/transfers (written by the CICS region in the same
-- unit of work as the IMS balance updates).
CREATE TABLE IF NOT EXISTS BANK.TRANSFER_AUDIT (
    TRANSFER_ID    CHAR(20)      NOT NULL PRIMARY KEY,
    FROM_ACCT      CHAR(10)      NOT NULL,
    TO_ACCT        CHAR(10)      NOT NULL,
    AMOUNT         DECIMAL(11,2) NOT NULL,
    RETURN_CODE    SMALLINT      NOT NULL,
    MESSAGE        VARCHAR(40),
    API_USER       CHAR(8),
    CREATED_TS     TIMESTAMP     NOT NULL DEFAULT CURRENT TIMESTAMP
);
CREATE INDEX IF NOT EXISTS BANK.XTRANSFER_FROM ON TRANSFER_AUDIT (FROM_ACCT);
