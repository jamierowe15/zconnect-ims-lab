"""Day 5 (Omegamon): monitoring, situations and alerts.

IBM OMEGAMON collects attributes from each subsystem (z/OS, IMS, CICS, MQ,
DB2, z/OS Connect) and evaluates *situations*: "IMS transaction stopped",
"queue depth > N", "response time > 1s". A situation that becomes true raises
an alert that goes to the operations console and pages on-call. Every
situation should point at a runbook so whoever is paged knows what to do first.

  python -m zlab omegamon             one dashboard snapshot + alerts
  python -m zlab omegamon --watch 5   refresh every 5 seconds (Ctrl+C to stop)
  python -m zlab omegamon --json      raw attributes (handy for scripting)
"""
import json
import time

from . import cics, ims, mq, smpe, state, sysplex, zosconnect

SIT = state.REPO / "monitoring" / "situations.json"


def collect():
    a = {}
    up = zosconnect.is_running()
    m = state.load("zcee/metrics.json", {})
    recent = [r for r in m.get("recent", []) if time.time() - r[0] < 300]
    errs = sum(1 for r in recent if r[1] >= 500)
    running_level = None
    if up:
        try:
            st, body, _ = zosconnect.call("GET", "/zosConnect/info", timeout=3)
            running_level = body if st == 200 else None
        except OSError:
            up = False
    a["zcee"] = {"up": up, "requests": m.get("requests", 0),
                 "recent_requests": len(recent),
                 "error_rate_pct": round(100 * errs / len(recent), 1) if recent else 0.0,
                 "avg_ms_recent": round(sum(r[2] for r in recent) / len(recent), 1) if recent else 0.0,
                 "restart_needed": bool(running_level and running_level.get("restartNeeded")),
                 "installed": smpe.product_version().get("version", "not installed")}
    try:
        s = ims.sysstate()
        a["ims"] = {"active": s["status"] == "ACTIVE",
                    "stopped_trans": sum(1 for t in s["transactions"].values() if t["status"] != "STARTED"),
                    "max_queue": max([len(t["queue"]) + len(t["suspend"]) for t in s["transactions"].values()] or [0]),
                    "stopped_dbs": sum(1 for d in s["databases"].values() if d["status"] != "STARTED"),
                    "regions_active": sum(1 for r in s["regions"] if r["status"] == "ACTIVE"),
                    "trans": {n: t["status"] for n, t in s["transactions"].items()}}
    except ims.ImsError:
        a["ims"] = {"active": False, "stopped_trans": 0, "max_queue": 0, "stopped_dbs": 0, "regions_active": 0, "trans": {}}
    try:
        r = cics.region()
        a["cics"] = {"active": r["status"] == "ACTIVE",
                     "disabled_progs": sum(1 for p in r["programs"].values() if p["status"] != "ENABLED"),
                     "dbctl": r["connections"]["IMSA"]["status"]}
    except cics.CicsError:
        a["cics"] = {"active": False, "disabled_progs": 0, "dbctl": "?"}
    qm = mq._qm()
    pct, inh = 0, 0
    for n, q in qm["queues"].items():
        if n.startswith("SYSTEM.") or n.endswith(".BOQ"):
            continue
        pct = max(pct, 100 * len(q["msgs"]) // max(1, q["maxdepth"]))
        inh += q["put"] != "ENABLED"
    a["mq"] = {"running": qm["status"] == "RUNNING", "max_pct_full": pct, "put_inhibited": inh,
               "boq_depth": sum(len(q["msgs"]) for n, q in qm["queues"].items() if n.endswith(".BOQ")),
               "dlq_depth": len(qm["queues"].get(qm["dlq"], {}).get("msgs", []))}
    p = sysplex.plex()
    a["sysplex"] = {"inactive": sum(1 for s in p["systems"].values() if s["status"] != "ACTIVE"),
                    "lost_structs": sum(1 for st in p["structures"].values() if st["cf"] is None)}
    c = smpe.csi()
    a["smpe"] = {"err_sysmods": sum(1 for h in c["global"]["holds"]
                                    if h["type"] == "ERROR" and h["sysmod"] in c["target"]["sysmods"]
                                    and not smpe._resolved(c, h["reason"]))}
    a["zcee"]["saf_available"] = bool(running_level.get("safAvailable", True)) if running_level else True
    try:                                        # Day 6: WLM performance index from SMF 123
        from . import perf
        an = perf.analyse(5)
        a["wlm"] = {"online_pi": round(an["all"]["pi"], 2) if an.get("n") else 0.0}
    except ImportError:
        pass
    sa = state.load("sa/state.json", {"resources": {}})
    a["sa"] = {"broken": sum(1 for r in sa["resources"].values() if r.get("autostat") == "BROKEN")}
    return a


def _get(attrs, dotted):
    cur = attrs
    for p in dotted.split("."):
        cur = cur.get(p) if isinstance(cur, dict) else None
    return cur


def evaluate(attrs=None):
    attrs = attrs or collect()
    sits = json.loads(SIT.read_text(encoding="utf-8"))["situations"]
    fired = []
    for s in sits:
        v = _get(attrs, s["attribute"])
        if v is None:
            continue
        ok = {"==": v == s["value"], ">": v > s["value"], "<": v < s["value"], ">=": v >= s["value"]}[s["op"]]
        if s["attribute"] == "zcee.up" and not attrs["zcee"]["up"]:
            ok = True
        if ok:
            fired.append({**s, "observed": v})
    prev = {f["name"] for f in state.load("omegamon/open_alerts.json", [])}
    with open(state.sub("omegamon") / "alerts.log", "a", encoding="utf-8") as fh:
        for f in fired:
            if f["name"] not in prev:
                fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} OPEN  {f['severity']:<8} {f['name']} observed={f['observed']}\n")
                state.syslog("KO4ALERT", f"{f['severity']} {f['name']} OBSERVED {f['observed']} - SEE {f['runbook']}")
        for n in prev - {f["name"] for f in fired}:
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} CLOSE          {n}\n")
    state.save("omegamon/open_alerts.json", fired)
    return attrs, fired


