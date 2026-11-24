"""Day 1: z/OS data sets and the catalog.

z/OS has no folders. Data lives in *data sets* with names like
SYS1.PROCLIB or BANK.PROD.ACCOUNTS, made of up to 22 qualifiers of 1-8
characters, 44 characters total. The *catalog* records where each one lives
(which disk volume) and its attributes:

  DSORG  PS = sequential (one file)      PO = partitioned (a "library" of members)
  RECFM  FB = fixed blocked records       VB = variable blocked
  LRECL  record length in bytes (80 is the classic card image)

Here each disk volume is a folder under .zos/dasd/ and the catalog is .zos/catalog.json.
"""
import re
from . import state

QUAL = re.compile(r"^[A-Z#$@][A-Z0-9#$@-]{0,7}$")


class DatasetError(Exception):
    pass


def validate_name(dsn: str) -> str:
    dsn = dsn.upper().strip("'")
    if len(dsn) > 44:
        raise DatasetError(f"IGD17040I {dsn}: name longer than 44 characters")
    for q in dsn.split("."):
        if not QUAL.match(q):
            raise DatasetError(f"IKJ56709I INVALID DATA SET NAME, {dsn} (qualifier '{q}')")
    return dsn


def split_member(dsn: str):
    dsn = dsn.upper().strip("'")
    m = re.match(r"^([^()]+)\(([A-Z0-9#$@]{1,8})\)$", dsn)
    return (m.group(1), m.group(2)) if m else (dsn, None)


def _catalog():
    return state.load("catalog.json", {})


def _path(entry, dsn, member=None):
    base = state.sub("dasd", entry["volser"])
    if entry["dsorg"] == "PO":
        d = base / dsn
        d.mkdir(parents=True, exist_ok=True)
        return d / member if member else d
    return base / dsn


def exists(dsn: str) -> bool:
    base, _ = split_member(dsn)
    return base in _catalog()


def info(dsn: str) -> dict:
    base, _ = split_member(dsn)
    cat = _catalog()
    if base not in cat:
        raise DatasetError(f"IEF212I DATA SET NOT FOUND: {base}")
    return cat[base]


def allocate(dsn, dsorg="PS", recfm="FB", lrecl=80, volser="WORK01", replace=False):
    dsn = validate_name(dsn)
    cat = _catalog()
    if dsn in cat and not replace:
        raise DatasetError(f"IGD17101I DATA SET {dsn} NOT DEFINED BECAUSE DUPLICATE NAME EXISTS IN CATALOG")
    entry = {"dsorg": dsorg.upper(), "recfm": recfm.upper(), "lrecl": int(lrecl), "volser": volser.upper()}
    cat[dsn] = entry
    state.save("catalog.json", cat)
    p = _path(entry, dsn)
    if entry["dsorg"] == "PS" and not p.exists():
        p.write_text("", encoding="utf-8")
    state.syslog("IGD101I", f"SMS ALLOCATED TO DDNAME() DSN ({dsn}) VOL({entry['volser']})")
    return entry


def delete(dsn):
    dsn = validate_name(dsn)
    cat = _catalog()
    if dsn not in cat:
        raise DatasetError(f"IDC3012I ENTRY {dsn} NOT FOUND")
    entry = cat.pop(dsn)
    p = _path(entry, dsn)
    if p.is_dir():
        for f in p.iterdir():
            f.unlink()
        p.rmdir()
    elif p.exists():
        p.unlink()
    state.save("catalog.json", cat)
    state.syslog("IDC0550I", f"ENTRY (A) {dsn} DELETED")


def listcat(level=""):
    level = level.upper().strip("'")
    return {k: v for k, v in sorted(_catalog().items()) if not level or k == level or k.startswith(level + ".")}


def members(dsn):
    entry = info(dsn)
    if entry["dsorg"] != "PO":
        raise DatasetError(f"{dsn} is not a PDS")
    return sorted(f.name for f in _path(entry, dsn).iterdir())


def _fit(rec: str, entry) -> str:
    rec = rec.rstrip("\n")
    if entry["recfm"].startswith("F"):
        if len(rec) > entry["lrecl"]:
            raise DatasetError(f"IEC020I 001-4 record length {len(rec)} > LRECL {entry['lrecl']} (S001 ABEND)")
        return rec.ljust(entry["lrecl"])
    if len(rec) > entry["lrecl"] - 4:
        raise DatasetError(f"IEC020I record too long for VB LRECL {entry['lrecl']}")
    return rec


def write(dsn, records, append=False):
    base, mem = split_member(dsn)
    entry = info(base)
    if entry["dsorg"] == "PO" and not mem:
        raise DatasetError(f"IEC141I 013-18 member name required for PDS {base}")
    p = _path(entry, base, mem)
    recs = [_fit(r, entry) for r in records]
    mode = "a" if append else "w"
    with open(p, mode, encoding="utf-8") as fh:
        for r in recs:
            fh.write(r + "\n")
    return len(recs)


def read(dsn):
    base, mem = split_member(dsn)
    entry = info(base)
    if entry["dsorg"] == "PO" and not mem:
        raise DatasetError(f"IEC141I 013-18 member name required for PDS {base}")
    p = _path(entry, base, mem)
    if not p.exists():
        raise DatasetError(f"IEC143I 213-2C member {mem} not found in {base}")
    return p.read_text(encoding="utf-8").splitlines()
