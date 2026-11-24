"""Day 4: SMP/E, how IBM software is installed and patched on z/OS.

Everything IBM ships is a SYSMOD (system modification):
  FUNCTION  the base product, identified by its FMID (here HZCL300 = lab z/OS Connect 3.0)
  PTF       an IBM fix (UInnnnn) that resolves one or more APARs (problem reports, PHnnnnn)
  APAR      a temporary fix;   USERMOD  your own change
Each SYSMOD carries MCS statements: ++VER(Z038) FMID(..) PRE(..) REQ(..) SUP(..), plus
elements (++MOD, ++JAR, ...) that replace parts of the product.

SMP/E keeps three zones in the CSI (consolidated software inventory):
  GLOBAL  what you have RECEIVEd (the PTF "inbox") + HOLDDATA
  TARGET  what is APPLYed to the running libraries (here: .zos/smpe/SBAQLIB, read by z/OS Connect)
  DLIB    what is ACCEPTed into the distribution libraries (the permanent "known good" copy)

The life of a fix:  RECEIVE -> APPLY CHECK -> APPLY -> test -> ACCEPT
If it breaks things before ACCEPT:  RESTORE (puts the DLIB copy back)
++HOLD stops you from applying blindly:
  SYSTEM hold = an action is needed (restart, config change): BYPASS(HOLDSYSTEM) once done
  ERROR hold  = IBM found the PTF is in error (PE); REPORT ERRSYSMODS finds ones you already have
"""
import json
import re
import shutil
import time

from . import state

MCSDIR = state.REPO / "smpe" / "mcs"
HOLDDIR = state.REPO / "smpe" / "holddata"
CSI = "smpe/csi.json"
ZONES = {"GLOBAL": "global", "ZLABT": "target", "ZLABD": "dlib"}


class SmpeError(Exception):
    pass


def csi():
    return state.load(CSI, {"global": {"sysmods": {}, "holds": []},
                            "target": {"sysmods": {}, "elements": {}},
                            "dlib": {"sysmods": {}, "elements": {}}})


def save(c):
    state.save(CSI, c)


def target_lib():
    return state.sub("smpe", "SBAQLIB")


def read_element(name, default=None):
    p = target_lib() / name
    if not p.exists():
        return default
    return p.read_text(encoding="utf-8")


def product_config():
    """What the installed product level says about behaviour (read by z/OS Connect at startup)."""
    try:
        return json.loads(read_element("BAQCONF", "{}"))
    except json.JSONDecodeError:
        return {}


def product_version():
    try:
        return json.loads(read_element("BAQVERS", "{}"))
    except json.JSONDecodeError:
        return {}


# ------------------------------------------------------------------ MCS parsing
def parse_mcs(text):
    """Return a list of SYSMOD dicts and HOLD dicts found in MCS text."""
    sysmods, holds = [], []
    cur, elem = None, None
    stmt = ""
    lines = text.splitlines()

    def finish_stmt(s):
        nonlocal cur, elem
        s = s.strip().rstrip(".")
        m = re.match(r"^\+\+(\w+)\(([^)]*)\)\s*(.*)$", s, re.S)
        if not m:
            raise SmpeError(f"GIM40001E bad MCS statement: {s[:60]}")
        verb, name, rest = m.group(1).upper(), m.group(2).upper(), " ".join(m.group(3).split())
        kw = {k.upper(): v for k, v in re.findall(r"(\w+)\(([^)]*)\)", rest)}
        if verb in ("FUNCTION", "PTF", "APAR", "USERMOD"):
            cur = {"id": name, "type": verb, "fmid": name if verb == "FUNCTION" else None, "pre": [], "req": [],
                   "sup": [], "elements": {}, "rework": time.strftime("%Y%j")}
            sysmods.append(cur)
            elem = None
        elif verb == "VER":
            cur["srel"] = name
            cur["fmid"] = kw.get("FMID", cur["fmid"])
            for k in ("PRE", "REQ", "SUP"):
                cur[k.lower()] = kw.get(k, "").upper().split()
        elif verb == "HOLD":
            flags = rest.upper().split()
            htype = next((t for t in ("SYSTEM", "ERROR", "USER", "FIXCAT") if t in flags), "SYSTEM")
            holds.append({"sysmod": name, "type": htype, "reason": kw.get("REASON", "").upper(),
                          "fmid": kw.get("FMID", "").upper(), "comment": kw.get("COMMENT", "")})
        elif verb in ("MOD", "JAR", "MAC", "SRC", "DATA", "HFS"):
            elem = name
            cur["elements"][name] = []
        else:
            raise SmpeError(f"GIM40002E MCS {verb} not supported in the lab")

    for line in lines:
        if line.startswith("++"):
            if stmt:
                finish_stmt(stmt)
            stmt = line
            elem = None
            if stmt.rstrip().endswith("."):
                finish_stmt(stmt)
                stmt = ""
            continue
        if stmt:                               # continuation of a multi-line MCS statement
            stmt += " " + line.strip()
            if stmt.rstrip().endswith("."):
                finish_stmt(stmt)
                stmt = ""
            continue
        if elem is not None and cur is not None:
            cur["elements"][elem].append(line)  # inline element data
    if stmt:
        finish_stmt(stmt)
    for s in sysmods:
        s["elements"] = {k: "\n".join(v).strip("\n") + "\n" for k, v in s["elements"].items()}
    return sysmods, holds


