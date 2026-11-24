"""Day 1: JCL and a mini JES (job entry subsystem).

JCL tells z/OS *what to run* (EXEC PGM=) and *which data it gets* (DD statements).
A program never opens a file by name; it opens a DD name, and the JCL connects
that DD name to a data set. That is why the same COBOL program can run against
test data in DEV and real data in PROD with only the JCL changed.

Supported here: JOB, EXEC PGM= PARM= COND=, DD (DSN, DISP, DCB/RECFM/LRECL,
SPACE, DSORG, SYSOUT, DUMMY, * and DATA in-stream), continuation lines,
temporary &&data sets, &SYSUID, IF/THEN/ELSE/ENDIF on RC and ABEND, STEPLIB.

Programs: IEFBR14 IEBGENER IDCAMS SORT IKJEFT01 (TSO batch / RACF) ASMA90 ASMRUN
IGYCRCTL (COBOL compile via GnuCOBOL) DFSRRC00 (IMS BMP) GIMSMP (SMP/E) and any
program you compiled into ZLAB.LOADLIB. A program that is not there abends S806.
"""
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import abend, datasets, state


class JclError(Exception):
    pass


class StepAbend(Exception):
    def __init__(self, code, detail=""):
        super().__init__(f"{code} {detail}")
        self.code, self.detail = code, detail


def split_ops(s):
    out, cur, depth, q = [], "", 0, False
    for ch in s:
        if ch == "'":
            q = not q
        elif not q and ch == "(":
            depth += 1
        elif not q and ch == ")":
            depth -= 1
        if ch == "," and depth == 0 and not q:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out


def kv(ops):
    d, pos = {}, []
    for o in split_ops(ops):
        if "=" in o and not o.startswith("'"):
            k, v = o.split("=", 1)
            d[k.strip().upper()] = v.strip()
        else:
            pos.append(o.strip())
    return d, pos


def unparen(v):
    v = v.strip()
    if v.startswith("(") and v.endswith(")"):
        v = v[1:-1]
    return [x.strip() for x in split_ops(v)]


def parse(text, sysuid="ZLABUSR"):
    """Turn JCL text into a list of statements: dicts with name, op, ops, data."""
    lines = text.replace("&SYSUID", sysuid).splitlines()
    stmts, i = [], 0
    while i < len(lines):
        line = lines[i].rstrip()[:72]
        i += 1
        if not line.strip() or line.startswith("//*"):
            continue
        if line.startswith("/*"):
            continue
        if not line.startswith("//"):
            raise JclError(f"IEFC605I UNIDENTIFIED OPERATION FIELD: {line[:30]}")
        if line.strip() == "//":
            break
        body = line[2:]
        name = ""
        if body and body[0] != " ":
            name, _, body = body.partition(" ")
        parts = body.strip().split(None, 1)
        op = parts[0].upper() if parts else ""
        rest = parts[1] if len(parts) > 1 else ""
        ops = _operand_field(rest)
        # continuation: operand field ends with a comma
        while ops.endswith(",") and i < len(lines) and lines[i].startswith("// "):
            ops += _operand_field(lines[i][2:].strip())
            i += 1
        st = {"name": name.upper(), "op": op, "ops": ops, "data": None}
        if op == "DD" and (ops.strip() in ("*", "DATA") or ops.startswith("*,") or ops.startswith("DATA,")):
            data = []
            while i < len(lines):
                l = lines[i].rstrip("\n")
                if l.startswith("/*") or (ops.strip() == "*" and l.startswith("//")):
                    if l.startswith("/*"):
                        i += 1
                    break
                data.append(l)
                i += 1
            st["data"] = data
        if op == "IF":
            st["ops"] = rest.strip()
        stmts.append(st)
    return stmts


def _operand_field(s):
    out, q = "", False
    for ch in s:
        if ch == "'":
            q = not q
        if ch == " " and not q:
            break
        out += ch
    return out


