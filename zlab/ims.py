"""Day 2: IMS, the hierarchical database (IMS DB) and transaction manager (IMS TM).

IMS DB stores *segments* in a tree defined by a DBD (ims/CUSTDB.dbd):
CUSTOMER -> ACCOUNT -> TXN. Programs never see the whole database; they see the
PCBs in their PSB (ims/*.psb), which list the sensitive segments and a PROCOPT
(G get, I insert, R replace, D delete, A all).

Programs talk to IMS with DL/I calls and check a two-character status code:
  GU  get unique              '  ' found     GE  not found
  GN  get next                GB  end of database
  GNP get next within parent  II  duplicate key on insert
  GHU/GHN/GHNP  get and hold  DJ  REPL/DLET without a hold first
  ISRT insert   REPL replace  AM  call not allowed by PROCOPT
  DLET delete                 DA  REPL tried to change the key

IMS TM queues input messages by transaction code and schedules them into
message processing regions (MPPs) by class. Operators control it with
commands: /DIS TRAN, /STA TRAN, /STO TRAN, /DIS DB, /DIS ACTIVE, /DIS Q, ...
"""
import copy
import json
import re
import time
from pathlib import Path

from . import programs, state
from . import copybook as cb

IMSDIR = state.REPO / "ims"
OPS = {"=": "EQ", "EQ": "EQ", ">": "GT", "GT": "GT", "<": "LT", "LT": "LT", ">=": "GE", "GE": "GE",
       "=>": "GE", "<=": "LE", "LE": "LE", "=<": "LE", "¬=": "NE", "NE": "NE", "!=": "NE"}


class ImsError(Exception):
    pass


class ImsAbend(Exception):
    def __init__(self, code, detail=""):
        super().__init__(f"{code} {detail}")
        self.code = code


# ------------------------------------------------------------------ DBD / PSB
def _macro_stmts(text):
    for line in text.splitlines():
        if not line.strip() or line.startswith("*"):
            continue
        parts = line.split(None, 2)
        if len(parts) < 2:
            continue
        op, ops = parts[0], parts[1]
        yield op.upper(), _kw(ops)


def _kw(ops):
    out, cur, depth = {}, "", 0
    items = []
    for ch in ops:
        if ch == "(":
            depth += 1
        if ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            items.append(cur)
            cur = ""
        else:
            cur += ch
    items.append(cur)
    for it in items:
        if "=" in it:
            k, v = it.split("=", 1)
            out[k.upper()] = v
    return out


def load_dbd(name):
    segs, order = {}, []
    current = None
    for op, kw in _macro_stmts((IMSDIR / f"{name}.dbd").read_text(encoding="utf-8")):
        if op == "SEGM":
            current = kw["NAME"]
            segs[current] = {"parent": None if kw["PARENT"] == "0" else kw["PARENT"],
                             "bytes": int(kw["BYTES"]), "fields": {}, "key": None}
            order.append(current)
        elif op == "FIELD":
            n = kw["NAME"]
            key = False
            if n.startswith("("):
                parts = n.strip("()").split(",")
                n, key = parts[0], len(parts) > 1 and parts[1] == "SEQ"
            f = {"start": int(kw["START"]) - 1, "bytes": int(kw["BYTES"])}
            segs[current]["fields"][n] = f
            if key:
                segs[current]["key"] = n
    return {"name": name, "segments": segs, "order": order}


def load_psb(name):
    pcbs = []
    for op, kw in _macro_stmts((IMSDIR / f"{name}.psb").read_text(encoding="utf-8")):
        if op == "PCB" and kw.get("TYPE") == "DB":
            pcbs.append({"dbd": kw["DBDNAME"], "procopt": kw.get("PROCOPT", "G"), "sensegs": []})
        elif op == "SENSEG":
            pcbs[-1]["sensegs"].append(kw["NAME"])
    if not pcbs:
        raise ImsError(f"PSB {name} has no DB PCB")
    return {"name": name, "pcbs": pcbs}


# ------------------------------------------------------------------ database
def _dbfile(dbd):
    return f"ims/{dbd}.json"