# ------------------------------------------------------------------ commands
def run_commands(text):
    """Run SMPCNTL text. Returns (highest return code, output lines)."""
    c = csi()
    out = [f"GIM58900I SMP/E (LAB) - {time.strftime('%Y-%m-%d %H:%M:%S')}"]
    zone = "GLOBAL"
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    stmts = [s.strip() for s in re.split(r"\.(?=\s|$)", text) if s.strip()]
    maxrc = 0
    for st in stmts:
        st1 = " ".join(st.split()).upper()
        out.append(f"   {st1}.")
        verb = st1.split()[0].split("(")[0]
        try:
            if verb == "SET":
                m = re.search(r"(?:BOUNDARY|BDY)\((\w+)\)", st1)
                zone = m.group(1)
                if zone not in ZONES:
                    raise SmpeError(f"GIM20601E ZONE {zone} IS NOT DEFINED (use GLOBAL, ZLABT, ZLABD)")
                out.append(f"GIM20702I SET BOUNDARY({zone}) PROCESSING COMPLETE")
                rc = 0
            elif verb == "RECEIVE":
                rc = _receive(c, st1, out)
            elif verb == "APPLY":
                _need(zone, "ZLABT", verb)
                rc = _apply(c, st1, out)
            elif verb == "ACCEPT":
                _need(zone, "ZLABD", verb)
                rc = _accept(c, st1, out)
            elif verb == "RESTORE":
                _need(zone, "ZLABT", verb)
                rc = _restore(c, st1, out)
            elif verb == "REJECT":
                _need(zone, "GLOBAL", verb)
                rc = _reject(c, st1, out)
            elif verb == "LIST":
                rc = _list(c, zone, st1, out)
            elif verb == "REPORT":
                rc = _report(c, st1, out)
            else:
                raise SmpeError(f"GIM20202S {verb} IS NOT A VALID SMP/E COMMAND")
        except SmpeError as e:
            out.append(str(e))
            rc = 12
        maxrc = max(maxrc, rc)
        out.append(f"GIM20200I {verb} PROCESSING COMPLETE. THE HIGHEST RETURN CODE WAS {rc:02d}.")
    save(c)
    state.syslog("GIM20200I", f"SMP/E RUN ENDED RC={maxrc:02d}")
    return maxrc, out


def _need(zone, want, verb):
    if zone != want:
        raise SmpeError(f"GIM20603E {verb} REQUIRES SET BOUNDARY({want}); CURRENT ZONE IS {zone}")


def _select(st1):
    m = re.search(r"SELECT\(([^)]*)\)", st1)
    return m.group(1).split() if m else None


def _bypass(st1):
    m = re.search(r"BYPASS\(([^)]*)\)", st1)
    return m.group(1).split() if m else []


