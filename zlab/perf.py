"""Day 6: performance analysis (WLM goals, SMF/RMF-style reports, bottlenecks, capacity).

With the performance model on (python -m zlab perf enable) every API call costs
real time, and capacity is real:
  * each IMS transaction needs an MPP region for its service time
    (perf/model.json service_ms), so with too few regions requests QUEUE;
  * CICS runs at most cics_maxtasks transfers at once;
  * CPU is shared: work in a service class as important as ONLINE_API (or more)
    takes CPU first, so a looping task in the wrong class slows everything
    (service time x 1 / (1 - its CPU share)).
Every request writes an SMF 123 record with the breakdown, so you can answer the
first question of any slowdown: *where is the time going?*

  python -m zlab perf enable|disable|status
  python -m zlab perf run [--rate TPS] [--seconds S]    load generator (server must be running)
  python -m zlab perf report [--minutes M]              RMF-style workload report + bottleneck
  python -m zlab perf cpu [--minutes M]                 CPU by address space
  python -m zlab perf capacity [--growth PCT]           regions/CPU needed for growth (Little's law)
  python -m zlab perf batch                             batch jobs from SMF 30
  python -m zlab perf wlm                               service classes, goals, current PI
"""
import contextlib
import json
import math
import random
import threading
import time

from . import smf, state

MODEL = state.REPO / "perf" / "model.json"
_tl = threading.local()
_cond = threading.Condition()
_inuse = {}
_tickets = {"next": 0, "waiting": {}}      # first come, first served, like an IMS message queue


def model():
    return json.loads(MODEL.read_text(encoding="utf-8"))


def enabled():
    return state.load("perf/state.json", {"enabled": False})["enabled"]


def set_enabled(on):
    state.save("perf/state.json", {"enabled": bool(on)})
    return f"performance model {'ON: transactions now cost real time' if on else 'OFF'}"


def _goal():
    from . import zos
    return zos.wlm_policy()["service_classes"]["ONLINE_API"]


# ------------------------------------------------------------------ inside the server
def _capacity(kind, cls):
    if kind == "CICS":
        return [f"CICSA.T{i}" for i in range(model()["cics_maxtasks"])]
    from . import ims
    regs = [r for r in ims.sysstate()["regions"] if r["status"] == "ACTIVE" and cls in r["classes"]]
    return [f"IMSAMPP{r['id']}" for r in regs]


def contention():
    """CPU share taken by work at least as important as ONLINE_API (importance 1)."""
    try:
        from . import zos
        jobs = zos.running_jobs()
        share = sum(j["cpu_util"] for j in jobs.values() if zos.importance(j["srvclass"]) <= 1)
        low = sum(j["cpu_util"] for j in jobs.values() if zos.importance(j["srvclass"]) > 1)
    except Exception:
        share, low = 0.0, 0.0
    return 1.0 / max(0.1, 1.0 - min(share, 0.9)) * (1.0 + 0.05 * min(low, 1.0))


@contextlib.contextmanager
def admit(kind, name, cls=1):
    """Wait for a region (IMS) or task slot (CICS) and spend the modelled service time in it.
    The lab's own Python work (JSON files, the COBOL call) runs *after* the slot is released, so how
    fast your PC is never changes the modelled mainframe numbers."""
    _tl.t = {"wait_ms": 0.0, "exec_ms": 0.0, "cpu_ms": 0.0, "asid": "CICSA" if kind == "CICS" else "IMSA"}
    if not enabled():
        yield
        return
    m = model()
    key = (kind, cls)
    t0 = time.time()
    slot = None
    with _cond:
        me = _tickets["next"]
        _tickets["next"] += 1
        queue = _tickets["waiting"].setdefault(key, [])
        queue.append(me)
        while True:
            slots = _capacity(kind, cls)
            busy = _inuse.setdefault(key, set())
            free = [s for s in slots if s not in busy]
            if free and queue[0] == me:
                slot = free[0]
                busy.add(slot)
                queue.pop(0)
                _cond.notify_all()
                break
            _cond.wait(0.02)
            if time.time() - t0 > 20:
                queue.remove(me)
                raise TimeoutError(f"no {kind} capacity for class {cls} after 20 s")
    t1 = time.time()
    svc = m["service_ms"].get(name, 30)
    try:
        time.sleep(svc * contention() / 1000)
    finally:
        t2 = time.time()
        with _cond:
            _inuse[key].discard(slot)
            _cond.notify_all()
    _tl.t = {"wait_ms": (t1 - t0) * 1000, "exec_ms": (t2 - t1) * 1000, "cpu_ms": float(svc),
             "asid": slot.split(".")[0]}
    yield


