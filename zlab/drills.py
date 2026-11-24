"""Day 5: on-call drills. Each one breaks the system the way real incidents happen,
pages you with a symptom (not the cause), and checks your fix.

  python -m zlab drill list
  python -m zlab drill start N     inject the fault and print the page
  python -m zlab drill hint N      one more hint each time you ask
  python -m zlab drill check N     did you fix it? (also writes evidence/drillN.txt)
  python -m zlab drill solve N     show the full answer (try first!)

Work them like a real incident: look (Omegamon, SYSLOG, logs, displays),
form a theory, fix the cause, verify, then write the incident note
(oncall/incident-template.md).
"""
import json
import os
import socket
import subprocess
import sys
import time

from . import cics, ims, mq, racf, smpe, state, sysauto, sysplex, zosconnect

EVID = state.REPO / "evidence"


def _ensure_up():
    if not zosconnect.is_running():
        ok, msg = zosconnect.start()
        if not ok:
            raise RuntimeError(f"z/OS Connect must be running for this drill: {msg}")


def _api_ok(path="/banking/v1/accounts/1000000002?customerNumber=00000001"):
    try:
        st, body, _ = zosconnect.call("GET", path, timeout=10)
        return st, body
    except OSError as e:
        return 0, str(e)


# --------------------------------------------------------------- drill 1 RACF
def d1_inject():
    _ensure_up()
    racf.run(f"PERMIT {zosconnect.PROFILE} CLASS(EJBROLE) ID(ZCINVOKE) DELETE")
    racf.run("SETROPTS RACLIST(EJBROLE) REFRESH")


def d1_check():
    ok = racf.check_access("APIUSER", "EJBROLE", zosconnect.PROFILE, "READ", log=False)
    st, _ = _api_ok()
    return ok and st == 200, f"APIUSER EJBROLE READ={ok}, GET account -> HTTP {st}"


# --------------------------------------------------------------- drill 2 IMS S0C7
def d2_inject():
    _ensure_up()
    roots = ims.load_db("CUSTDB")
    for c in roots:
        for a in c["children"]:
            if a["data"].startswith("1000000005"):
                a["data"] = a["data"][:13] + "  88O.10    " + a["data"][25:]    # letters/blanks in a numeric field
    ims.save_db("CUSTDB", roots)
    zosconnect.call("GET", "/banking/v1/accounts/1000000005?customerNumber=00000003", timeout=10)


def d2_check():
    s = ims.sysstate()
    t = s["transactions"]["ACCTINQ"]
    st, body = _api_ok()
    st5, b5 = _api_ok("/banking/v1/accounts/1000000005?customerNumber=00000003")
    ok = t["status"] == "STARTED" and not t["suspend"] and st == 200 and st5 == 200
    return ok, (f"ACCTINQ {t['status']}, suspended msgs {len(t['suspend'])}, other account HTTP {st}, "
                f"account 1000000005 HTTP {st5}")


# --------------------------------------------------------------- drill 3 CICS
def d3_inject():
    _ensure_up()
    cics.cemt("CEMT S PROG(ACCTUPD) DISABLED")


def d3_check():
    p = cics.region()["programs"]["ACCTUPD"]["status"]
    st, body, _ = zosconnect.call("POST", "/banking/v1/transfers",
                                  {"fromAccount": "1000000002", "toAccount": "1000000001", "amount": 1.00})
    done = st in (200, 201) and isinstance(body, dict) and body.get("message") == "TRANSFER COMPLETE"
    return p == "ENABLED" and done, f"ACCTUPD {p}, test transfer -> HTTP {st}"


# --------------------------------------------------------------- drill 4 port in use
BLOCKER = "drills/blocker.pid"


def d4_inject():
    zosconnect.stop()
    port = zosconnect.load_config()["http"]
    opt = "SO_EXCLUSIVEADDRUSE" if os.name == "nt" else "SO_REUSEADDR"   # Windows lets SO_REUSEADDR steal ports
    code = (f"import socket,time;s=socket.socket();s.setsockopt(socket.SOL_SOCKET,socket.{opt},1);"
            f"s.bind(('127.0.0.1',{port}));s.listen(5);time.sleep(86400)")
    kw = {"start_new_session": True} if os.name != "nt" else {"creationflags": 0x00000008}
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
    state.save(BLOCKER, {"pid": p.pid, "port": port, "name": "TESTSRV (python test listener left running)"})
    time.sleep(1)