class Ctx:
    """What a running program can see: its PARM and its DD statements."""

    def __init__(self, job, step, dds, parm):
        self.job, self.step, self.dds, self.parm = job, step, dds, parm
        self.sysout = {}

    def has(self, dd):
        return dd in self.dds

    def read(self, dd):
        d = self.dds.get(dd)
        if d is None:
            raise StepAbend("S013", f"-10 DD {dd} missing (IEC130I {dd} DD STATEMENT MISSING)")
        if d.get("dummy"):
            return []
        if d.get("data") is not None:
            return list(d["data"])
        out = []
        for dsn in d["concat"]:
            out += datasets.read(dsn)
        return out

    def write(self, dd, lines, append=False):
        d = self.dds.get(dd)
        if d is None:
            raise StepAbend("S013", f"-10 DD {dd} missing")
        if d.get("dummy"):
            return
        if d.get("sysout"):
            self.sysout.setdefault(dd, []).extend(lines)
            return
        datasets.write(d["dsn"], lines, append=append or d.get("disp") == "MOD")

    def path(self, dd):
        d = self.dds[dd]
        base, mem = datasets.split_member(d["dsn"])
        e = datasets.info(base)
        p = state.home() / "dasd" / e["volser"] / base
        return p / mem if mem else p


def _cond_true(cond, rcs):
    """COND=(code,op) bypasses the step if 'code op RC' is true for any earlier step."""
    if not cond:
        return False
    c = cond.strip().upper()
    if c in ("EVEN", "ONLY"):
        return False
    tests = []
    inner = unparen(c)
    if inner and inner[0].startswith("("):
        tests = [unparen(t) for t in inner]
    else:
        tests = [inner]
    ops = {"GT": lambda a, b: a > b, "GE": lambda a, b: a >= b, "EQ": lambda a, b: a == b,
           "LT": lambda a, b: a < b, "LE": lambda a, b: a <= b, "NE": lambda a, b: a != b}
    for t in tests:
        code, op = int(t[0]), t[1]
        for rc in rcs:
            if rc is not None and ops[op](code, rc):
                return True
    return False


def _if_true(expr, steps):
    e = expr.upper().replace("THEN", "").strip()
    if e.startswith("(") and e.endswith(")"):
        e = e[1:-1].strip()
    if "ABEND" in e:
        any_abend = any(s.get("abend") for s in steps)
        return (not any_abend) if ("NOT" in e or "¬" in e) else any_abend
    m = re.match(r"^(?:([A-Z0-9#$@]+)\.)?RC\s*(=|EQ|<|LT|>|GT|<=|LE|>=|GE|NE|¬=|!=)\s*(\d+)$", e)
    if not m:
        raise JclError(f"IEFC013I unsupported IF expression {expr}")
    stepname, op, n = m.group(1), m.group(2), int(m.group(3))
    rcs = [s["rc"] for s in steps if (not stepname or s["name"] == stepname) and s.get("rc") is not None]
    rc = max(rcs) if rcs else 0
    return {"=": rc == n, "EQ": rc == n, "<": rc < n, "LT": rc < n, ">": rc > n, "GT": rc > n,
            "<=": rc <= n, "LE": rc <= n, ">=": rc >= n, "GE": rc >= n, "NE": rc != n,
            "¬=": rc != n, "!=": rc != n}[op]


def _next_jobid():
    n = state.load("jes.json", {"next": 1})
    jid = f"JOB{n['next']:05d}"
    n["next"] += 1
    state.save("jes.json", n)
    return jid