def last_timing():
    return getattr(_tl, "t", {"wait_ms": 0.0, "exec_ms": 0.0, "cpu_ms": 0.0, "asid": "-"})


def record_request(op, status, total_ms, system, user):
    """SMF 123. With the model on, resp_ms is the modelled mainframe response (gateway + wait + exec) and
    overhead_ms is the lab's own PC time, reported separately so a slow PC can't fake a slowdown."""
    t = last_timing()
    on = enabled()
    gw = model()["gateway_ms"] if on else 0
    resp = gw + t["wait_ms"] + t["exec_ms"] if on else total_ms
    smf.write(123, {"op": op, "status": status, "total_ms": round(total_ms, 2), "resp_ms": round(resp, 2),
                    "overhead_ms": round(max(0.0, total_ms - resp), 2) if on else 0.0,
                    "wait_ms": round(t["wait_ms"], 2), "exec_ms": round(t["exec_ms"], 2), "cpu_ms": t["cpu_ms"],
                    "gw_cpu_ms": gw, "asid": t["asid"], "system": system, "user": user, "srvclass": "ONLINE_API"})
    _tl.t = {"wait_ms": 0.0, "exec_ms": 0.0, "cpu_ms": 0.0, "asid": "-"}


# ------------------------------------------------------------------ load generator
OPS = {
    "getAccount": ("GET", "/banking/v1/accounts/{a}?customerNumber={c}", None),
    "listAccounts": ("GET", "/banking/v1/customers/{c}/accounts", None),
    "createTransfer": ("POST", "/banking/v1/transfers", {"fromAccount": "1000000007", "toAccount": "1000000001", "amount": 0.01}),
}
ACCTS = [("1000000001", "00000001"), ("1000000002", "00000001"), ("1000000003", "00000002"), ("1000000005", "00000003"),
         ("1000000007", "00000004")]


def run(rate=None, seconds=None, seed=7):
    """Open-loop load: requests arrive at random (Poisson) at rate_tps, whatever the response times are,
    the way customers keep arriving whether or not the bank is slow."""
    from . import zosconnect
    m = model()
    rate = float(rate or m["rate_tps"])
    seconds = float(seconds or m["default_seconds"])
    if not zosconnect.is_running():
        return "ZCSRV1 is not running: python -m zlab zcee start"
    mix = m["mix"]
    names = list(mix)
    weights = [mix[n] for n in names]
    rnd = random.Random(seed)
    res, lock = [], threading.Lock()
    gate = threading.Semaphore(200)

    def one(op, a, c):
        meth, path, body = OPS[op]
        t0 = time.time()
        try:
            st, _, _ = zosconnect.call(meth, path.format(a=a, c=c), body, timeout=30)
        except OSError:
            st = 0
        with lock:
            res.append((op, st, (time.time() - t0) * 1000))
        gate.release()
    threads = []
    t_start = time.time()
    t_next = t_start
    while t_next < t_start + seconds:
        delay = t_next - time.time()
        if delay > 0:
            time.sleep(delay)
        gate.acquire()
        a, c = rnd.choice(ACCTS)
        th = threading.Thread(target=one, args=(rnd.choices(names, weights)[0], a, c))
        th.start()
        threads.append(th)
        t_next += rnd.expovariate(rate)
    for th in threads:
        th.join()
    span = time.time() - t_start
    state.save("perf/lastrun.json", {"since": t_start, "seconds": seconds, "rate": rate})
    lat = sorted(r[2] for r in res)
    errs = sum(1 for r in res if r[1] >= 500 or r[1] == 0)
    return (f"perf run: {rate:g} requests/s arriving for {seconds:.0f}s -> {len(res)} requests, "
            f"errors {errs}, as seen by the client (includes lab overhead): p50 {pct(lat, 50):.0f} ms, p90 {pct(lat, 90):.0f} ms"
            + ("" if enabled() else "\n  (performance model is OFF, so these are just Python speeds: perf enable)"))


