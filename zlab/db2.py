"""Day 2 (asset: DB2): a DB2-flavoured SQL front end over SQLite.

DB2 for z/OS is the relational database next to IMS. What a systems programmer
mostly sees is the SQLCODE every statement returns:
     0  success              +100  no (more) rows
  -104  syntax error         -204  object (table) not found
  -803  duplicate key        -811  more than one row for a singleton SELECT
  -911  deadlock/timeout, rolled back      -904 resource unavailable
This lab keeps the audit trail of every transfer in BANK.TRANSFER_AUDIT.
SPUFI is the classic ISPF tool for running ad-hoc SQL; `python -m zlab db2 "<sql>"` plays that role.
"""
import re
import sqlite3

from . import state

DB2DIR = state.REPO / "db2"


class SqlError(Exception):
    def __init__(self, sqlcode, msg):
        super().__init__(f"DSNT408I SQLCODE = {sqlcode}, {msg}")
        self.sqlcode = sqlcode


def _conn():
    c = sqlite3.connect(state.sub("db2") / "DSNA.sqlite")
    c.execute("ATTACH DATABASE ? AS BANK", (str(state.sub("db2") / "BANK.sqlite"),))
    return c


def _sqlcode(err):
    m = str(err).lower()
    if "unique" in m:
        return SqlError(-803, "AN INSERTED OR UPDATED VALUE IS INVALID BECAUSE THE INDEX CONSTRAINS VALUES TO BE UNIQUE")
    if "no such table" in m:
        return SqlError(-204, f"OBJECT NOT DEFINED TO DB2 ({err})")
    if "syntax" in m or "incomplete" in m:
        return SqlError(-104, f"ILLEGAL SYMBOL ({err})")
    if "locked" in m:
        return SqlError(-911, "UNIT OF WORK ROLLED BACK DUE TO DEADLOCK OR TIMEOUT")
    if "no such column" in m:
        return SqlError(-206, f"COLUMN IS NOT VALID IN THE CONTEXT ({err})")
    return SqlError(-901, str(err))


def _translate(sql):
    s = sql.strip().rstrip(";")
    s = re.sub(r"FETCH FIRST (\d+) ROWS? ONLY", r"LIMIT \1", s, flags=re.I)
    s = re.sub(r"\bCURRENT TIMESTAMP\b", "CURRENT_TIMESTAMP", s, flags=re.I)
    s = re.sub(r"\bWITH UR\b", "", s, flags=re.I)  # uncommitted read: an isolation hint, no-op here
    s = re.sub(r"DECIMAL\((\d+),\s*(\d+)\)", r"NUMERIC(\1,\2)", s, flags=re.I)
    return s


def execute(sql, params=(), singleton=False):
    """Run one statement. Returns (sqlcode, columns, rows)."""
    c = _conn()
    try:
        cur = c.execute(_translate(sql), params)
        rows = cur.fetchall() if cur.description else []
        cols = [d[0] for d in cur.description] if cur.description else []
        c.commit()
    except sqlite3.Error as err:
        c.rollback()
        raise _sqlcode(err)
    finally:
        c.close()
    if singleton and len(rows) > 1:
        raise SqlError(-811, "THE RESULT OF AN EMBEDDED SELECT STATEMENT IS A TABLE OF MORE THAN ONE ROW")
    if cols and not rows:
        return 100, cols, rows
    return 0, cols, rows


def run_script(text):
    out = []
    for stmt in [s.strip() for s in re.sub(r"--[^\n]*", "", text).split(";") if s.strip()]:
        code, cols, rows = execute(stmt)
        out.append(f"{stmt.split()[0].upper()} ... SQLCODE = {code}")
    return out


def install():
    run_script((DB2DIR / "ddl.sql").read_text(encoding="utf-8"))


def spufi(sql):
    try:
        code, cols, rows = execute(sql)
    except SqlError as e:
        return str(e)
    lines = []
    if cols:
        widths = [max(len(str(c)), *(len(str(r[i])) for r in rows)) if rows else len(str(c)) for i, c in enumerate(cols)]
        lines.append("  ".join(str(c).ljust(w) for c, w in zip(cols, widths)))
        lines.append("  ".join("-" * w for w in widths))
        for r in rows:
            lines.append("  ".join(str(v).ljust(w) for v, w in zip(r, widths)))
        lines.append(f"DSNE610I NUMBER OF ROWS DISPLAYED IS {len(rows)}")
    lines.append(f"DSNE616I STATEMENT EXECUTION WAS SUCCESSFUL, SQLCODE IS {code}")
    return "\n".join(lines)