def dashboard(attrs, fired):
    z, i, c, q, p = attrs["zcee"], attrs["ims"], attrs["cics"], attrs["mq"], attrs["sysplex"]
    on = lambda b: "UP  " if b else "DOWN"
    lines = [
        "=" * 74,
        f" OMEGAMON (lab)   {time.strftime('%Y-%m-%d %H:%M:%S')}   SYSPLEX ZLABPLEX",
        "=" * 74,
        f" z/OS Connect ZCSRV1  {on(z['up'])}  level {z['installed']:<8} req(5m) {z['recent_requests']:>4}  "
        f"err {z['error_rate_pct']:>5}%  avg {z['avg_ms_recent']:>7}ms",
        f" IMS IMSA             {on(i['active'])}  regions {i['regions_active']}  stopped trans {i['stopped_trans']}  "
        f"max queue {i['max_queue']}  stopped DBs {i['stopped_dbs']}",
        f" CICS CICSA           {on(c['active'])}  disabled programs {c['disabled_progs']}  DBCTL {c['dbctl']}",
        f" MQ QM01              {on(q['running'])}  max % full {q['max_pct_full']:>3}  put-inhibited {q['put_inhibited']}  "
        f"BOQ {q['boq_depth']}  DLQ {q['dlq_depth']}",
        f" Sysplex              systems down {p['inactive']}  lost CF structures {p['lost_structs']}",
        f" SMP/E                applied PTFs in error {attrs['smpe']['err_sysmods']}     SA broken resources {attrs['sa']['broken']}",
    ]
    if "wlm" in attrs:
        lines.append(f" WLM ONLINE_API       performance index {attrs['wlm']['online_pi']} (over 1 = goal missed)")
    lines += [
        "-" * 74,
    ]
    if not fired:
        lines.append(" No situations true. All quiet.")
    for f in sorted(fired, key=lambda f: ["CRITICAL", "WARNING", "INFO"].index(f["severity"])):
        lines.append(f" [{f['severity']:<8}] {f['name']:<24} observed={str(f['observed']):<6} -> {f['runbook']}")
    return "\n".join(lines)


def main(args):
    if "--json" in args:
        print(json.dumps(collect(), indent=2))
        return 0
    if "--watch" in args:
        n = int(args[args.index("--watch") + 1]) if len(args) > args.index("--watch") + 1 else 5
        try:
            while True:
                a, f = evaluate()
                print("\033[2J\033[H" + dashboard(a, f), flush=True)
                time.sleep(n)
        except KeyboardInterrupt:
            return 0
    a, f = evaluate()
    print(dashboard(a, f))
    return 2 if any(x["severity"] == "CRITICAL" for x in f) else (1 if f else 0)
