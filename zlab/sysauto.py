"""Day 5 (System Automation): keep every subsystem in its desired state.

IBM System Automation for z/OS (SA) is policy driven: for each resource you
say what it depends on, how to start and stop it, and whether it should be
AVAILABLE or UNAVAILABLE (the *goal*). SA then:
  * starts resources in dependency order (TCP/IP before DB2 before IMS before
    CICS before z/OS Connect) and stops them in reverse;
  * notices when a resource dies and restarts it, up to a restart limit;
  * gives up after too many failures in a short time (status BROKEN) and
    alerts a human, because restarting a crash loop just hides the real problem.
Policy: sa/policy.json.  Commands (python -m zlab sa ...):
  status | start <res|ALL> | stop <res|ALL> | recover | reset <res>
"""
import json
import time

from . import cics, ims, mq, state, zosconnect

POLICY = state.REPO / "sa" / "policy.json"
F = "sa/state.json"


def policy():
    return json.loads(POLICY.read_text(encoding="utf-8"))


def _st():
    return state.load(F, {"resources": {}})


def _save(s):
    state.save(F, s)


# --- how each resource is observed / started / stopped in the lab
def observe(name):
    try:
        if name == "TCPIP":
            return "UP"
        if name == "DB2":
            return state.load("db2/status.json", {"status": "UP"})["status"]
        if name == "IMS":
            return "UP" if ims.sysstate()["status"] == "ACTIVE" else "DOWN"
        if name == "CICS":
            return "UP" if cics.region()["status"] == "ACTIVE" else "DOWN"
        if name == "MQ":
            return "UP" if mq._qm()["status"] == "RUNNING" else "DOWN"
        if name == "ZCEE":
            return "UP" if zosconnect.is_running() else "DOWN"
    except Exception:
        return "DOWN"
    return "UNKNOWN"


def _do(name, action):
    if name == "TCPIP":
        return True, "TCP/IP is always up in the lab"
    if name == "DB2":
        state.save("db2/status.json", {"status": "UP" if action == "start" else "DOWN"})
        return True, f"DSN9022I DSNA {'START' if action == 'start' else 'STOP'} DB2 NORMAL COMPLETION"
    if name == "IMS":
        s = ims.sysstate()
        s["status"] = "ACTIVE" if action == "start" else "DOWN"
        ims.save_sys(s)
        return True, "DFS994I IMSA NORMAL RESTART COMPLETED" if action == "start" else "DFS994I *CHKPT**FREEZE**"
    if name == "CICS":
        r = cics.region()
        r["status"] = "ACTIVE" if action == "start" else "DOWN"
        cics.save(r)
        return True, "DFHSI1517 CICSA CONTROL IS BEING GIVEN TO CICS" if action == "start" else "DFHKE1799 CICSA TERMINATION"
    if name == "MQ":
        return True, mq.mqsc("START QMGR" if action == "start" else "STOP QMGR")
    if name == "ZCEE":
        if action == "start":
            return zosconnect.start()
        return True, zosconnect.stop()
    return False, f"no start/stop method for {name}"


def _order(pol, names):
    res = pol["resources"]
    out, seen = [], set()

    def visit(n):
        if n in seen:
            return
        seen.add(n)
        for d in res[n].get("depends_on", []):
            visit(d)
        out.append(n)
    for n in names:
        visit(n)
    return out


def status():
    pol, s = policy(), _st()
    rows = [f"{'RESOURCE':<8} {'OBSERVED':<9} {'DESIRED':<12} {'AUTOSTAT':<9} RESTARTS  DEPENDS ON"]
    for n, r in pol["resources"].items():
        rs = s["resources"].get(n, {})
        rows.append(f"{n:<8} {observe(n):<9} {rs.get('goal', r['goal']):<12} {rs.get('autostat', 'IDLE'):<9} "
                    f"{len(rs.get('restarts', [])):>8}  {','.join(r.get('depends_on', [])) or '-'}")
    return "\n".join(rows)