def load_db(dbd):
    return state.load(_dbfile(dbd), [])


def save_db(dbd, roots):
    state.save(_dbfile(dbd), roots)


def field(dbd, seg, data, fname):
    f = dbd["segments"][seg]["fields"][fname]
    return data[f["start"]:f["start"] + f["bytes"]]


def keyval(dbd, seg, data):
    k = dbd["segments"][seg]["key"]
    return field(dbd, seg, data, k) if k else ""


def _sort_children(dbd, node):
    order = dbd["order"]
    node["children"].sort(key=lambda c: (order.index(c["seg"]), keyval(dbd, c["seg"], c["data"])))


def parse_ssa(ssa):
    """'ACCOUNT (ACCTNO  =1000000001)' -> ('ACCOUNT', [('ACCTNO','EQ','1000000001')])"""
    ssa = ssa.strip()
    m = re.match(r"^([A-Z0-9#$@]{1,8})\s*(?:\*[A-Z-]+)?\s*(?:\((.*)\))?$", ssa, re.I)
    if not m:
        raise ImsError(f"bad SSA {ssa!r} (status AJ)")
    quals = []
    if m.group(2):
        for part in re.split(r"[&*]", m.group(2)):
            q = re.match(r"^\s*([A-Z0-9#$@]{1,8})\s*(¬=|!=|>=|<=|=>|=<|=|>|<|EQ|GT|LT|GE|LE|NE)\s*(.*?)\s*$", part, re.I)
            if not q:
                raise ImsError(f"bad qualification {part!r} (status AJ)")
            quals.append((q.group(1).upper(), OPS[q.group(2).upper()], q.group(3)))
    return m.group(1).upper(), quals


def _cmp(a, op, b):
    return {"EQ": a == b, "GT": a > b, "LT": a < b, "GE": a >= b, "LE": a <= b, "NE": a != b}[op]