def submit(text, sysuid="ZLABUSR"):
    stmts = parse(text, sysuid)
    if not stmts or stmts[0]["op"] != "JOB":
        raise JclError("IEFC452I JOB NOT RUN - JCL ERROR (first statement must be JOB)")
    jobname = stmts[0]["name"]
    jobid = _next_jobid()
    t_job = time.time()
    log = [f"$HASP373 {jobname} STARTED - {jobid}"]
    state.syslog("$HASP373", f"{jobname} STARTED {jobid}")
    steps, temps = [], []
    # group statements into steps
    plan, cur = [], None
    for st in stmts[1:]:
        if st["op"] == "EXEC":
            cur = {"name": st["name"], "exec": st, "dds": []}
            plan.append(("STEP", cur))
        elif st["op"] == "DD":
            if cur is None:
                if st["name"] in ("JOBLIB",):
                    continue
                raise JclError(f"IEF605I DD {st['name']} before any EXEC")
            if st["name"] == "" and cur["dds"]:
                cur["dds"][-1].setdefault("concat_more", []).append(st)   # concatenation
            else:
                cur["dds"].append(st)
        elif st["op"] in ("IF", "ELSE", "ENDIF"):
            plan.append((st["op"], st))
            cur = None
        elif st["op"] in ("SET", "JCLLIB", "OUTPUT"):
            continue
        else:
            raise JclError(f"IEFC605I UNIDENTIFIED OPERATION FIELD {st['op']}")
    active = [True]
    abended = False
    for kind, item in plan:
        if kind == "IF":
            active.append(active[-1] and _if_true(item["ops"], steps))
            continue
        if kind == "ELSE":
            parent = active[-2] if len(active) > 1 else True
            active[-1] = parent and not active[-1]
            continue
        if kind == "ENDIF":
            active.pop()
            continue
        step = item
        e, _ = kv(step["exec"]["ops"])
        pgm = e.get("PGM", "").upper()
        cond = e.get("COND", "")
        parm = e.get("PARM", "").strip("'")
        if parm.startswith("(") and parm.endswith(")"):
            parm = parm[1:-1].strip("'")
        rec = {"name": step["name"], "pgm": pgm, "rc": None, "abend": None}
        cu = cond.upper()
        if not active[-1] or (abended and cu not in ("EVEN", "ONLY")) or (cu == "ONLY" and not abended) \
                or _cond_true(cond, [s["rc"] for s in steps]):
            rec["flushed"] = True
            log.append(f"IEF272I {jobname} {step['name']} - STEP WAS NOT EXECUTED.")
            steps.append(rec)
            continue
        ctx, dds = None, {}
        t_step = time.time()
        try:
            for dd in step["dds"]:
                dds[dd["name"]] = _alloc_dd(dd, jobid, temps, log)
            ctx = Ctx(jobname, step["name"], dds, parm)
            rc = run_program(pgm, ctx)
            rec["rc"] = rc
            _disp_end(dds, normal=True, log=log)
            log.append(f"IEF142I {jobname} {step['name']} - STEP WAS EXECUTED - COND CODE {rc:04d}")
        except StepAbend as a:
            abended = True
            rec["abend"] = a.code
            _disp_end(dds, normal=False, log=log)
            log.append(f"IEA995I SYMPTOM DUMP OUTPUT  {a.code} {a.detail}")
            log.append(f"IEF450I {jobname} {step['name']} - ABEND={a.code} REASON=00000000")
            log.append("        " + abend.explain(a.code).replace("\n", "\n        "))
            state.syslog("IEF450I", f"{jobname} {step['name']} - ABEND={a.code}")
        except (datasets.DatasetError, JclError) as err:
            abended = True
            rec["abend"] = "JCLERR"
            log.append(f"{err}")
            log.append(f"IEF272I {jobname} {step['name']} - STEP WAS NOT EXECUTED (JCL ERROR).")
        if ctx:
            for dd, lines in ctx.sysout.items():
                log.append(f"--- {step['name']}.{dd} ---")
                log.extend(lines)
        rec["elapsed_ms"] = (time.time() - t_step) * 1000
        steps.append(rec)
    for t in temps:
        if datasets.exists(t):
            datasets.delete(t)
    rcs = [s["rc"] for s in steps if s["rc"] is not None]
    maxcc = max(rcs) if rcs else 0
    ab = next((s["abend"] for s in steps if s.get("abend")), None)
    end = f"ABEND={ab}" if ab else f"RC={maxcc:04d}"
    try:                                     # Day 6: SMF type 30 job accounting
        from . import smf
        for srec in steps:
            smf.write(30, {"record": "STEP", "jobname": jobname, "jobid": jobid, "step": srec["name"],
                           "pgm": srec["pgm"], "rc": srec["rc"], "abend": srec["abend"],
                           "elapsed_ms": round(srec.get("elapsed_ms", 0), 1), "flushed": bool(srec.get("flushed"))})
        smf.write(30, {"record": "JOB", "jobname": jobname, "jobid": jobid, "steps": len(steps), "result": end,
                       "elapsed_ms": round((time.time() - t_job) * 1000, 1)})
    except ImportError:
        pass
    log.append(f"$HASP395 {jobname} ENDED - {end}")
    state.syslog("$HASP395", f"{jobname} ENDED - {end}")
    spool = state.sub("spool") / f"{jobid}.txt"
    spool.write_text("\n".join(log) + "\n", encoding="utf-8")
    return {"jobid": jobid, "jobname": jobname, "steps": steps, "maxcc": maxcc, "abend": ab, "log": log}