def pct(values, p):
    if not values:
        return 0.0
    k = max(0, min(len(values) - 1, math.ceil(p / 100 * len(values)) - 1))
    return values[k]


# ------------------------------------------------------------------ RMF-style reports
def analyse(minutes=5.0, since=None, span=None):
    recs = [r for r in smf.read(123, since if since is not None else time.time() - minutes * 60)
            if r["op"] not in ("metrics", "health", "admin", "openapi")]
    goal = _goal()
    out = {"n": len(recs), "goal_ms": goal["within_ms"], "goal_pct": goal["percent"], "ops": {}}
    if not recs:
        return out
    span = span or max(1.0, recs[-1]["ts"] - recs[0]["ts"])
    out["span_s"] = span

    def stats(rs):
        tot = sorted(r.get("resp_ms", r["total_ms"]) for r in rs)
        w = sum(r["wait_ms"] for r in rs) / len(rs)
        e = sum(r["exec_ms"] for r in rs) / len(rs)
        avg = sum(tot) / len(tot)
        within = 100 * sum(1 for t in tot if t <= goal["within_ms"]) / len(tot)
        at = pct(tot, goal["percent"])
        return {"n": len(rs), "tps": len(rs) / span, "avg": avg, "p50": pct(tot, 50), "p90": pct(tot, 90),
                "p99": pct(tot, 99), "wait": w, "exec": e, "other": max(0.0, avg - w - e), "within": within,
                "pi": at / goal["within_ms"], "cpu_ms": sum(r["cpu_ms"] for r in rs) / len(rs),
                "ovhd": sum(r.get("overhead_ms", 0.0) for r in rs) / len(rs)}
    out["all"] = stats(recs)
    for op in sorted({r["op"] for r in recs}):
        out["ops"][op] = stats([r for r in recs if r["op"] == op])
    return out


def verdict(a):
    if not a.get("n"):
        return "No SMF 123 records in that window. Is ZCSRV1 running and getting traffic? Is TYPE(123) in SMFPRM00 (zos \"D SMF\")?"
    s = a["all"]
    if s["pi"] <= 1.0:
        return f"ONLINE_API is meeting its goal (PI {s['pi']:.2f}). Nothing to fix; keep the numbers as your baseline."
    mdl = model()
    base = sum(mdl["service_ms"].values()) / len(mdl["service_ms"])
    if s["exec"] > 2.0 * base:      # check this first: slow execution also causes queueing behind it
        return (f"Goal missed (PI {s['pi']:.2f}). EXECUTION is slow ({s['exec']:.0f} ms vs about {base:.0f} ms normal): "
                f"the transactions are being starved of CPU, and the queueing ({s['wait']:.0f} ms) is a knock-on effect. "
                f"Look for something else using CPU at the same or higher importance: perf cpu, zos \"D A,L\", perf wlm.")
    if s["wait"] > 0.4 * s["avg"]:
        return (f"Goal missed (PI {s['pi']:.2f}). {100 * s['wait'] / s['avg']:.0f}% of response time is WAITING for a "
                f"back-end slot while execution time is normal: not enough IMS regions (or CICS tasks) for this load. "
                f"Check ims \"/DIS ACTIVE\"; start or add regions, then measure again (perf capacity shows how many).")
    return f"Goal missed (PI {s['pi']:.2f}) with no single dominant cause; look at the per-operation breakdown."


def report(minutes=None):
    """Workload report for the last perf run (default) or the last N minutes."""
    last = state.load("perf/lastrun.json", None)
    if minutes is None and last:
        a = analyse(since=last["since"], span=last["seconds"])
        window = f"last perf run ({last['rate']:g}/s)"
    else:
        minutes = minutes or 5.0
        a = analyse(minutes)
        window = f"last {minutes:g} min"
    g = f"{a['goal_pct']}% within {a['goal_ms']} ms"
    lines = ["=" * 92, f" WORKLOAD ACTIVITY (lab RMF)   SERVICE CLASS ONLINE_API   GOAL {g}   {window}", "=" * 92]
    if a.get("n"):
        hdr = f" {'OPERATION':<16}{'COUNT':>6}{'TPS':>7}{'AVG':>7}{'P50':>7}{'P90':>7}{'P99':>7}{'WAIT':>7}{'EXEC':>7}{'%GOAL':>7}{'PI':>6}"
        lines.append(hdr)
        lines.append(" " + "-" * 90)
        rows = [("ALL", a["all"])] + list(a["ops"].items())
        for name, s in rows:
            lines.append(f" {name:<16}{s['n']:>6}{s['tps']:>7.1f}{s['avg']:>7.0f}{s['p50']:>7.0f}{s['p90']:>7.0f}{s['p99']:>7.0f}"
                         f"{s['wait']:>7.0f}{s['exec']:>7.0f}{s['within']:>7.1f}{s['pi']:>6.2f}")
        lines.append(" times in ms. WAIT = queued for an IMS region / CICS task. EXEC = running in it. PI > 1 = goal missed.")
        lines.append(f" (lab overhead on this PC, not counted above: {a['all']['ovhd']:.0f} ms per request on average)")
    lines.append("-" * 92)
    lines.append(" " + verdict(a))
    return "\n".join(lines)