class PCB:
    """A program's view of one database: position, hold, last status code."""

    def __init__(self, psb_name, pcb_index=0):
        psb = load_psb(psb_name)
        self.psb = psb_name
        p = psb["pcbs"][pcb_index]
        self.dbd = load_dbd(p["dbd"])
        self.procopt, self.sensegs = p["procopt"], p["sensegs"]
        self.roots = load_db(p["dbd"])
        self.pos = -1           # index into the hierarchical sequence
        self.parent_pos = None  # set by GU/GN for GNP
        self.held = None
        self.status = "  "
        self.segname = ""
        self.dirty = False

    # hierarchical sequence: list of (path of nodes)
    def _flat(self):
        out = []

        def walk(node, path):
            if node["seg"] not in self.sensegs:
                return
            p = path + [node]
            out.append(p)
            for c in node["children"]:
                walk(c, p)
        for r in self.roots:
            walk(r, [])
        return out

    def _matches(self, path, ssas):
        target = ssas[-1][0] if ssas else None
        if target and path[-1]["seg"] != target:
            return False
        for seg, quals in ssas:
            node = next((n for n in path if n["seg"] == seg), None)
            if node is None:
                return False
            for fname, op, val in quals:
                f = self.dbd["segments"][seg]["fields"].get(fname)
                if f is None:
                    raise ImsError(f"field {fname} not in segment {seg} (status AK)")
                have = field(self.dbd, seg, node["data"], fname)
                if not _cmp(have, op, val.ljust(f["bytes"])[:f["bytes"]]):
                    return False
        return True

    def _ok(self, path, hold):
        self.status, self.segname = "  ", path[-1]["seg"]
        self.held = path if hold else None
        return path[-1]["data"]

    def _check_procopt(self, letter):
        if self.procopt != "A" and letter not in self.procopt:
            self.status = "AM"
            return False
        return True

    def call(self, func, *ssas, data=None):
        func = func.upper()
        parsed = [parse_ssa(s) for s in ssas]
        flat = self._flat()
        hold = func.startswith("GH")
        base = func.replace("GH", "G", 1) if hold else func
        if base in ("GU", "GN", "GNP"):
            if base == "GU":
                rng = range(0, len(flat))
            else:
                rng = range(self.pos + 1, len(flat))
            parent = flat[self.parent_pos] if (base == "GNP" and self.parent_pos is not None) else None
            for i in rng:
                path = flat[i]
                if parent is not None and (len(path) <= len(parent) or path[:len(parent)] != parent):
                    if i > self.parent_pos:
                        break
                    continue
                if self._matches(path, parsed):
                    self.pos = i
                    if base != "GNP":
                        self.parent_pos = i
                    return self._ok(path, hold)
            self.held = None
            self.status = "GE" if (parsed or base == "GNP") else "GB"
            return None
        if base == "ISRT":
            if not self._check_procopt("I"):
                return None
            seg = parsed[-1][0]
            sdef = self.dbd["segments"][seg]
            rec = (data or "").ljust(sdef["bytes"])[:sdef["bytes"]]
            if sdef["parent"] is None:
                siblings, parent_node = self.roots, None
            else:
                pp = [p for p in flat if self._matches(p, parsed[:-1]) and p[-1]["seg"] == sdef["parent"]]
                if not pp:
                    self.status = "GE"
                    return None
                parent_node = pp[0][-1]
                siblings = parent_node["children"]
            k = keyval(self.dbd, seg, rec)
            if any(c["seg"] == seg and keyval(self.dbd, seg, c["data"]) == k for c in siblings):
                self.status = "II"
                return None
            siblings.append({"seg": seg, "data": rec, "children": []})
            if parent_node is None:
                self.roots.sort(key=lambda r: keyval(self.dbd, r["seg"], r["data"]))
            else:
                _sort_children(self.dbd, parent_node)
            self.dirty = True
            self.status = "  "
            return rec
        if base in ("REPL", "DLET"):
            if not self._check_procopt("R" if base == "REPL" else "D"):
                return None
            if not self.held:
                self.status = "DJ"
                return None
            node = self.held[-1]
            if base == "REPL":
                seg = node["seg"]
                rec = (data or "").ljust(len(node["data"]))[:len(node["data"])]
                if keyval(self.dbd, seg, rec) != keyval(self.dbd, seg, node["data"]):
                    self.status = "DA"
                    return None
                node["data"] = rec
            else:
                parent = self.held[-2]["children"] if len(self.held) > 1 else self.roots
                parent.remove(node)
                self.pos = max(-1, self.pos - 1)
            self.held = None
            self.dirty = True
            self.status = "  "
            return node["data"]
        raise ImsError(f"unknown DL/I function {func} (status AD)")

    def commit(self):
        if self.dirty:
            save_db(self.dbd["name"], self.roots)
            _log("50", f"DB UPDATE {self.dbd['name']} PSB={self.psb}")
            self.dirty = False

    def rollback(self):
        self.roots = load_db(self.dbd["name"])
        self.dirty = False


# ------------------------------------------------------------------ IMS TM
SYS = "ims/system.json"


def _log(rectype, text):
    with open(state.sub("ims") / "imslog.txt", "a", encoding="utf-8") as fh:
        fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} X'{rectype}' {text}\n")


def sysstate():
    s = state.load(SYS, None)
    if s is None:
        raise ImsError("IMS is not installed yet: run 'python -m zlab init'")
    return s


def save_sys(s):
    state.save(SYS, s)


def install(seed=True):
    defn = json.loads((IMSDIR / "system.json").read_text(encoding="utf-8"))
    s = {"imsid": defn["imsid"], "status": "ACTIVE",
         "databases": {d: {"status": "STARTED"} for d in defn["databases"]},
         "transactions": {t: {**v, "status": "STARTED", "queue": [], "suspend": [], "processed": 0, "abends": 0,
                              "last_abend": ""} for t, v in defn["transactions"].items()},
         "regions": [{**r, "status": "ACTIVE", "current": None} for r in defn["regions"]]}
    save_sys(s)
    if seed:
        seed_db()
    state.syslog("DFS994I", f"{s['imsid']} COLD START COMPLETED", "SYSA")