def _alloc_dd(dd, jobid, temps, log):
    o, pos = kv(dd["ops"])
    if dd["data"] is not None:
        return {"data": dd["data"]}
    if "DUMMY" in [p.upper() for p in pos]:
        return {"dummy": True}
    if "SYSOUT" in o:
        return {"sysout": True}
    dsn = o.get("DSN") or o.get("DSNAME")
    if not dsn:
        raise JclError(f"IEF630I DD {dd['name']} has no DSN, SYSOUT, DUMMY or *")
    if dsn.startswith("&&"):
        dsn = f"SYSTMP.{jobid}.{dsn[2:].upper()}"
        temps.append(dsn)
    dsn = dsn.upper()
    disp = unparen(o.get("DISP", "SHR")) + ["", ""]
    status = disp[0].upper() or "NEW"
    normal = disp[1].upper() or ("DELETE" if status == "NEW" and dsn.startswith("SYSTMP.") else ("CATLG" if status == "NEW" else "KEEP"))
    abnormal = disp[2].upper() or ("DELETE" if status == "NEW" else normal)
    base, mem = datasets.split_member(dsn)
    if status == "NEW":
        dcb = {}
        if "DCB" in o:
            for x in unparen(o["DCB"]):
                if "=" in x:
                    k, v = x.split("=", 1)
                    dcb[k.upper()] = v
        for k in ("RECFM", "LRECL", "DSORG"):
            if k in o:
                dcb[k] = o[k]
        space = unparen(o.get("SPACE", "(TRK,(1,1))"))
        dirblks = unparen(space[1]) if len(space) > 1 else []
        dsorg = dcb.get("DSORG", "PO" if len(dirblks) > 2 or o.get("DSNTYPE", "").upper() in ("LIBRARY", "PDS") else "PS")
        datasets.allocate(base, dsorg=dsorg, recfm=dcb.get("RECFM", "FB"), lrecl=int(dcb.get("LRECL", 80)))
        log.append(f"IGD101I SMS ALLOCATED TO DDNAME ({dd['name']}) DSN ({base})")
    else:
        if not datasets.exists(base):
            raise datasets.DatasetError(f"IEF212I {dd['name']} - DATA SET NOT FOUND {base}")
    concat = [dsn]
    for extra in dd.get("concat_more", []):
        eo, _ = kv(extra["ops"])
        concat.append(eo["DSN"].upper())
    return {"dsn": dsn, "disp": status, "normal": normal, "abnormal": abnormal, "concat": concat}


def _disp_end(dds, normal, log):
    for name, d in dds.items():
        if "dsn" not in d:
            continue
        action = d["normal"] if normal else d["abnormal"]
        base, _ = datasets.split_member(d["dsn"])
        if action == "DELETE" and datasets.exists(base) and not base.startswith("SYSTMP."):
            datasets.delete(base)
            log.append(f"IEF285I   {base} DELETED")


# ------------------------------------------------------------------ programs
def run_program(pgm, ctx):
    builtin = PROGRAMS.get(pgm)
    if builtin:
        return builtin(ctx)
    return run_loadmodule(pgm, ctx)


def loadlib_dir():
    return state.sub("loadlib")