def _all_mcs():
    out = {}
    for f in sorted(MCSDIR.glob("*.mcs")):
        sysmods, holds = parse_mcs(f.read_text(encoding="utf-8"))
        for s in sysmods:
            out[s["id"]] = (s, [h for h in holds if h["sysmod"] == s["id"]])
    return out


def _holddata_files():
    files = list(HOLDDIR.glob("*.txt")) if HOLDDIR.exists() else []
    files += list(state.sub("smpe", "holdin").glob("*.txt"))
    return files


def _receive(c, st1, out):
    g = c["global"]
    rc = 0
    if "HOLDDATA" in st1 or "SYSMODS" not in st1 and not _select(st1):
        for f in _holddata_files():
            _, holds = parse_mcs(f.read_text(encoding="utf-8"))
            for h in holds:
                if h not in g["holds"]:
                    g["holds"].append(h)
                    out.append(f"GIM20502I HOLDDATA RECEIVED: {h['type']} HOLD ON {h['sysmod']} REASON({h['reason']})")
        if "HOLDDATA" in st1 and "SYSMODS" not in st1 and not _select(st1):
            return 0
    sel = _select(st1)
    avail = _all_mcs()
    for sid, (s, holds) in avail.items():
        if sel and sid not in sel:
            continue
        if sid in g["sysmods"]:
            if sel:
                out.append(f"GIM40401W {sid} WAS NOT RECEIVED BECAUSE IT IS ALREADY IN THE GLOBAL ZONE")
                rc = max(rc, 4)
            continue
        g["sysmods"][sid] = s
        for h in holds:
            if h not in g["holds"]:
                g["holds"].append(h)
        out.append(f"GIM20501I {s['type']} {sid} RECEIVED (FMID {s['fmid']}, PRE {' '.join(s['pre']) or '-'})")
    if sel:
        for sid in sel:
            if sid not in avail:
                out.append(f"GIM40302E {sid} NOT FOUND IN SMPPTFIN")
                rc = max(rc, 8)
    return rc


def _closure(g, ids, groupextend):
    """Add PRE/REQ sysmods needed by ids (GROUPEXTEND) from the global zone."""
    want, stack = [], list(ids)
    while stack:
        sid = stack.pop(0)
        if sid in want:
            continue
        want.append(sid)
        if groupextend and sid in g["sysmods"]:
            stack += g["sysmods"][sid]["pre"] + g["sysmods"][sid]["req"]
    return want


def _order(g, ids):
    """Function first, then PTFs so every PRE comes before the SYSMOD that needs it."""
    done, out = set(), []

    def visit(s):
        if s in done or s not in ids:
            return
        done.add(s)
        for p in g["sysmods"][s]["pre"] + g["sysmods"][s]["req"]:
            visit(p)
        out.append(s)
    for s in sorted(ids, key=lambda x: (g["sysmods"][x]["type"] != "FUNCTION", x)):
        visit(s)
    return out


def _superseded(c, apar_or_ptf, zone="target"):
    """True if an applied SYSMOD supersedes this id."""
    applied = c[zone]["sysmods"]
    return any(apar_or_ptf in c["global"]["sysmods"].get(s, {}).get("sup", []) for s in applied)


def _holds_for(c, sid):
    hs = []
    for h in c["global"]["holds"]:
        if h["sysmod"] != sid:
            continue
        if h["type"] == "ERROR" and _resolved(c, h["reason"]):
            continue
        hs.append(h)
    return hs


def _resolved(c, apar):
    """An ERROR hold's APAR is resolved if a received SYSMOD SUPs it (the fixing PTF)."""
    return any(apar in s["sup"] for s in c["global"]["sysmods"].values())