def cpu_by_address_space(minutes=1.0):
    """CPU % of the LPAR used by each address space over the window (from SMF 123 + running jobs)."""
    m = model()
    since = time.time() - minutes * 60
    recs = smf.read(123, since)
    span = minutes * 60
    if recs:
        span = max(1.0, min(span, time.time() - recs[0]["ts"]))
    capacity_ms = span * 1000 * m["cps"]
    use = {}
    for r in recs:
        use[r["asid"]] = use.get(r["asid"], 0.0) + r["cpu_ms"]
        use["ZCSRV1"] = use.get("ZCSRV1", 0.0) + r.get("gw_cpu_ms", 0)
    pcts = {k: 100 * v / capacity_ms for k, v in use.items() if k != "-"}
    try:
        from . import zos
        for n, j in zos.running_jobs().items():
            pcts[n] = pcts.get(n, 0.0) + 100 * j["cpu_util"]      # cpu_util is a share of the whole LPAR
    except Exception:
        pass
    return pcts


def cpu_report(minutes=1.0):
    p = cpu_by_address_space(minutes)
    total = sum(p.values())
    lines = [f" CPU ACTIVITY (lab RMF)  LPAR SYSA  {model()['cps']} CPs  last {minutes:g} min   LPAR BUSY {min(total, 100):.1f}%",
             f" {'JOBNAME':<10}{'CPU%':>7}  SRVCLASS"]
    try:
        from . import zos
        classes = {n: j["srvclass"] for n, j in zos.running_jobs().items()}
    except Exception:
        classes = {}
    for n, v in sorted(p.items(), key=lambda x: -x[1]):
        lines.append(f" {n:<10}{v:>7.1f}  {classes.get(n, 'STCHIGH' if n != 'ZCSRV1' else 'STCHIGH')}")
    if total > 85:
        lines.append(" LPAR is over 85% busy: online work will queue for CPU unless lower-importance work gives way.")
    return "\n".join(lines)


def capacity(growth_pct=0.0, minutes=None, target_util=0.7):
    """How many regions and how much CPU the measured load needs, now and after growth.
    Little's law: busy servers = arrival rate x service time. Uses the last perf run unless minutes is given."""
    last = state.load("perf/lastrun.json", None)
    if minutes is None and last:
        a = analyse(since=last["since"], span=last["seconds"])
    else:
        a = analyse(minutes or 5.0)
    m = model()
    if not a.get("n"):
        return "No measured load yet: run perf run first."
    f = 1 + growth_pct / 100
    svc = {"getAccount": m["service_ms"]["ACCTINQ"], "listAccounts": m["service_ms"]["CUSTLST"],
           "createTransfer": m["service_ms"]["ACCTUPD"]}
    ims_busy = sum(s["tps"] * f * svc.get(op, 0) / 1000 for op, s in a["ops"].items() if op != "createTransfer")
    cics_busy = a["ops"].get("createTransfer", {}).get("tps", 0) * f * svc["createTransfer"] / 1000
    cpu = sum(s["tps"] * f * (svc.get(op, 0) + m["gateway_ms"]) / 1000 for op, s in a["ops"].items())
    from . import ims
    regions = sum(1 for r in ims.sysstate()["regions"] if r["status"] == "ACTIVE" and 1 in r["classes"])
    need = max(1, math.ceil(ims_busy / target_util))
    lines = [f" CAPACITY PLAN  measured {a['all']['tps']:.1f} tps over {a['span_s']:.0f}s, growth {growth_pct:g}% "
             f"-> {a['all']['tps'] * f:.1f} tps   (target utilization {target_util:.0%})",
             f"  IMS class 1: {ims_busy:.2f} regions busy on average -> need {need}, have {regions}"
             f"{'  << ADD REGIONS' if need > regions else ''}",
             f"  CICS ACCTUPD: {cics_busy:.2f} tasks busy -> MAXTASKS {m['cics_maxtasks']} is "
             f"{'enough' if cics_busy / target_util <= m['cics_maxtasks'] else 'NOT enough'}",
             f"  CPU: {cpu:.2f} CPs busy of {m['cps']} -> {100 * cpu / m['cps']:.0f}% LPAR busy"
             f"{'  << MORE CAPACITY NEEDED' if cpu / m['cps'] > target_util else ''}",
             "  Note: lab arrival rates come from perf run; at work they come from production SMF at the peak hour."]
    return "\n".join(lines)


