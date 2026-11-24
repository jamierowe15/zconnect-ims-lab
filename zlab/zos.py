"""Day 6: how z/OS itself is put together (address spaces, PARMLIB, IPL, APF, LINKLIST, SMF, WLM).

  Address spaces  every started task, job and TSO user runs in its own address
                  space (ASID). IMS is several: control region, DLISAS, DBRC and
                  one per MPP region. DB2 is MSTR + DBM1 + DIST. z/OS Connect is a
                  Liberty server (ZCSRV1) plus the Liberty *angel* (BBGZANGL), which
                  gives authorized services such as SAF/RACF to unauthorized servers.
  PARMLIB         SYS1.PARMLIB members configure the system at IPL. IEASYSxx says
                  which other members to read: PROGxx (APF list, LINKLIST),
                  SMFPRMxx (which SMF records to write), IEFSSNxx (subsystems),
                  BPXPRMxx (z/OS UNIX limits), COMMNDxx (commands at IPL).
  APF             authorized libraries. Code loaded from them can run in supervisor
                  state, so the list is tightly controlled. SETPROG changes it
                  *dynamically*, but only until the next IPL unless PROGxx is
                  updated too (the classic "it broke after the weekend IPL").
  LINKLIST        where EXEC PGM= looks after STEPLIB/JOBLIB (and LPA).
  SMF             the system's record of everything: type 30 jobs, 70-79 RMF,
                  110 CICS, 116 MQ, 120 Liberty, 123 z/OS Connect.
Commands:  python -m zlab zos "<command>"
  D A,L   D A,<name>   D PROG,APF   D PROG,LNKLST   D SMF   D SSI   D OMVS,O   D IPLINFO
  SETPROG APF,ADD,DSNAME=<dsn>,SMS      SETPROG APF,DELETE,DSNAME=<dsn>,SMS
  S <stc>   P <stc>   C <job>   RESET <job>,SRVCLASS=<class>
  python -m zlab zos parmlib show|check|add|del MEMBER ["statement"]
  python -m zlab zos ipl
"""
import fnmatch
import json
import re
import time

from . import datasets, state

PARMLIB = "SYS1.PARMLIB"
F = "zos.json"
WLM = state.REPO / "wlm" / "policy.json"


class ZosError(Exception):
    pass


def st():
    s = state.load(F, None)
    if s is None:
        raise ZosError("z/OS configuration not built yet: run 'python -m zlab init' (Day 6)")
    return s


def save(s):
    state.save(F, s)


def installed():
    return (state.home() / F).exists()


# ------------------------------------------------------------------ PARMLIB parsing
def member_text(name):
    return "\n".join(datasets.read(f"{PARMLIB}({name})"))


def strip_comments(text):
    return re.sub(r"/\*.*?\*/", " ", text, flags=re.S)


def parse_ieasys(text):
    out = {}
    for item in re.split(r"[,\s]+", strip_comments(text).strip()):
        if "=" in item:
            k, v = item.split("=", 1)
            out[k.upper()] = v.strip("()")
    return out


def parse_prog(text):
    """Return (apf list, lnklst list, errors). Each statement starts with APF or LNKLST."""
    apf, lnk, errors = [], [], []
    body = " ".join(strip_comments(text).split())
    stmts = [s.strip() for s in re.split(r"(?=\b(?:APF|LNKLST)\b)", body) if s.strip()]
    for s in stmts:
        u = s.upper()
        m = re.match(r"^APF ADD DSNAME\(([A-Z0-9#$@.]+)\)\s+(SMS|VOLUME\(([A-Z0-9*]{1,6})\))$", u)
        if m:
            apf.append({"dsn": m.group(1), "vol": "*SMS*" if m.group(2) == "SMS" else m.group(3), "source": "PROG"})
            continue
        if re.match(r"^APF FORMAT\((DYNAMIC|STATIC)\)$", u):
            continue
        m = re.match(r"^LNKLST ADD NAME\((\w+)\) DSNAME\(([A-Z0-9#$@.]+)\)$", u)
        if m:
            lnk.append(m.group(2))
            continue
        if re.match(r"^LNKLST (DEFINE NAME\(\w+\)( COPYFROM\(\w+\))?|ACTIVATE NAME\(\w+\))$", u):
            continue
        errors.append(f"CSV403I SYNTAX ERROR IN PROG STATEMENT: {s[:60]}")
    return apf, lnk, errors