def _apply(c, st1, out):
    g, t = c["global"], c["target"]
    check = "CHECK" in st1
    sel = _select(st1)
    if sel is None:
        if "PTFS" in st1 or "FUNCTIONS" in st1 or not sel:
            sel = [s for s, v in g["sysmods"].items() if s not in t["sysmods"]
                   and (("PTFS" in st1 and v["type"] == "PTF") or ("FUNCTIONS" in st1 and v["type"] == "FUNCTION")
                        or ("PTFS" not in st1 and "FUNCTIONS" not in st1))]
    want = _closure(g, sel, "GROUPEXTEND" in st1)
    bypass = _bypass(st1)
    rc = 0
    good = []
    for sid in want:
        if sid not in g["sysmods"]:
            out.append(f"GIM30102E {sid} IS NOT IN THE GLOBAL ZONE (RECEIVE IT FIRST)")
            rc = max(rc, 8)
            continue
        if sid in t["sysmods"]:
            out.append(f"GIM31001W {sid} WAS ALREADY APPLIED")
            rc = max(rc, 4)
            continue
        good.append(sid)
    applied_now = set()
    for sid in _order(g, good):
        s = g["sysmods"][sid]
        if s["type"] != "FUNCTION" and s["fmid"] not in t["sysmods"] and s["fmid"] not in good:
            out.append(f"GIM24201E {sid} NOT APPLIED: FMID {s['fmid']} IS NOT INSTALLED")
            rc = max(rc, 8)
            continue
        missing = [p for p in s["pre"] + s["req"] if p not in t["sysmods"] and p not in applied_now
                   and not _superseded(c, p)]
        if missing:
            out.append(f"GIM30202E {sid} NOT APPLIED: REQUISITE(S) {' '.join(missing)} NOT APPLIED "
                       f"(add GROUPEXTEND or select them)")
            rc = max(rc, 8)
            continue
        blocked = []
        for h in _holds_for(c, sid):
            key = "HOLD" + h["type"]
            if key in bypass:
                out.append(f"GIM42001W {h['type']} HOLD {h['reason']} ON {sid} BYPASSED: {h['comment']}")
                rc = max(rc, 4)
            else:
                blocked.append(h)
        if blocked:
            for h in blocked:
                out.append(f"GIM30206E {sid} NOT APPLIED: {h['type']} HOLD REASON({h['reason']}) - {h['comment']}")
            rc = max(rc, 8)
            continue
        if check:
            out.append(f"GIM20502I APPLY CHECK: {sid} WOULD BE APPLIED, ELEMENTS {' '.join(s['elements']) or '-'}")
        else:
            for ename, content in s["elements"].items():
                e = t["elements"].setdefault(ename, {"rmid": None, "content": None, "history": []})
                e["history"].append([e["rmid"], e["content"]])
                e["rmid"], e["content"] = sid, content
                (target_lib() / ename).write_text(content, encoding="utf-8")
            t["sysmods"][sid] = {"applied": time.strftime("%Y-%m-%d %H:%M:%S")}
            out.append(f"GIM20502I {sid} APPLIED. ELEMENTS {' '.join(s['elements']) or '-'} REPLACED IN SBAQLIB")
        applied_now.add(sid)
    if check:
        out.append("GIM20502I APPLY CHECK MADE NO CHANGES")
    return rc


def _accept(c, st1, out):
    g, t, d = c["global"], c["target"], c["dlib"]
    sel = _select(st1) or [s for s in t["sysmods"] if s not in d["sysmods"]]
    rc = 0
    for sid in _order(g, [s for s in sel if s in g["sysmods"]]):
        if sid not in t["sysmods"]:
            out.append(f"GIM35901W {sid} NOT ACCEPTED: IT IS NOT APPLIED (APPLY and test first)")
            rc = max(rc, 4)
            continue
        if sid in d["sysmods"]:
            continue
        if "CHECK" in st1:
            out.append(f"GIM20502I ACCEPT CHECK: {sid} WOULD BE ACCEPTED")
            continue
        for ename, content in g["sysmods"][sid]["elements"].items():
            d["elements"][ename] = {"rmid": sid, "content": content}
        d["sysmods"][sid] = {"accepted": time.strftime("%Y-%m-%d %H:%M:%S")}
        out.append(f"GIM20502I {sid} ACCEPTED INTO THE DISTRIBUTION LIBRARIES")
    return rc