def batch_report(n=15):
    recs = [r for r in smf.read(30) if r.get("record") == "JOB"][-n:]
    if not recs:
        return "No SMF 30 job records yet (submit a job; check TYPE(30) is in SMFPRM00)."
    lines = [f" {'JOBNAME':<9}{'JOBID':<10}{'END':<10}{'ELAPSED':>9}{'STEPS':>6}  RESULT"]
    for r in recs:
        lines.append(f" {r['jobname']:<9}{r['jobid']:<10}{time.strftime('%H:%M:%S', time.localtime(r['ts'])):<10}"
                     f"{r['elapsed_ms']:>7.0f}ms{r['steps']:>6}  {r['result']}")
    return "\n".join(lines)


def wlm_report():
    from . import zos
    p = zos.wlm_policy()
    a = analyse(5)
    lines = [f" WLM POLICY {p['policy']}"]
    for n, sc in p["service_classes"].items():
        goal = {"percentile": f"{sc.get('percent')}% within {sc.get('within_ms')} ms", "velocity": f"velocity {sc.get('velocity')}",
                "discretionary": "discretionary", "system": "system"}[sc["goal"]]
        pi = f"  PI {a['all']['pi']:.2f}" if n == "ONLINE_API" and a.get("n") else ""
        lines.append(f"  {n:<11} imp {sc['importance']}  {goal:<26}{pi}  {sc['description']}")
    lines.append(" CLASSIFICATION RULES (first match wins)")
    for r in p["classification"]:
        lines.append(f"  {r['subsystem']:<5} {r['qualifier']:<8} -> {r['service_class']}")
    return "\n".join(lines)


# ------------------------------------------------------------------ Day 6 drills
def _quiet_load(seconds=4):
    t0 = time.time()
    run(seconds=seconds)
    return analyse(since=t0)


def _ensure():
    from . import zosconnect
    set_enabled(True)
    if not zosconnect.is_running():
        ok, msg = zosconnect.start()
        if not ok:
            raise RuntimeError(msg)


def d9_inject():
    from . import ims
    _ensure()
    ims.command("/STO REGION 2")
    _quiet_load(5)


def d9_check():
    from . import ims
    regions = sum(1 for r in ims.sysstate()["regions"] if r["status"] == "ACTIVE" and 1 in r["classes"])
    a = _quiet_load(4)
    pi = a["all"]["pi"] if a.get("n") else 9
    return regions >= 2 and pi <= 1.0, f"active class-1 regions {regions}, fresh load PI {pi:.2f} (goal <= 1.00)"


def d10_inject():
    from . import zos
    _ensure()
    zos.parmlib("del", "PROG00", "ZLAB.SBAQLIB")
    zos.ipl()


def d10_check():
    from . import zos, zosconnect
    apf = zos.apf_ok("ZLAB.SBAQLIB")
    perm = "ZLAB.SBAQLIB" in zos.member_text("PROG00").upper()
    up = zosconnect.is_running()
    st = zosconnect.call("GET", "/banking/v1/accounts/1000000002?customerNumber=00000001")[0] if up else 0
    return apf and perm and st == 200, (f"APF now={apf}, in PROG00 for next IPL={perm}, ZCSRV1 up={up}, "
                                        f"GET account -> HTTP {st}")