def parse_types(spec):
    types = set()
    for part in spec.split(","):
        part = part.strip()
        if ":" in part:
            a, b = part.split(":")
            types.update(range(int(a), int(b) + 1))
        elif part.isdigit():
            types.add(int(part))
    return sorted(types)


def parse_smfprm(text):
    t = " ".join(strip_comments(text).split()).upper()
    m = re.search(r"SYS\(TYPE\(([^)]*)\)", t)
    iv = re.search(r"INTERVAL\((\d+)\)", t)
    return {"active": "NOACTIVE" not in t and "ACTIVE" in t, "types": parse_types(m.group(1)) if m else [],
            "interval": iv.group(1) if iv else "003000"}


def parse_ssn(text):
    return re.findall(r"SUBSYS\s+SUBNAME\((\w+)\)", strip_comments(text).upper())


def parse_bpx(text):
    return dict(re.findall(r"^\s*(MAX\w+)\((\d+)\)", strip_comments(text).upper(), flags=re.M))


def parse_cmd(text):
    return re.findall(r"COM='([^']*)'", strip_comments(text))


def check_member(name):
    """Syntax-check a PARMLIB member before an IPL finds the mistake for you."""
    text = member_text(name)
    kind = re.match(r"^([A-Z]+?)(\d\d)$", name.upper())
    errs = []
    if not kind:
        return [f"IEA301I MEMBER NAME {name} IS NOT xxxxnn"]
    k = kind.group(1)
    if k == "PROG":
        apf, lnk, errs = parse_prog(text)
        for a in apf:
            if a["vol"] == "*SMS*" and not datasets.exists(a["dsn"]):
                errs.append(f"CSV410I DATA SET {a['dsn']} IN APF LIST IS NOT CATALOGED")
        for d in lnk:
            if not datasets.exists(d):
                errs.append(f"CSV480I LNKLST DATA SET {d} NOT FOUND")
    elif k == "SMFPRM":
        if not parse_smfprm(text)["types"]:
            errs.append("IEE952I SMFPRM HAS NO SYS(TYPE(...)): NO RECORDS WILL BE WRITTEN")
    elif k == "IEASYS":
        p = parse_ieasys(text)
        for key, pre in (("PROG", "PROG"), ("SMF", "SMFPRM"), ("SSN", "IEFSSN"), ("OMVS", "BPXPRM"), ("CMD", "COMMND")):
            if key in p and f"{pre}{p[key]}" not in datasets.members(PARMLIB):
                errs.append(f"IEA324I {pre}{p[key]} MEMBER NOT FOUND IN PARMLIB")
    return errs


# ------------------------------------------------------------------ install / IPL
def install():
    for lib in ("SYS1.LINKLIB", "ZLAB.SDFSRESL", "ZLAB.SDSNLOAD", "ZLAB.SBAQLIB"):
        if not datasets.exists(lib):
            datasets.allocate(lib, dsorg="PO", recfm="U", lrecl=0, volser="ZRES01")
    save({"jobs": {}, "dynamic_apf": []})
    return ipl(start_stcs=False)


def ipl(start_stcs=True):
    """Re-read PARMLIB the way an IPL does. Dynamic changes (SETPROG) are lost."""
    s = state.load(F, {"jobs": {}, "dynamic_apf": []})
    msgs = [f"IEA371I {PARMLIB} ON DEVICE 0A80 SELECTED FOR IPL PARAMETERS"]
    sysp = parse_ieasys(member_text("IEASYS00"))
    msgs.append("IEA246I LOAD   ID 00 SELECTED;  IEA246I NUCLST ID 00 SELECTED")
    msgs.append("IEE252I MEMBER IEASYS00 FOUND IN SYS1.PARMLIB: " + ",".join(f"{k}={v}" for k, v in sysp.items()))
    prog = f"PROG{sysp.get('PROG', '00')}"
    apf, lnk, errs = parse_prog(member_text(prog))
    msgs += errs
    smf = parse_smfprm(member_text(f"SMFPRM{sysp.get('SMF', '00')}"))
    ssn = parse_ssn(member_text(f"IEFSSN{sysp.get('SSN', '00')}"))
    bpx = parse_bpx(member_text(f"BPXPRM{sysp.get('OMVS', '00')}"))
    cmds = parse_cmd(member_text(f"COMMND{sysp.get('CMD', '00')}"))
    lost = s.get("dynamic_apf", [])
    if lost:
        msgs.append(f"IEA000I {len(lost)} DYNAMIC APF CHANGE(S) MADE WITH SETPROG WERE NOT IN {prog} AND ARE GONE: "
                    + " ".join(d["dsn"] for d in lost))
    s.update({"ipl": {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "load": "00", "ieasys": "00", "members": sysp},
              "apf": apf, "dynamic_apf": [], "lnklst": ["SYS1.LINKLIB"] + lnk, "smf": smf, "ssn": ssn,
              "bpx": bpx, "commands": cmds, "jobs": {}})
    save(s)
    msgs.append(f"CSV410I APF LIST BUILT FROM {prog}: {len(apf)} ENTRIES")
    msgs.append(f"IEE360I SMF NOW RECORDING ON SYS1.MAN1 TYPES {_types_str(smf['types'])}")
    state.syslog("IEA371I", f"IPL COMPLETE USING IEASYS00 / {prog}")
    if start_stcs:
        try:
            from . import zosconnect
            was = zosconnect.is_running()
            if was:
                zosconnect.stop()
            msgs.append("IEF352I ADDRESS SPACES ENDED BY THE IPL; COMMND00 STARTS:")
            for c in cmds:
                msgs.append(f"  {c}")
                if c.upper() == "S ZCSRV1":
                    ok, m = zosconnect.start()
                    msgs.append(f"    {m}")
        except ImportError:
            pass
    return "\n".join(msgs)