def d4_check():
    up = zosconnect.is_running()
    st, _ = _api_ok() if up else (0, "")
    return up and st == 200, f"ZCSRV1 running={up}, GET account -> HTTP {st}"


# --------------------------------------------------------------- drill 5 PE PTF
def d5_inject():
    rc, out = smpe.run_commands("SET BOUNDARY(GLOBAL). RECEIVE.\nSET BOUNDARY(ZLABT).\n"
                                "APPLY SELECT(UI90004) GROUPEXTEND BYPASS(HOLDSYSTEM).")
    hold = state.sub("smpe", "holdin") / "HOLDDATA-26320.txt"
    hold.write_text("++HOLD(UI90004) ERROR FMID(HZCL300) REASON(PH90005) DATE(26320)\n"
                    "  COMMENT(UI90004 ADDS 1500 MS TO EVERY REQUEST - RESTORE OR APPLY THE FIX WHEN AVAILABLE).\n",
                    encoding="utf-8")
    zosconnect.stop()
    zosconnect.start()
    for _ in range(3):
        _api_ok()


def d5_check():
    applied = "UI90004" in smpe.csi()["target"]["sysmods"]
    up = zosconnect.is_running()
    t0 = time.time()
    st, _ = _api_ok() if up else (0, "")
    ms = (time.time() - t0) * 1000
    held = any(h["sysmod"] == "UI90004" and h["type"] == "ERROR" for h in smpe.csi()["global"]["holds"])
    ok = not applied and up and st == 200 and ms < 1000 and held
    return ok, (f"UI90004 applied={applied}, ERROR HOLDDATA received={held}, server up={up}, "
                f"test call HTTP {st} in {ms:.0f} ms")


# --------------------------------------------------------------- drill 6 MQ
def d6_inject():
    _ensure_up()
    for i in range(46):
        mq.put("BANK.TRANSFER.EVENTS", json.dumps({"event": "TRANSFER", "id": f"BACKLOG{i:03d}"}))
    mq.mqsc("ALTER QLOCAL(BANK.TRANSFER.EVENTS) PUT(DISABLED)")
    zosconnect.call("POST", "/banking/v1/transfers", {"fromAccount": "1000000002", "toAccount": "1000000001", "amount": 2.00})


def d6_check():
    qm = mq._qm()
    q = qm["queues"]["BANK.TRANSFER.EVENTS"]
    pct = 100 * len(q["msgs"]) // q["maxdepth"]
    return q["put"] == "ENABLED" and pct < 80, f"PUT({q['put']}) depth {len(q['msgs'])}/{q['maxdepth']} ({pct}%)"


# --------------------------------------------------------------- drill 7 sysplex
def d7_inject():
    _ensure_up()
    sysplex.command("CF CF01,FAIL")
    sysplex.command("V XCF,SYSB,OFFLINE")


def d7_check():
    h = sysplex.healthy()
    p = sysplex.plex()
    cf_ok = p["cfs"]["CF01"] == "ACTIVE"
    ok = len(h["active_systems"]) == 2 and not h["lost_structures"]
    return ok, (f"active systems {h['active_systems']}, lost structures {h['lost_structures'] or 'none'}, "
                f"CF01 {'ACTIVE' if cf_ok else 'FAILED (hardware call open - fine for this drill)'}")


# --------------------------------------------------------------- drill 8 SA broken
def d8_inject():
    _ensure_up()
    cfgf = zosconnect.ddir() / "server.xml"
    if cfgf.parent == zosconnect.ZDIR:
        raise RuntimeError("deploy the server first: python -m zlab deploy DEV")
    txt = cfgf.read_text(encoding="utf-8")
    txt = txt.replace('host="127.0.0.1"', 'host="10.255.255.1"', 1)       # an address this machine doesn't own
    cfgf.write_text(txt, encoding="utf-8")
    zosconnect.stop()
    for _ in range(4):
        sysauto.recover()