def seed_db():
    dbd = load_dbd("CUSTDB")
    seg = cb.load(state.REPO / "cobol" / "copybooks" / "ACCTSEG.cpy")
    customers = [
        ("00000001", "AMARA OKAFOR", "TORONTO", [("1000000001", "SAV", 12500.50, "A"), ("1000000002", "CHQ", 2310.00, "A")]),
        ("00000002", "LIAM TREMBLAY", "MONTREAL", [("1000000003", "CHQ", 75.25, "A"), ("1000000004", "SAV", 40000.00, "F")]),
        ("00000003", "PRIYA NAIR", "BRAMPTON", [("1000000005", "SAV", 880.10, "A"), ("1000000006", "CHQ", 0.00, "C")]),
        ("00000004", "DEVON CAMPBELL", "NORTH YORK", [("1000000007", "SAV", 5150.00, "A")]),
    ]
    roots = []
    for cno, name, city, accts in customers:
        root = {"seg": "CUSTOMER", "data": f"{cno}{name:<30}{city:<20}".ljust(60), "children": []}
        for ano, typ, bal, st in accts:
            data = cb.to_record(seg, {"acctNo": ano, "acctType": typ, "acctBalance": bal, "acctStatus": st,
                                      "acctOpened": "2021-06-01"})
            root["children"].append({"seg": "ACCOUNT", "data": data, "children": []})
        roots.append(root)
    save_db("CUSTDB", roots)


def command(cmd):
    """IMS operator command, e.g. '/DIS TRAN ALL', '/STA TRAN ACCTINQ'."""
    s = sysstate()
    c = cmd.strip().upper()
    if not c.startswith("/"):
        raise ImsError("DFS157I IMS commands start with /")
    toks = c[1:].split()
    verb = toks[0][:3]
    out = []
    if s["status"] != "ACTIVE" and verb not in ("NRE", "ERE"):
        return f"DFS3649A IMS {s['imsid']} IS NOT ACTIVE - use /NRE (normal restart)"
    if verb == "DIS":
        what = toks[1][:2] if len(toks) > 1 else "A"
        if what == "TR":
            names = list(s["transactions"]) if len(toks) < 3 or toks[2] == "ALL" else [toks[2]]
            out.append(f"{'TRAN':<9}{'CLS':>4}{'ENQCT':>7}{'QCT':>5}{'SUSP':>5}  PSBNAME  STATUS")
            for n in names:
                t = s["transactions"].get(n)
                if not t:
                    out.append(f"{n:<9} IS INVALID")
                    continue
                st = t["status"] + (f" (ABEND {t['last_abend']})" if t["status"] != "STARTED" and t["last_abend"] else "")
                out.append(f"{n:<9}{t['class']:>4}{t['processed'] + len(t['queue']):>7}{len(t['queue']):>5}"
                           f"{len(t['suspend']):>5}  {t['psb']:<8} {st}")
        elif what == "DB":
            out.append("DATABASE  STATUS")
            for n, d in s["databases"].items():
                out.append(f"{n:<9} {d['status']}")
        elif what in ("A", "AC"):
            out.append(f"IMS {s['imsid']} {s['status']}")
            out.append("REGID TYPE  CLASSES  STATUS")
            for r in s["regions"]:
                out.append(f"{r['id']:>5} {r['type']:<5} {','.join(map(str, r['classes'])):<8} {r['status']}")
        elif what == "Q":
            out.append("TRAN      QUEUED  SUSPENDED")
            for n, t in s["transactions"].items():
                out.append(f"{n:<9} {len(t['queue']):>6} {len(t['suspend']):>10}")
        else:
            raise ImsError(f"DFS2201I /DIS {toks[1]} not supported in the lab")
    elif verb in ("STA", "STO", "PST"):
        kind = toks[1][:2]
        name = toks[2] if len(toks) > 2 else "ALL"
        if kind == "TR":
            names = list(s["transactions"]) if name == "ALL" else [name]
            for n in names:
                if n not in s["transactions"]:
                    raise ImsError(f"DFS058I {cmd} COMMAND COMPLETED EXCEPT TRAN {n}")
                t = s["transactions"][n]
                if verb == "STA":
                    t["status"] = "STARTED"
                    t["queue"] = t["suspend"] + t["queue"]
                    t["suspend"] = []
                else:
                    t["status"] = "STOPPED" if verb == "STO" else "PSTOPPED"
        elif kind == "DB":
            for n in (list(s["databases"]) if name == "ALL" else [name]):
                s["databases"][n]["status"] = "STARTED" if verb == "STA" else "STOPPED"
        elif kind == "RE":
            for r in s["regions"]:
                if name == "ALL" or str(r["id"]) == name:
                    r["status"] = "ACTIVE" if verb == "STA" else "STOPPED"
        else:
            raise ImsError(f"DFS2201I {cmd}: unsupported resource")
        out.append(f"DFS058I {c} COMMAND COMPLETED")
    elif verb == "DBR":
        s["databases"][toks[2]]["status"] = "STOPPED"
        out.append(f"DFS058I {c} COMMAND COMPLETED")
    elif verb == "DEQ":
        n = toks[2]
        t = s["transactions"][n]
        purged = (t["suspend"] or t["queue"])[:1]
        if t["suspend"]:
            t["suspend"].pop(0)
        elif t["queue"]:
            t["queue"].pop(0)
        out.append(f"DFS058I {c} COMMAND COMPLETED - {len(purged)} MESSAGE(S) DEQUEUED")
        _log("01", f"DEQUEUED {purged}")
    elif verb == "CHE":
        if "FREEZE" in toks or "DUMPQ" in toks:
            s["status"] = "DOWN"
            out.append(f"DFS994I *CHKPT {time.strftime('%y%j/%H%M%S')}**FREEZE** - IMS SHUTDOWN")
        else:
            out.append(f"DFS994I *CHKPT {time.strftime('%y%j/%H%M%S')}**SIMPLE**")
        _log("41", "CHECKPOINT")
    elif verb in ("NRE", "ERE"):
        s["status"] = "ACTIVE"
        out.append(f"DFS994I {s['imsid']} {'NORMAL' if verb == 'NRE' else 'EMERGENCY'} RESTART COMPLETED")
    else:
        raise ImsError(f"DFS157I {verb} not supported in the lab")
    save_sys(s)
    state.syslog("DFS058I", f"{s['imsid']} {c}")
    _drain()
    return "\n".join(out)