def run_loadmodule(pgm, ctx):
    """Run a compiled COBOL program. Data set DDs are passed as DD_<name> variables (GnuCOBOL convention)."""
    lib = loadlib_dir()
    exe = lib / (pgm + (".exe" if os.name == "nt" else ""))
    twin = lib / (pgm + ".twin")
    if not exe.exists() and not twin.exists():
        raise StepAbend("S806", f"module {pgm} not found in STEPLIB/LINKLIST (compile it with IGYCRCTL first)")
    env = os.environ.copy()
    tmp_outputs = {}
    for dd, d in ctx.dds.items():
        if "dsn" in d:
            env["DD_" + dd] = str(ctx.path(dd))
        elif d.get("data") is not None or d.get("sysout") or d.get("dummy"):
            fd, p = tempfile.mkstemp(prefix=dd)
            os.close(fd)
            Path(p).write_text("\n".join(d.get("data") or []) + ("\n" if d.get("data") else ""), encoding="utf-8")
            env["DD_" + dd] = p
            tmp_outputs[dd] = p
    if exe.exists():
        proc = subprocess.run([str(exe)], env=env, capture_output=True, text=True, input=ctx.parm + "\n")
        out, rc = proc.stdout.splitlines(), proc.returncode
    else:
        from . import programs          # Day 2 module: only needed when a Python twin runs
        out, rc = programs.run_twin_batch(pgm, env, ctx.parm)
    for dd, p in tmp_outputs.items():
        if ctx.dds[dd].get("sysout"):
            ctx.sysout.setdefault(dd, []).extend(Path(p).read_text(encoding="utf-8").splitlines())
        os.unlink(p)
    for line in out:
        if line.startswith("ABEND="):
            raise StepAbend(line.split("=", 1)[1].strip(), "raised by program")
    ctx.sysout.setdefault("SYSOUT", []).extend(out)
    return rc


def p_iefbr14(ctx):
    return 0


def p_iebgener(ctx):
    if not ctx.has("SYSUT1") or not ctx.has("SYSUT2"):
        ctx.sysout.setdefault("SYSPRINT", []).append("IEB311I CONFLICTING DCB PARAMETERS / missing SYSUT1 or SYSUT2")
        return 12
    recs = ctx.read("SYSUT1")
    ctx.write("SYSUT2", recs)
    ctx.sysout.setdefault("SYSPRINT", []).append(f"PROCESSING ENDED AT EOD - {len(recs)} RECORDS COPIED")
    return 0


def p_idcams(ctx):
    out = ctx.sysout.setdefault("SYSPRINT", [])
    text = " ".join(l[:72].strip() for l in ctx.read("SYSIN") if not l.strip().startswith("/*"))
    text = text.replace(" -", " ")
    cmds = [c.strip() for c in re.split(r"(?=\b(?:DELETE|LISTCAT|REPRO|PRINT|SET|DEFINE)\b)", text) if c.strip()]
    maxcc, lastcc = 0, 0
    for c in cmds:
        out.append(f"IDCAMS  {c}")
        verb = c.split()[0].upper()
        try:
            if verb == "SET":
                m = re.search(r"(LASTCC|MAXCC)\s*=\s*(\d+)", c.upper())
                if m and m.group(1) == "MAXCC":
                    maxcc = int(m.group(2))
                elif m:
                    lastcc = int(m.group(2))
                continue
            if verb == "DELETE":
                dsn = c.split()[1].strip("'")
                datasets.delete(dsn)
                out.append(f"IDC0550I ENTRY (A) {dsn.upper()} DELETED")
                lastcc = 0
            elif verb == "LISTCAT":
                m = re.search(r"(?:LEVEL|LVL|ENTRIES|ENT)\(([^)]*)\)", c, re.I)
                cat = datasets.listcat(m.group(1) if m else "")
                for k, v in cat.items():
                    out.append(f"NONVSAM ------- {k:<44} {v['dsorg']} {v['recfm']} LRECL={v['lrecl']} VOL={v['volser']}")
                out.append(f"THE NUMBER OF ENTRIES PROCESSED WAS: {len(cat)}")
                lastcc = 0 if cat else 4
            elif verb == "REPRO":
                i = re.search(r"(?:INDATASET|IDS)\(([^)]*)\)", c, re.I)
                o = re.search(r"(?:OUTDATASET|ODS)\(([^)]*)\)", c, re.I)
                ifl = re.search(r"(?:INFILE|IFILE)\(([^)]*)\)", c, re.I)
                ofl = re.search(r"(?:OUTFILE|OFILE)\(([^)]*)\)", c, re.I)
                recs = datasets.read(i.group(1)) if i else ctx.read(ifl.group(1).upper())
                if o:
                    datasets.write(o.group(1), recs)
                else:
                    ctx.write(ofl.group(1).upper(), recs)
                out.append(f"IDC0005I NUMBER OF RECORDS PROCESSED WAS {len(recs)}")
                lastcc = 0
            elif verb == "PRINT":
                i = re.search(r"(?:INDATASET|IDS)\(([^)]*)\)", c, re.I)
                recs = datasets.read(i.group(1)) if i else ctx.read(re.search(r"INFILE\(([^)]*)\)", c, re.I).group(1).upper())
                out.extend(recs)
                out.append(f"IDC0005I NUMBER OF RECORDS PROCESSED WAS {len(recs)}")
                lastcc = 0
            else:
                out.append(f"IDC3211I KEYWORD {verb} IS IMPROPER")
                lastcc = 12
        except datasets.DatasetError as err:
            out.append(f"IDC3012I {err}")
            lastcc = 8
        out.append(f"IDC0001I FUNCTION COMPLETED, HIGHEST CONDITION CODE WAS {lastcc}")
        maxcc = max(maxcc, lastcc)
    return maxcc