def _types_str(types):
    out, run = [], []
    for t in types + [None]:
        if run and (t is None or t != run[-1] + 1):
            out.append(f"{run[0]}:{run[-1]}" if len(run) > 1 else str(run[0]))
            run = []
        if t is not None:
            run.append(t)
    return ",".join(out)


def apf_list():
    s = st()
    return s["apf"] + s.get("dynamic_apf", [])


def apf_ok(dsn):
    """Is dsn APF authorized right now? (True when Day 6 isn't installed, so older days behave as before.)"""
    if not installed():
        return True
    return any(a["dsn"] == dsn.upper() for a in apf_list())


def smf_types():
    if not installed():
        return None
    s = st()
    return s["smf"]["types"] if s["smf"]["active"] else []


# ------------------------------------------------------------------ WLM classification
def wlm_policy():
    return json.loads(WLM.read_text(encoding="utf-8"))


def classify(subsystem, name):
    for rule in wlm_policy()["classification"]:
        if rule["subsystem"] == subsystem and fnmatch.fnmatchcase(name.upper(), rule["qualifier"]):
            return rule["service_class"]
    return "SYSOTHER"


def importance(srvclass):
    sc = wlm_policy()["service_classes"].get(srvclass)
    return sc["importance"] if sc else 6


def start_job(name, kind="STC", cpu_util=0.0, srvclass=None):
    """Lab helper: put a job/STC into the system (used by drills and perf)."""
    s = st()
    s["jobs"][name.upper()] = {"type": kind, "cpu_util": cpu_util,
                               "srvclass": srvclass or classify("STC" if kind == "STC" else "JES", name),
                               "started": time.time()}
    save(s)
    state.syslog("IEF403I", f"{name.upper()} - STARTED")


def running_jobs():
    return st()["jobs"] if installed() else {}


# ------------------------------------------------------------------ address spaces
SYSTEM_AS = ["*MASTER*", "PCAUTH", "RASP", "TRACE", "DUMPSRV", "XCFAS", "GRS", "SMSPDSE", "CONSOLE",
             "WLM", "ANTMAIN", "OMVS", "SMF", "RRS", "JES2", "VTAM", "TCPIP", "RACF"]