def _eligible_region(s, cls):
    return next((r for r in s["regions"] if r["status"] == "ACTIVE" and cls in r["classes"]), None)


def submit(tran, message, wait=True):
    """Queue an input message for a transaction and, if it can be scheduled, run it.
    Returns (status, output_record_or_text)."""
    s = sysstate()
    if s["status"] != "ACTIVE":
        return "DOWN", f"DFS3649A IMS {s['imsid']} NOT ACTIVE"
    t = s["transactions"].get(tran)
    if not t:
        return "INVALID", f"DFS064I DESTINATION CAN NOT BE FOUND OR CREATED - {tran}"
    msg = {"id": f"{time.time():.6f}", "data": message}
    t["queue"].append(msg)
    save_sys(s)
    _log("01", f"INPUT {tran} {message[:40]!r}")
    results = _drain(want=msg["id"])
    if msg["id"] in results:
        return results[msg["id"]]
    s = sysstate()
    t = s["transactions"][tran]
    why = t["status"] if t["status"] != "STARTED" else "NO REGION AVAILABLE FOR CLASS"
    return "QUEUED", f"MESSAGE QUEUED, TRAN {tran} {why}"


def _drain(want=None):
    """Schedule queued messages into active regions."""
    results = {}
    s = sysstate()
    for name, t in s["transactions"].items():
        while t["queue"] and t["status"] == "STARTED" and _eligible_region(s, t["class"]):
            db = s["databases"]
            if any(d["status"] != "STARTED" for d in db.values()):
                break
            msg = t["queue"].pop(0)
            save_sys(s)
            try:
                out = run_mpp(name, t, msg["data"])
                t["processed"] += 1
                results[msg["id"]] = ("OK", out)
                _log("03", f"OUTPUT {name} {out[:40]!r}")
            except ImsAbend as a:
                t["abends"] += 1
                t["last_abend"] = a.code
                t["status"] = "STOPPED"
                t["suspend"].append(msg)
                state.syslog("DFS554A", f"{s['imsid']} {t['program']}.{t['psb']} TRAN {name} ABEND {a.code} - "
                                        f"TRANSACTION STOPPED, MESSAGE MOVED TO SUSPEND QUEUE")
                results[msg["id"]] = ("ABEND", f"DFS555I TRAN {name} ABEND {a.code}; {a}")
            s = _merge(s, name, t)
            save_sys(s)
    return results