def p_sort(ctx):
    out = ctx.sysout.setdefault("SYSOUT", [])
    ctl = " ".join(l.strip() for l in ctx.read("SYSIN")).upper()
    recs = ctx.read("SORTIN")
    inc = re.search(r"INCLUDE COND=\((\d+),(\d+),CH,EQ,C'([^']*)'\)", ctl)
    if inc:
        s, n, v = int(inc.group(1)), int(inc.group(2)), inc.group(3)
        recs = [r for r in recs if r[s - 1:s - 1 + n] == v.ljust(n)[:n]]
    m = re.search(r"SORT FIELDS=\(([^)]*)\)", ctl)
    if m and "COPY" not in m.group(1):
        f = m.group(1).split(",")
        keys = [(int(f[i]), int(f[i + 1]), f[i + 3]) for i in range(0, len(f) - 3, 4)]
        for s, n, order in reversed(keys):
            recs.sort(key=lambda r: r[s - 1:s - 1 + n], reverse=(order == "D"))
    ctx.write("SORTOUT", recs)
    out.append(f"ICE054I 0 RECORDS - IN: {len(recs)}, OUT: {len(recs)}")
    return 0


def p_ikjeft01(ctx):
    from . import racf
    out = ctx.sysout.setdefault("SYSTSPRT", [])
    lines, buf = [], ""
    for l in ctx.read("SYSTSIN"):
        l = l[:72].rstrip()
        if l.endswith("-") or l.endswith("+"):
            buf += l[:-1] + " "
            continue
        lines.append((buf + l).strip())
        buf = ""
    rc = 0
    for cmd in lines:
        if not cmd:
            continue
        out.append(f"READY\n {cmd}")
        try:
            out.extend(racf.run(cmd).splitlines())
        except racf.RacfError as err:
            out.append(str(err))
            rc = max(rc, 8)
        except (KeyError, IndexError) as err:
            out.append(f"IKJ56702I INVALID OPERAND {err}")
            rc = max(rc, 12)
    out.append("READY\nEND")
    return rc


def _source_from(ctx, dd="SYSIN"):
    return ctx.read(dd)