def d8_check():
    rs = state.load("sa/state.json", {"resources": {}})["resources"].get("ZCEE", {})
    up = zosconnect.is_running()
    st, _ = _api_ok() if up else (0, "")
    return rs.get("autostat") != "BROKEN" and up and st == 200, (
        f"SA ZCEE autostat={rs.get('autostat', 'IDLE')}, server up={up}, GET account -> HTTP {st}")


DRILLS = {
    1: {"title": "Every API call returns 403", "inject": d1_inject, "check": d1_check,
        "page": "P2 09:12 Mobile team: every call to /banking/v1 returns HTTP 403 since the security change last night. "
                "Customers can't see balances.",
        "hints": ["Read the 403 body: which BAQR message is it?",
                  "Look in SYSLOG for ICH408I: python -m zlab syslog --grep ICH408I",
                  "python -m zlab racf \"RLIST EJBROLE BBGZDFLT.zos.connect.access.roles.zosConnectAccess\"",
                  "After a PERMIT on a RACLISTed class, nothing changes until SETROPTS RACLIST(EJBROLE) REFRESH."],
        "solve": ["python -m zlab racf \"PERMIT BBGZDFLT.zos.connect.access.roles.zosConnectAccess CLASS(EJBROLE) ID(ZCINVOKE) ACCESS(READ)\"",
                  "python -m zlab racf \"SETROPTS RACLIST(EJBROLE) REFRESH\"",
                  "python -m zlab zcee call GET \"/banking/v1/accounts/1000000002?customerNumber=00000001\""],
        "runbook": "runbooks/RB02-api-errors.md"},
    2: {"title": "Account lookups time out (504), then IMS transaction stopped", "inject": d2_inject, "check": d2_check,
        "page": "P1 02:40 Omegamon: IMS_Tran_Stopped and IMS_Queue_Depth_High on IMSA. API returns 504 for "
                "GET /accounts. Batch team says a data fix ran at 02:00.",
        "hints": ["python -m zlab ims \"/DIS TRAN ALL\" - which transaction, what status, what abend?",
                  "python -m zlab syslog --grep DFS554A ; python -m zlab abend S0C7",
                  "Which account was being read? The suspended message holds the request: python -m zlab ims suspended ACCTINQ",
                  "Restarting the transaction alone will abend again on the same bad record. Fix the data first.",
                  "Repair the segment (lab DFSDDLT0 equivalent): python -m zlab ims fix-balance <acct> <amount>; "
                  "the batch team's log says the balance should be 880.10"],
        "solve": ["python -m zlab ims \"/DIS TRAN ACCTINQ\"",
                  "python -m zlab ims suspended ACCTINQ",
                  "python -m zlab ims fix-balance 1000000005 880.10",
                  "python -m zlab ims \"/STA TRAN ACCTINQ\"     (re-queues the suspended message, which now works)",
                  "python -m zlab zcee call GET \"/banking/v1/accounts/1000000005?customerNumber=00000003\""],
        "runbook": "runbooks/RB03-ims-tran-stopped.md"},
    3: {"title": "Transfers fail with 503", "inject": d3_inject, "check": d3_check,
        "page": "P2 11:05 Payments: POST /banking/v1/transfers returns 503. Balance lookups still work.",
        "hints": ["Only transfers fail, so look at what only transfers use: CICS program ACCTUPD.",
                  "python -m zlab syslog --grep DFHAC2206 ; python -m zlab abend AEI0",
                  "python -m zlab cics \"CEMT I PROG(ACCTUPD)\""],
        "solve": ["python -m zlab cics \"CEMT I PROG(ACCTUPD)\"",
                  "python -m zlab cics \"CEMT S PROG(ACCTUPD) ENABLED\"",
                  "Find out WHO disabled it and why before closing (change record? a deploy in progress?)."],
        "runbook": "runbooks/RB04-cics-program.md"},
    4: {"title": "z/OS Connect will not start after the maintenance window", "inject": d4_inject, "check": d4_check,
        "page": "P1 06:00 Ops: ZCSRV1 did not come back after the weekend IPL. SA shows it DOWN. Mobile banking down.",
        "hints": ["python -m zlab zcee start - read the exact message.",
                  "python -m zlab zcee log - CWWKO0221E means something already owns the port.",
                  "python -m zlab tcpip netstat - who is listening on 9080?",
                  "Stop the other listener (Windows: taskkill /PID <pid> /F, Linux/Git Bash: kill <pid>), then start ZCSRV1."],
        "solve": ["python -m zlab tcpip netstat", "kill <pid>   or   taskkill /PID <pid> /F", "python -m zlab zcee start",
                  "Follow-up: find who started a test listener on a production port."],
        "runbook": "runbooks/RB01-zcee-down.md"},
    5: {"title": "Everything is slow after last night's PTFs", "inject": d5_inject, "check": d5_check,
        "page": "P2 08:30 Omegamon: ZCON_Response_Slow - average response over 1.5 s since 01:00. Nothing changed in the apps.",
        "hints": ["python -m zlab omegamon - which situation, and since when?",
                  "What did change at 01:00? python -m zlab smpe \"SET BDY(GLOBAL). LIST SYSMODS.\"",
                  "IBM may have marked a PTF in error since: RECEIVE HOLDDATA, then REPORT ERRSYSMODS.",
                  "It's APPLYed but not ACCEPTed, so it can be RESTOREd. Then restart the server."],
        "solve": ["python -m zlab smpe \"SET BDY(GLOBAL). RECEIVE HOLDDATA. REPORT ERRSYSMODS.\"",
                  "python -m zlab smpe \"SET BDY(ZLABT). RESTORE SELECT(UI90004).\"",
                  "python -m zlab zcee stop && python -m zlab zcee start",
                  "Write it up and tell IBM support you hit APAR PH90005."],
        "runbook": "runbooks/RB06-smpe-maintenance.md"},
    6: {"title": "Transfer events are not reaching downstream", "inject": d6_inject, "check": d6_check,
        "page": "P3 14:20 Fraud team: no transfer events since 13:00. Omegamon: MQ_Put_Inhibited, MQ_Queue_Near_Full.",
        "hints": ["python -m zlab mq \"DISPLAY QLOCAL(BANK.*)\"",
                  "Two problems: PUT is DISABLED, and the consumer fell behind (depth near MAXDEPTH).",
                  "Transfers still succeed (event publishing is outside the money unit of work) - check SYSLOG DFHMQ0001."],
        "solve": ["python -m zlab mq \"ALTER QLOCAL(BANK.TRANSFER.EVENTS) PUT(ENABLED)\"",
                  "python -m zlab mq consume      (drain the backlog)",
                  "python -m zlab mq \"DISPLAY QLOCAL(BANK.TRANSFER.EVENTS)\""],
        "runbook": "runbooks/RB07-mq-queue-full.md"},
    7: {"title": "SYSB is gone and a coupling facility failed", "inject": d7_inject, "check": d7_check,
        "page": "P1 03:15 Hardware alert on CF01; SYSB partitioned out of ZLABPLEX. Is the bank still up?",
        "hints": ["First question on a P1: are customers affected? Call the API. Which system served it? (X-ZCON-System header)",
                  "python -m zlab sysplex \"D XCF,SYSPLEX\" ; python -m zlab sysplex \"D XCF,STR\"",
                  "Lost structures must be rebuilt in the surviving CF: SETXCF START,REBUILD,STRNAME=*",
                  "Then bring SYSB back (lab: IPL SYSB)."],
        "solve": ["python -m zlab zcee call GET \"/banking/v1/accounts/1000000002?customerNumber=00000001\" -v",
                  "python -m zlab sysplex \"SETXCF START,REBUILD,STRNAME=*,LOCATION=OTHER\"",
                  "python -m zlab sysplex \"IPL SYSB\"", "python -m zlab sysplex \"D XCF,STR\""],
        "runbook": "runbooks/RB08-sysplex.md"},
    8: {"title": "System Automation says ZCEE is BROKEN", "inject": d8_inject, "check": d8_check,
        "page": "P1 19:45 SA alert AOF580E: ZCEE exceeded its restart limit and is BROKEN. A config deploy ran at 19:30.",
        "hints": ["python -m zlab sa status ; python -m zlab syslog --grep AOF",
                  "SA restarting it again won't help. Why does it die at startup? python -m zlab zcee log",
                  "Compare the deployed server.xml with the repo: python -m zlab deploy status (hashes differ?)",
                  "Redeploy the known-good config (python -m zlab deploy DEV), then python -m zlab sa reset ZCEE and sa recover."],
        "solve": ["python -m zlab zcee log", "python -m zlab deploy DEV", "python -m zlab sa reset ZCEE",
                  "python -m zlab sa recover", "python -m zlab sa status"],
        "runbook": "runbooks/RB09-sa-broken.md"},
}