def _restore(c, st1, out):
    g, t, d = c["global"], c["target"], c["dlib"]
    sel = _select(st1) or []
    rc = 0
    for sid in sel:
        if sid not in t["sysmods"]:
            out.append(f"GIM38201E {sid} CANNOT BE RESTORED: NOT APPLIED")
            rc = max(rc, 8)
            continue
        if sid in d["sysmods"]:
            out.append(f"GIM38202E {sid} CANNOT BE RESTORED: ALREADY ACCEPTED (only APPLY a fixing PTF now)")
            rc = max(rc, 8)
            continue
        dependants = [s for s in t["sysmods"] if s not in sel and sid in g["sysmods"][s]["pre"] + g["sysmods"][s]["req"]]
        if dependants:
            out.append(f"GIM38203E {sid} CANNOT BE RESTORED: APPLIED SYSMOD(S) {' '.join(dependants)} REQUIRE IT "
                       f"(add them to SELECT)")
            rc = max(rc, 8)
            continue
        if "CHECK" in st1:
            out.append(f"GIM20502I RESTORE CHECK: {sid} WOULD BE RESTORED")
            continue
        for ename in g["sysmods"][sid]["elements"]:
            e = t["elements"][ename]
            back = d["elements"].get(ename)
            # go back to the newest earlier level still applied, else the DLIB copy
            prev = None
            for rmid, content in reversed(e["history"]):
                if rmid and rmid in t["sysmods"] and rmid != sid and rmid not in sel:
                    prev = (rmid, content)
                    break
            if prev is None and back:
                prev = (back["rmid"], back["content"])
            if prev:
                e["rmid"], e["content"] = prev
                (target_lib() / ename).write_text(prev[1], encoding="utf-8")
        t["sysmods"].pop(sid)
        out.append(f"GIM20502I {sid} RESTORED. TARGET LIBRARIES NOW MATCH THE DLIB / PREVIOUS LEVEL")
    return rc


def _reject(c, st1, out):
    g, t = c["global"], c["target"]
    rc = 0
    for sid in _select(st1) or []:
        if sid in t["sysmods"]:
            out.append(f"GIM38301E {sid} NOT REJECTED: IT IS APPLIED")
            rc = max(rc, 8)
            continue
        g["sysmods"].pop(sid, None)
        out.append(f"GIM20502I {sid} REJECTED FROM THE GLOBAL ZONE")
    return rc


def _list(c, zone, st1, out):
    z = ZONES[zone]
    if "HOLDDATA" in st1:
        for h in c["global"]["holds"]:
            out.append(f"  HOLD {h['type']:<7} {h['sysmod']:<8} REASON({h['reason']}) {h['comment']}")
        return 0
    rows = c[z]["sysmods"]
    out.append(f"  {zone} ZONE SYSMOD ENTRIES")
    for sid in sorted(rows):
        s = c["global"]["sysmods"].get(sid, {})
        status = []
        if sid in c["target"]["sysmods"]:
            status.append("APPLIED")
        if sid in c["dlib"]["sysmods"]:
            status.append("ACCEPTED")
        if not status:
            status.append("RECEIVED")
        out.append(f"  {sid:<8} {s.get('type', '?'):<8} FMID({s.get('fmid')}) {'/'.join(status)}")
    return 0


def _report(c, st1, out):
    if "ERRSYSMODS" not in st1:
        raise SmpeError("GIM20202S only REPORT ERRSYSMODS is supported in the lab")
    found = 0
    for h in c["global"]["holds"]:
        if h["type"] == "ERROR" and h["sysmod"] in c["target"]["sysmods"] and not _resolved(c, h["reason"]):
            found += 1
            fixes = [s for s, v in c["global"]["sysmods"].items() if h["reason"] in v["sup"]]
            out.append(f"  *** {h['sysmod']} IS APPLIED AND IN ERROR: APAR {h['reason']} - {h['comment']}")
            out.append(f"      RESOLVING SYSMOD: {' '.join(fixes) if fixes else 'NONE RECEIVED YET (RESTORE, or wait for the fixing PTF)'}")
    if not found:
        out.append("  NO APPLIED SYSMODS ARE IN ERROR")
    return 4 if found else 0


def reset():
    shutil.rmtree(state.home() / "smpe", ignore_errors=True)