def start(target="ALL"):
    pol, s = policy(), _st()
    names = list(pol["resources"]) if target.upper() == "ALL" else [target.upper()]
    out = []
    for n in _order(pol, names):
        rs = s["resources"].setdefault(n, {"restarts": []})
        rs["goal"] = "AVAILABLE"
        if observe(n) == "UP":
            out.append(f"AOF570I {n} ALREADY AVAILABLE")
            continue
        missing = [d for d in pol["resources"][n].get("depends_on", []) if observe(d) != "UP"]
        if missing:
            out.append(f"AOF571I {n} NOT STARTED: WAITING FOR {','.join(missing)}")
            continue
        ok, msg = _do(n, "start")
        rs["autostat"] = "IDLE" if ok else "PROBLEM"
        out.append(f"AOF572I {'STARTED' if ok else 'START FAILED'} {n}: {msg}")
    _save(s)
    state.syslog("AOF572I", f"SA START {target}")
    return "\n".join(out)


def stop(target="ALL"):
    pol, s = policy(), _st()
    names = list(pol["resources"]) if target.upper() == "ALL" else [target.upper()]
    # stop dependants first
    order = list(reversed(_order(pol, list(pol["resources"]))))
    want = set(names)
    for n in order:
        if any(d in want for d in pol["resources"][n].get("depends_on", [])):
            want.add(n)
    out = []
    for n in order:
        if n not in want or n == "TCPIP":
            continue
        rs = s["resources"].setdefault(n, {"restarts": []})
        rs["goal"] = "UNAVAILABLE"
        ok, msg = _do(n, "stop")
        out.append(f"AOF573I STOPPED {n}: {msg}")
    _save(s)
    state.syslog("AOF573I", f"SA STOP {target}")
    return "\n".join(out)


def recover():
    """One automation cycle: restart anything that should be up but is not."""
    pol, s = policy(), _st()
    out = []
    now = time.time()
    for n in _order(pol, list(pol["resources"])):
        r = pol["resources"][n]
        rs = s["resources"].setdefault(n, {"restarts": [], "goal": r["goal"]})
        if rs.get("goal", r["goal"]) != "AVAILABLE" or observe(n) == "UP":
            continue
        if rs.get("autostat") == "BROKEN":
            out.append(f"AOF580E {n} IS BROKEN - NOT RESTARTED. FIX THE CAUSE, THEN 'sa reset {n}'")
            continue
        window = r.get("restart_window_s", 600)
        rs["restarts"] = [t for t in rs["restarts"] if now - t < window]
        if len(rs["restarts"]) >= r.get("restart_limit", 3):
            rs["autostat"] = "BROKEN"
            out.append(f"AOF580E {n} EXCEEDED {r.get('restart_limit', 3)} RESTARTS IN {window}S - STATUS BROKEN, OPERATOR ACTION")
            state.syslog("AOF580E", f"{n} BROKEN AFTER REPEATED FAILURES - PAGE ON-CALL")
            continue
        missing = [d for d in r.get("depends_on", []) if observe(d) != "UP"]
        if missing:
            out.append(f"AOF571I {n} DOWN, WAITING FOR {','.join(missing)}")
            continue
        rs["restarts"].append(now)
        ok, msg = _do(n, "start")
        out.append(f"AOF574I {n} WAS DOWN - RESTART {len(rs['restarts'])}/{r.get('restart_limit', 3)}: "
                   f"{'OK' if ok else 'FAILED'} {msg}")
        state.syslog("AOF574I", f"{n} RESTARTED BY AUTOMATION ({'OK' if ok else 'FAILED'})")
    _save(s)
    return "\n".join(out) or "AOF575I ALL RESOURCES IN DESIRED STATE"


def reset(name):
    s = _st()
    rs = s["resources"].setdefault(name.upper(), {"restarts": []})
    rs["restarts"], rs["autostat"] = [], "IDLE"
    _save(s)
    return f"AOF576I {name.upper()} RESET: RESTART COUNT CLEARED, AUTOMATION RESUMED"