def _merge(s, name, t):
    fresh = sysstate()
    fresh["transactions"][name] = t
    return fresh


def run_mpp(tran, t, message):
    pgm = t["program"]
    if t.get("language") == "PYTHON":
        return PY_PROGRAMS[pgm](message, PCB(t["psb"]))
    if not programs.is_linked(pgm):
        raise ImsAbend("S806", f"program {pgm} not in IMS program library (run the COBCOMP job)")
    pcb = PCB(t["psb"])
    req = cb.from_record(cb.load(state.REPO / "cobol/copybooks/INQREQ.cpy"), message, strict=False)
    data = pcb.call("GU", f"CUSTOMER(CUSTNO={req['inqCustNo']})", f"ACCOUNT(ACCTNO={req['inqAcctNo']})")
    out = programs.call(pgm, [pcb.status, message, data or ""])
    if out and out[0].startswith("ABEND="):
        raise ImsAbend(out[0].split("=", 1)[1], " ".join(out[1:]))
    return out[0] if out else ""


def py_custlst(message, pcb):
    """CUSTLST: list a customer's accounts. Written in Python to show the classic GU + GNP loop."""
    custno = message[8:16]
    cust = pcb.call("GU", f"CUSTOMER(CUSTNO={custno})")
    if pcb.status != "  ":
        return json.dumps({"returnCode": 4, "message": "CUSTOMER NOT FOUND", "accounts": []})
    seg = cb.load(state.REPO / "cobol/copybooks/ACCTSEG.cpy")
    accts = []
    while True:
        a = pcb.call("GNP", "ACCOUNT")
        if pcb.status != "  ":
            break
        accts.append(cb.from_record(seg, a, strict=False))
    return json.dumps({"returnCode": 0, "message": "OK", "customerName": cust[8:38].strip(),
                       "city": cust[38:58].strip(), "accounts": accts})


PY_PROGRAMS = {"CUSTLST": py_custlst}


# ------------------------------------------------------------------ batch (BMP)
def run_bmp_step(ctx):
    """EXEC PGM=DFSRRC00,PARM='BMP,program,psb' - lab BMP programs ACCTXTR / ACCTAPL."""
    parts = [p.strip() for p in ctx.parm.split(",")]
    if len(parts) < 3 or parts[0] != "BMP":
        ctx.sysout.setdefault("SYSPRINT", []).append("DFS0929I PARM must be 'BMP,program,psb'")
        return 12
    _, pgm, psb = parts[:3]
    s = sysstate()
    out = ctx.sysout.setdefault("SYSPRINT", [])
    if s["status"] != "ACTIVE":
        from .jcl import StepAbend
        raise StepAbend("U0456", "IMS control region not active (DFS0456I)")
    if any(d["status"] != "STARTED" for d in s["databases"].values()):
        from .jcl import StepAbend
        raise StepAbend("U3303", "database CUSTDB is stopped (/STA DB CUSTDB)")
    pcb = PCB(psb)
    out.append(f"DFS0800I BMP {pgm} SCHEDULED, PSB {psb}, IMS {s['imsid']}")
    if pgm == "ACCTXTR":
        recs = []
        data = pcb.call("GN", "ACCOUNT")
        while pcb.status == "  ":
            recs.append(data)
            data = pcb.call("GN", "ACCOUNT")
        ctx.write("ACCTOUT", recs)
        out.append(f"ACCTXTR {len(recs)} ACCOUNT SEGMENTS UNLOADED (LAST STATUS '{pcb.status}')")
        return 0
    if pgm == "ACCTAPL":
        root = cb.load(state.REPO / "cobol/copybooks/INTOUT.cpy")
        seg = cb.load(state.REPO / "cobol/copybooks/ACCTSEG.cpy")
        n = 0
        for i, line in enumerate(ctx.read("ACCTIN"), 1):
            r = cb.from_record(root, line)
            data = pcb.call("GHU", f"ACCOUNT(ACCTNO={r['intAcctNo']})")
            if pcb.status != "  ":
                out.append(f"ACCTAPL ACCOUNT {r['intAcctNo']} STATUS '{pcb.status}' - SKIPPED")
                continue
            a = cb.from_record(seg, data)
            a["acctBalance"] = r["intNewBal"]
            pcb.call("REPL", data=cb.to_record(seg, a))
            if pcb.status != "  ":
                pcb.rollback()
                out.append(f"ACCTAPL REPL STATUS '{pcb.status}' - BACKED OUT")
                return 8
            add_txn(pcb, r["intAcctNo"], r["intInterest"], "MONTHLY INTEREST")
            n += 1
            if n % 2 == 0:
                pcb.commit()
                out.append(f"DFS0540I CHKP ID=ACCT{n:04d} (commit point)")
        pcb.commit()
        out.append(f"ACCTAPL {n} ACCOUNTS UPDATED")
        return 0
    out.append(f"DFS0929I BMP program {pgm} not known to the lab")
    return 12