try:                                   # Day 6 adds drills 9-11 (performance, APF/PARMLIB, CPU/WLM)
    from .perf import DRILLS6
    DRILLS.update(DRILLS6)
except ImportError:
    pass


def tcpip_netstat():
    rows = ["EZZ2350I MVS TCP/IP NETSTAT CS     TCPIP NAME: TCPIP",
            "EZZ2585I USER ID  CONN     LOCAL SOCKET           STATE      PID"]
    cfg = zosconnect.load_config()
    if zosconnect.is_running():
        pid = zosconnect.pidfile().read_text()
        rows.append(f"         ZCSRV1   00001    {cfg['host']}..{cfg['http']:<9} LISTEN     {pid}")
        if cfg["https"]:
            rows.append(f"         ZCSRV1   00002    {cfg['host']}..{cfg['https']:<9} LISTEN     {pid}")
    b = state.load(BLOCKER, None)
    if b and zosconnect._pid_alive(b["pid"]):
        rows.append(f"         TESTSRV  00003    127.0.0.1..{b['port']:<9} LISTEN     {b['pid']}   <- {b['name']}")
    for port in (cfg["http"],):
        if zosconnect.port_open(port) and not zosconnect.is_running() and not (b and zosconnect._pid_alive(b["pid"])):
            rows.append(f"         ????????          127.0.0.1..{port:<9} LISTEN     (unknown - use netstat -ano / ss -ltnp)")
    return "\n".join(rows)