def d11_inject():
    from . import zos
    _ensure()
    zos.start_job("ZLABLOOP", "STC", cpu_util=0.85)        # STC '*' rule puts it in STCHIGH (importance 1)
    _quiet_load(5)


def d11_check():
    from . import zos
    j = zos.running_jobs().get("ZLABLOOP")
    harmless = j is None or zos.importance(j["srvclass"]) > 1
    a = _quiet_load(4)
    pi = a["all"]["pi"] if a.get("n") else 9
    return harmless and pi <= 1.0, (f"ZLABLOOP {'gone' if j is None else 'in ' + j['srvclass']}, fresh load PI {pi:.2f}")


DRILLS6 = {
    9: {"title": "Lunchtime slowdown: ONLINE_API missing its WLM goal", "inject": d9_inject, "check": d9_check,
        "page": "P2 12:10 Omegamon: ZCON_Response_Slow; WLM says ONLINE_API PI 1.4. Mobile team: 'balances take half a second'. No changes today.",
        "hints": ["Where is the time going? python -m zlab perf report",
                  "WAIT is time queued for an IMS region. How many regions are serving class 1? python -m zlab ims \"/DIS ACTIVE\"",
                  "python -m zlab perf capacity tells you how many regions this load needs.",
                  "Start the stopped region, then measure again with perf run + perf report."],
        "solve": ["python -m zlab perf report", "python -m zlab ims \"/DIS ACTIVE\"", "python -m zlab ims \"/STA REGION 2\"",
                  "python -m zlab perf run && python -m zlab perf report",
                  "Follow-up: who stopped region 2 and why? Add a situation for 'fewer than 2 MPPs for class 1'."],
        "runbook": "runbooks/RB10-performance.md"},
    10: {"title": "After the weekend IPL every API call fails with 500", "inject": d10_inject, "check": d10_check,
         "page": "P1 06:05 Mobile banking down since the Sunday IPL: every API call HTTP 500 BAQR0410E. ZCSRV1 is up. Nothing deployed.",
         "hints": ["python -m zlab zcee log - what does the server say at startup about authorized services?",
                   "The angel gives SAF (RACF) services only to code from APF-authorized libraries: python -m zlab zos \"D PROG,APF\"",
                   "What changed at the IPL? PARMLIB: python -m zlab zos parmlib show PROG00",
                   "Two fixes: SETPROG now (dynamic) AND put it back in PROG00 (permanent). Then restart ZCSRV1."],
         "solve": ["python -m zlab zos \"SETPROG APF,ADD,DSNAME=ZLAB.SBAQLIB,SMS\"",
                   "python -m zlab zos parmlib add PROG00 \"APF ADD DSNAME(ZLAB.SBAQLIB) SMS\"",
                   "python -m zlab zos parmlib check PROG00",
                   "python -m zlab zos \"P ZCSRV1\"  then  python -m zlab zos \"S ZCSRV1\"",
                   "Follow-up: find the PARMLIB change that removed it; require change records for PARMLIB edits."],
         "runbook": "runbooks/RB11-apf-parmlib.md"},
    11: {"title": "CPU at 90% and online response collapsing", "inject": d11_inject, "check": d11_check,
         "page": "P1 15:30 RMF: SYSA LPAR 95% busy. ONLINE_API PI far above 1. IMS regions are all up. A developer started a 'quick test' STC at 15:20.",
         "hints": ["python -m zlab perf report - is it WAIT (queueing) or EXEC (slow execution)?",
                   "python -m zlab perf cpu ; python -m zlab zos \"D A,L\" - who is using the CPU, in which service class?",
                   "python -m zlab perf wlm - why is a test task in STCHIGH (importance 1)? Look at the classification rules.",
                   "Either cancel it (C ZLABLOOP) or demote it (RESET ZLABLOOP,SRVCLASS=DISCRETN). Then measure."],
         "solve": ["python -m zlab perf cpu", "python -m zlab zos \"D A,ZLABLOOP\"",
                   "python -m zlab zos \"RESET ZLABLOOP,SRVCLASS=DISCRETN\"   (or: python -m zlab zos \"C ZLABLOOP\")",
                   "python -m zlab perf run && python -m zlab perf report",
                   "Follow-up: fix the WLM rule that classifies every unknown STC as STCHIGH."],
         "runbook": "runbooks/RB10-performance.md"},
}
