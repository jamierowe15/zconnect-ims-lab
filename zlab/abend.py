"""Day 1: ABEND codes, the first thing you read when a job or region fails.

System abends are Sxxx (hex, raised by z/OS or the hardware); user abends are
Unnnn (decimal, raised by a program or product such as IMS). The reason code
after the dash narrows it down. Real reference: IBM "z/OS MVS System Codes".
"""

CODES = {
    "S0C1": ("Operation exception: the CPU hit an invalid instruction.",
             "Program branched into data or a module failed to load correctly. Check the link-edit and the PSW address in the dump."),
    "S0C4": ("Protection exception: the program touched storage it does not own.",
             "Usually a bad pointer, a subscript out of range, or a missing USING. Find the failing instruction offset in the dump."),
    "S0C7": ("Data exception: arithmetic on a field that is not valid packed decimal.",
             "Bad input data (spaces or letters in a numeric field). Find the record, fix or skip it, add a NUMERIC check."),
    "S013": ("Open error on a data set (e.g. -18 member not found, -20 bad RECFM/LRECL).",
             "Check the DD statement: member name, DCB attributes, data set really is a PDS."),
    "S001": ("I/O error, often a record longer than LRECL or reading past end.",
             "Compare the program's record length with the data set's LRECL."),
    "S106": ("Module could not be loaded (fetch failed).", "The library may be damaged or the module mislinked."),
    "S222": ("Job cancelled by an operator or automation.", "Find who cancelled it and why (SYSLOG)."),
    "S322": ("CPU time limit exceeded.", "Likely a loop. Check TIME= on JOB/EXEC and the program logic."),
    "S806": ("Module not found.", "The program is not in STEPLIB/JOBLIB/LINKLIST. Check the library concatenation."),
    "S878": ("Not enough virtual storage in the region.", "Raise REGION= or look for a storage leak."),
    "SB37": ("Out of space on the volume (no more extents).", "Increase SPACE= or use a bigger volume / SMS class."),
    "SD37": ("Primary space full and no secondary space specified.", "Add a secondary quantity to SPACE=."),
    "SE37": ("Out of extents or directory blocks in a PDS.", "Compress or reallocate the data set."),
    "S0CB": ("Decimal divide exception (divide by zero in packed arithmetic).", "Guard the divisor."),
    "U0777": ("IMS: application was pseudo-abended for a deadlock and will be rescheduled.", "Usually transient; check for repeated deadlocks."),
    "U0778": ("IMS: application issued ROLB/ROLL and was abended.", "Look at why the program backed out."),
    "U3303": ("IMS: database unavailable (stopped, locked or not authorised).", "/DIS DB to check status, /STA DB to start it."),
    "U4038": ("Language Environment: the program ended with a severe error (CEE message).", "Look at CEEDUMP / CEEMSG for the real error."),
    "AEI0": ("CICS: PGMIDERR, the linked program is not defined or is DISABLED.", "CEMT I PROG(name); CEMT S PROG(name) ENABLED; check the CSD."),
    "AEY9": ("CICS: DB2/IMS connection not available.", "Check the CICS-DB2 or DBCTL connection status."),
    "ASRA": ("CICS: program check (the CICS form of S0Cx).", "Look at the transaction dump for the 0Cx type."),
}


def explain(code: str) -> str:
    code = code.upper().strip()
    if code.startswith("0"):
        code = "S" + code
    meaning, fix = CODES.get(code, ("Unknown code in this lab's table.", "Look it up in IBM docs: z/OS MVS System Codes / IMS Messages and Codes."))
    return f"{code}: {meaning}\n  Next step: {fix}"