def address_spaces():
    """Build the D A,L view from what is actually up in the lab."""
    rows = []
    for n in SYSTEM_AS:
        rows.append((n, "SYS" if n.startswith("*") or n in ("PCAUTH", "RASP", "TRACE", "XCFAS", "GRS", "CONSOLE", "WLM", "SMF")
                     else "STC", "SYSSTC", "system"))
    try:
        from . import ims
        s = ims.sysstate()
        if s["status"] == "ACTIVE":
            rows += [("IMSA", "STC", "STCHIGH", "IMS control region"), ("IMSADLI", "STC", "STCHIGH", "DL/I separate address space"),
                     ("IMSADBRC", "STC", "STCHIGH", "database recovery control")]
            for r in s["regions"]:
                if r["status"] == "ACTIVE":
                    rows.append((f"IMSAMPP{r['id']}", "STC", "STCHIGH", f"MPP region, classes {','.join(map(str, r['classes']))}"))
        rows += [("DSNAMSTR", "STC", "STCHIGH", "DB2 system services"), ("DSNADBM1", "STC", "STCHIGH", "DB2 database services"),
                 ("DSNADIST", "STC", "STCHIGH", "DB2 distributed data facility")]
    except Exception:
        pass
    try:
        from . import cics, mq
        if cics.region()["status"] == "ACTIVE":
            rows.append(("CICSA", "STC", "STCHIGH", "CICS region"))
        if mq._qm()["status"] == "RUNNING":
            rows += [("QM01MSTR", "STC", "STCHIGH", "MQ queue manager"), ("QM01CHIN", "STC", "STCHIGH", "MQ channel initiator")]
    except Exception:
        pass
    try:
        from . import zosconnect
        rows.append(("BBGZANGL", "STC", "SYSSTC", "Liberty angel: authorized services for Liberty servers"))
        if zosconnect.is_running():
            rows.append(("ZCSRV1", "STC", "STCHIGH", "z/OS Connect server (Liberty)"))
    except Exception:
        pass
    for n, j in running_jobs().items():
        rows.append((n, j["type"], j["srvclass"], f"{'started task' if j['type'] == 'STC' else 'batch job'}"))
    return rows


def _cpu():
    try:
        from . import perf
        return perf.cpu_by_address_space(minutes=1)
    except Exception:
        return {}