def add_txn(pcb, acctno, amount, desc):
    """Insert a TXN segment under an account (needs PROCOPT I or A)."""
    seq = 1
    pcb.call("GU", f"ACCOUNT(ACCTNO={acctno})")
    while True:
        t = pcb.call("GNP", "TXN")
        if pcb.status != "  ":
            break
        seq = int(t[:6]) + 1
    sign = "-" if amount < 0 else "+"
    amt = f"{sign}{int(round(abs(amount) * 100)):011d}"
    rec = f"{seq:06d}{time.strftime('%Y-%m-%d')}{amt}{desc[:22]:<22}"
    pcb.call("ISRT", f"CUSTOMER", f"ACCOUNT(ACCTNO={acctno})", "TXN", data=rec)
    return pcb.status


# ------------------------------------------------------------------ operator utilities
def suspended(tran):
    """Show messages on a transaction's suspend queue (what was being processed when it abended)."""
    t = sysstate()["transactions"].get(tran.upper())
    if not t:
        return f"DFS064I {tran} NOT DEFINED"
    if not t["suspend"]:
        return f"NO SUSPENDED MESSAGES FOR {tran.upper()} (status {t['status']})"
    lines = [f"SUSPEND QUEUE {tran.upper()} - {len(t['suspend'])} MESSAGE(S), LAST ABEND {t['last_abend']}"]
    for m in t["suspend"]:
        lines.append(f"  {m['id']}  '{m['data']}'")
    return "\n".join(lines)


def fix_balance(acctno, amount):
    """Repair one ACCOUNT segment's balance: GHU + REPL through ACCTPSB.
    The lab stand-in for running a DL/I test program (DFSDDLT0) or a repair BMP under a change record."""
    pcb = PCB("ACCTPSB")
    data = pcb.call("GHU", f"ACCOUNT(ACCTNO={acctno})")
    if pcb.status != "  ":
        return f"GHU ACCOUNT({acctno}) STATUS '{pcb.status}' - NOTHING CHANGED"
    seg = cb.load(state.REPO / "cobol/copybooks/ACCTSEG.cpy")
    old = data[13:25]
    rec = cb.from_record(seg, data, strict=False)
    rec["acctBalance"] = float(amount)
    pcb.call("REPL", data=cb.to_record(seg, rec))
    if pcb.status != "  ":
        return f"REPL STATUS '{pcb.status}' - BACKED OUT"
    pcb.commit()
    state.syslog("DFS2500I", f"ACCOUNT {acctno} BALANCE REPAIRED '{old}' -> {amount}")
    return f"ACCOUNT {acctno}: BALANCE '{old}' REPLACED WITH {float(amount):.2f} (STATUS '  ', COMMITTED)"