def p_asma90(ctx, run=False):
    from . import hlasm
    out = ctx.sysout.setdefault("SYSPRINT", [])
    src = "\n".join(_source_from(ctx))
    try:
        prog = hlasm.Program(src)
    except (hlasm.Abend, ValueError) as err:
        out.append(f"ASMA057E {err}")
        out.append("ASMA90 ENDED, HIGHEST SEVERITY 8")
        return 8
    out.append("  LOC   SOURCE STATEMENT")
    out.extend(prog.listing)
    out.append("ASMA90 ASSEMBLY COMPLETE, HIGHEST SEVERITY 0")
    if not run:
        return 0
    try:
        rc = prog.run()
    except hlasm.Abend as a:
        ctx.sysout.setdefault("SYSOUT", []).extend(prog.output)
        ctx.sysout.setdefault("SYSUDUMP", []).append(prog.regs_dump())
        raise StepAbend(a.code, str(a))
    ctx.sysout.setdefault("SYSOUT", []).extend(f"+{t}" for t in prog.output)
    return rc


def p_igycrctl(ctx):
    """COBOL compile + link: SYSIN = source, SYSLIB = copybook library, SYSLMOD = load library member."""
    try:
        from . import programs          # Day 2 module (Python twins)
        twins = programs.TWINS
    except ImportError:
        twins = {}
    out = ctx.sysout.setdefault("SYSPRINT", [])
    src = ctx.read("SYSIN")
    name = None
    if ctx.has("SYSLMOD"):
        _, name = datasets.split_member(ctx.dds["SYSLMOD"]["dsn"])
    if not name:
        m = re.search(r"PROGRAM-ID\.\s+([A-Z0-9]+)", "\n".join(src), re.I)
        name = m.group(1).upper() if m else "TEMPNAME"
    work = Path(tempfile.mkdtemp())
    try:
        (work / f"{name}.cbl").write_text("\n".join(src) + "\n", encoding="utf-8")
        if ctx.has("SYSLIB"):
            for dsn in ctx.dds["SYSLIB"]["concat"]:
                for m in datasets.members(dsn):
                    (work / f"{m}.cpy").write_text("\n".join(datasets.read(f"{dsn}({m})")) + "\n", encoding="utf-8")
        cobc = shutil.which("cobc")
        target = loadlib_dir() / (name + (".exe" if os.name == "nt" else ""))
        if not cobc:
            if name in twins:
                (loadlib_dir() / f"{name}.twin").write_text("python twin\n", encoding="utf-8")
                out.append(f"IGYSC0001-W GnuCOBOL (cobc) is not installed on this machine. {name} was linked")
                out.append("            to its Python twin so the lab still runs. CI compiles the real COBOL.")
                return 4
            out.append("IGYSC0002-S no COBOL compiler (cobc) and no Python twin for this program")
            return 12
        proc = subprocess.run([cobc, "-x", "-fixed", "-fassign-clause=ibm", "-I", str(work),
                               "-o", str(target), str(work / f"{name}.cbl")],
                              capture_output=True, text=True)
        for l in (proc.stdout + proc.stderr).splitlines():
            if "_FORTIFY_SOURCE" in l or "location of the previous definition" in l:
                continue                     # harmless distro compiler-flag noise
            out.append(l.replace(str(work) + os.sep, ""))
        if proc.returncode:
            out.append(f"IGYSC0099-S compilation of {name} failed (RC=12)")
            return 12
        (loadlib_dir() / f"{name}.twin").unlink(missing_ok=True)
        out.append(f"IGYSC0000-I {name} compiled and link-edited into ZLAB.LOADLIB({name}), RC=0")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def p_dfsrrc00(ctx):
    from . import ims
    return ims.run_bmp_step(ctx)


def p_gimsmp(ctx):
    from . import smpe
    text = "\n".join(ctx.read("SMPCNTL"))
    rc, lines = smpe.run_commands(text)
    ctx.sysout.setdefault("SMPOUT", []).extend(lines)
    return rc


PROGRAMS = {
    "IEFBR14": p_iefbr14, "IEBGENER": p_iebgener, "ICEGENER": p_iebgener, "IDCAMS": p_idcams,
    "SORT": p_sort, "ICEMAN": p_sort, "IKJEFT01": p_ikjeft01, "IKJEFT1B": p_ikjeft01,
    "ASMA90": p_asma90, "ASMRUN": lambda c: p_asma90(c, run=True), "IGYCRCTL": p_igycrctl,
    "DFSRRC00": p_dfsrrc00, "GIMSMP": p_gimsmp,
}