def command(cmd):
    c = " ".join(cmd.strip().split()).upper()
    s = st()
    out = []
    if c in ("D A,L", "D A"):
        cpu = _cpu()
        rows = address_spaces()
        out.append(f"IEE114I {time.strftime('%H.%M.%S')} ACTIVITY  JOBS {sum(1 for r in rows if r[1] == 'JOB')}  "
                   f"STCS {sum(1 for r in rows if r[1] == 'STC')}  SYS {sum(1 for r in rows if r[1] == 'SYS')}")
        out.append(f"  {'ASID':<5} {'JOBNAME':<9} {'TYPE':<4} {'SRVCLASS':<10} {'CPU%':>5}  ROLE")
        for i, (n, t, sc, role) in enumerate(rows, 1):
            out.append(f"  {i:04X}  {n:<9} {t:<4} {sc:<10} {cpu.get(n, 0.0):>5.1f}  {role}")
    elif c.startswith("D A,"):
        name = c[4:]
        rows = [r for r in address_spaces() if fnmatch.fnmatchcase(r[0], name)]
        if not rows:
            return f"IEE115I {name} NOT FOUND"
        cpu = _cpu()
        for n, t, sc, role in rows:
            out.append(f"  {n} {t} SRVCLASS={sc} CPU%={cpu.get(n, 0.0):.1f}  {role}")
    elif c == "D PROG,APF":
        out.append(f"CSV450I {time.strftime('%H.%M.%S')} PROG,APF DISPLAY  FORMAT=DYNAMIC")
        out.append("  ENTRY VOLUME DSNAME                         SOURCE")
        for i, a in enumerate(apf_list(), 1):
            out.append(f"  {i:>4}  {a['vol']:<6} {a['dsn']:<30} {a['source']}")
    elif c == "D PROG,LNKLST":
        out.append("CSV470I LNKLST SET LNKLST00 (ACTIVE)")
        for i, d in enumerate(s["lnklst"], 1):
            out.append(f"  {i:>4}  {d}")
    elif c == "D SMF":
        out.append(f"IEE974I SMF {'ACTIVE' if s['smf']['active'] else 'NOT ACTIVE'}  TYPES {_types_str(s['smf']['types'])}  "
                   f"INTERVAL {s['smf']['interval']}")
    elif c == "D SSI":
        out.append("IEFJ100I SUBSYSTEMS: " + " ".join(s["ssn"]))
    elif c in ("D OMVS,O", "D OMVS,OPTIONS"):
        out.append("BPXO043I OMVS OPTIONS (BPXPRM00):")
        out += [f"  {k:<16} {v}" for k, v in sorted(s["bpx"].items())]
    elif c == "D IPLINFO":
        i = s["ipl"]
        out.append(f"IEE254I IPLINFO DISPLAY  SYSTEM IPLED AT {i['time']}  LOAD{i['load']}  IEASYS LIST = ({i['ieasys']})")
        out.append("  " + ",".join(f"{k}={v}" for k, v in i["members"].items()))
    elif c.startswith("SETPROG APF,"):
        m = re.match(r"SETPROG APF,(ADD|DELETE),DSNAME=([A-Z0-9#$@.]+),(SMS|VOLUME=\w+)", c)
        if not m:
            return "CSV400I SETPROG SYNTAX ERROR: SETPROG APF,ADD|DELETE,DSNAME=dsn,SMS"
        act, dsn = m.group(1), m.group(2)
        if act == "ADD":
            if any(a["dsn"] == dsn for a in apf_list()):
                return f"CSV411I DATA SET {dsn} IS ALREADY IN THE APF LIST"
            s.setdefault("dynamic_apf", []).append({"dsn": dsn, "vol": "*SMS*", "source": "SETPROG (dynamic)"})
            out.append(f"CSV410I DATA SET {dsn} ON VOLUME *SMS* ADDED TO APF LIST")
            out.append(f"        (dynamic only: add it to PROG{s['ipl']['members'].get('PROG', '00')} too or the next IPL removes it)")
        else:
            before = len(s["apf"]) + len(s["dynamic_apf"])
            s["apf"] = [a for a in s["apf"] if a["dsn"] != dsn]
            s["dynamic_apf"] = [a for a in s["dynamic_apf"] if a["dsn"] != dsn]
            out.append(f"CSV410I DATA SET {dsn} {'DELETED FROM' if before != len(s['apf']) + len(s['dynamic_apf']) else 'NOT IN'} APF LIST")
        save(s)
        state.syslog("CSV410I", f"SETPROG APF {act} {dsn}")
    elif re.match(r"^S \w+", c) or re.match(r"^P \w+", c):
        verb, name = c.split()[0], c.split()[1]
        if name == "ZCSRV1":
            from . import zosconnect
            if verb == "S":
                ok, m = zosconnect.start()
                return m
            return zosconnect.stop()
        if verb == "S":
            start_job(name, "STC")
            return f"IEF403I {name} - STARTED"
        if name in s["jobs"]:
            s["jobs"].pop(name)
            save(s)
            return f"IEF404I {name} - ENDED"
        return f"IEE341I {name} NOT ACTIVE"
    elif re.match(r"^C \w+", c):
        name = c.split()[1]
        if name not in s["jobs"]:
            return f"IEE341I {name} NOT ACTIVE"
        s["jobs"].pop(name)
        save(s)
        out.append(f"IEE301I {name} CANCEL COMMAND ACCEPTED")
        out.append(f"IEF450I {name} - ABEND=S222 U0000 REASON=00000000")
        state.syslog("IEF450I", f"{name} ABEND=S222 (CANCELLED BY OPERATOR)")
    elif c.startswith("RESET "):
        m = re.match(r"RESET (\w+),SRVCLASS=(\w+)", c)
        if not m:
            return "IEE535I RESET SYNTAX: RESET jobname,SRVCLASS=class"
        name, sc = m.groups()
        if name not in s["jobs"]:
            return f"IEE341I {name} NOT ACTIVE"
        if sc not in wlm_policy()["service_classes"]:
            return f"IWM040I SERVICE CLASS {sc} NOT IN ACTIVE POLICY"
        s["jobs"][name]["srvclass"] = sc
        save(s)
        out.append(f"IWM063I WLM RESET OF {name} TO SERVICE CLASS {sc} COMPLETED")
        state.syslog("IWM063I", f"{name} RESET TO {sc}")
    else:
        return f"IEE305I {cmd} COMMAND INVALID IN THE LAB"
    return "\n".join(out)


def parmlib(action, member=None, text=None):
    member = (member or "").upper()
    if action == "list":
        return "\n".join(datasets.members(PARMLIB))
    if action == "show":
        return member_text(member)
    if action == "check":
        names = [member] if member else datasets.members(PARMLIB)
        out = []
        for n in names:
            errs = check_member(n)
            out.append(f"{n:<9} {'OK' if not errs else 'PROBLEMS'}")
            out += [f"    {e}" for e in errs]
        return "\n".join(out)
    if action in ("add", "del"):
        lines = datasets.read(f"{PARMLIB}({member})")
        if action == "add":
            lines.append(text)
        else:
            lines = [l for l in lines if text.upper() not in l.upper()]
        datasets.write(f"{PARMLIB}({member})", [l.rstrip() for l in lines])
        state.syslog("IEC000I", f"{PARMLIB}({member}) UPDATED ({action}) - TAKES EFFECT AT NEXT IPL")
        return f"{PARMLIB}({member}) updated. It is read at the next IPL; use SETPROG for an immediate change.\n" + \
            "\n".join(f"  {e}" for e in check_member(member))
    raise ZosError("usage: zos parmlib list|show|check|add|del MEMBER [text]")