def run(action, n=None):
    if action == "list":
        return "\n".join(f"  {k}. {v['title']}" for k, v in DRILLS.items())
    d = DRILLS.get(int(n))
    if not d:
        return f"no drill {n}"
    st = state.load("drills/state.json", {})
    key = str(n)
    if action == "start":
        d["inject"]()
        st[key] = {"started": time.time(), "hints": 0}
        state.save("drills/state.json", st)
        return (f"PAGE  >>> {d['page']}\n\nDrill {n} is live. Investigate, fix, then: python -m zlab drill check {n}\n"
                f"Runbook: {d['runbook']}")
    if action == "hint":
        i = st.get(key, {}).get("hints", 0)
        st.setdefault(key, {"started": time.time(), "hints": 0})["hints"] = min(i + 1, len(d["hints"]))
        state.save("drills/state.json", st)
        return "\n".join(f"hint {j + 1}: {h}" for j, h in enumerate(d["hints"][:i + 1]))
    if action == "solve":
        return "\n".join(d["solve"])
    if action == "check":
        ok, detail = d["check"]()
        mins = (time.time() - st.get(key, {}).get("started", time.time())) / 60
        verdict = "RESOLVED" if ok else "NOT FIXED YET"
        text = (f"Drill {n} ({d['title']}): {verdict}\n  {detail}\n"
                f"  time {mins:.1f} min, hints used {st.get(key, {}).get('hints', 0)}")
        if ok and not os.environ.get("ZLAB_AUTOMATED"):     # automated runs (tests, CI evidence) don't count as yours
            EVID.mkdir(exist_ok=True)
            (EVID / f"drill{n}.txt").write_text(text + f"\n  checked {time.strftime('%Y-%m-%d %H:%M:%S')}\n", encoding="utf-8")
        return text
    return f"unknown action {action}"
