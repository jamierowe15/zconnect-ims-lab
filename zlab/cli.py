"""Command line for the lab:  python -m zlab <command> ...   (python -m zlab help)"""
import importlib
import importlib.util
import json
import shutil
import sys
import time

from . import state

DAY_OF = {"datasets": 1, "jcl": 1, "racf": 1, "abend": 1, "hlasm": 1, "ims": 2, "db2": 2, "programs": 2,
          "copybook": 2, "zosconnect": 3, "cics": 3, "mq": 3, "smpe": 4, "deploy": 4, "omegamon": 5,
          "sysauto": 5, "sysplex": 5, "drills": 5, "zos": 6, "smf": 6, "perf": 6}


class NotYet(Exception):
    pass


def have(name):
    return importlib.util.find_spec(f"zlab.{name}") is not None


def m(name):
    """Import a lab module, or explain which day adds it."""
    if not have(name):
        raise NotYet(f"'{name}' arrives on Day {DAY_OF.get(name, '?')} of the lab "
                     f"(bash zconnect-ims-lab.sh day {DAY_OF.get(name, '?')})")
    return importlib.import_module(f"zlab.{name}")

HELP = """\
z/OS Connect & IMS systems programmer lab   (python -m zlab <command>)

 setup     init [--no-tls]          build the whole simulated system from the repo
           reset                    stop everything and delete .zos/
           status                   one-line health of every subsystem
           demo                     guided end-to-end tour (starts the server)
 Day 1     ds list [LEVEL] | ds print DSN | ds members DSN
           jcl submit FILE|'ZLAB.JCL.CNTL(MEMBER)'     spool [JOBID]
           racf "<RACF command>"     abend <code>     asm FILE     syslog [--grep X] [-n N]
 Day 2     ims "</IMS command>"     ims suspended TRAN    ims fix-balance ACCT AMOUNT
           ims dli PSB "GU CUSTOMER(CUSTNO=00000001)" ["GNP ACCOUNT" ...]
           db2 "<SQL>"               layout COPYBOOK
 Day 3     zcee start|stop|status|run|log [-n N]
           zcee call METHOD PATH [JSON] [--user U] [--password P] [--https] [-v]
           zcee apireq fxrates USD   cics "CEMT ..."   tls gen   tcpip netstat
 Day 4     smpe "<SMP/E commands>"   (or jcl submit jcl/SMPPTF.jcl)
           change validate FILE     deploy DEV|QAT|PROD [--change FILE]    deploy status
 Day 5     omegamon [--watch N] [--json]     sa status|start R|stop R|recover|reset R
           sysplex "<command>"      mq "<MQSC>"   mq consume [--fail-on TEXT]
           drill list|start N|hint N|check N|solve N
 Day 6     zos "D A,L" | "D PROG,APF" | "D SMF" | "D IPLINFO" | "SETPROG APF,ADD,DSNAME=x,SMS" | "C job" | "RESET job,SRVCLASS=x"
           zos parmlib list|show|check|add|del MEMBER ["statement"]     zos ipl
           perf enable|disable|status   perf run [--rate TPS] [--seconds S]   perf report [--minutes M]
           perf cpu   perf capacity [--growth PCT]   perf batch   perf wlm     smf list | smf dump TYPE [-n N]
"""

JCLLIB = "ZLAB.JCL.CNTL"


def out(x):
    print(x if isinstance(x, str) else json.dumps(x, indent=2))


def _load_pds(dsn, folder, pattern):
    m("datasets").allocate(dsn, dsorg="PO", recfm="FB", lrecl=80, volser="ZLAB01", replace=True)
    n = 0
    for f in sorted((state.REPO / folder).glob(pattern)):
        m("datasets").write(f"{dsn}({f.stem.upper()[:8]})", f.read_text(encoding="utf-8").splitlines())
        n += 1
    return n


def submit_and_report(path_or_member, quiet=False):
    if path_or_member.upper().startswith(JCLLIB):
        text = "\n".join(m("datasets").read(path_or_member))
    else:
        p = state.REPO / path_or_member if not path_or_member.startswith("/") else path_or_member
        from pathlib import Path
        text = Path(p).read_text(encoding="utf-8")
    res = m("jcl").submit(text)
    if not quiet:
        print("\n".join(res["log"]))
    return res


def cmd_init(args):
    """Build the simulated system from the repo, using whatever days are present."""
    if have("zosconnect") and m("zosconnect").is_running():
        m("zosconnect").stop()
    shutil.rmtree(state.home(), ignore_errors=True)
    steps = []
    t0 = time.time()
    ds = m("datasets")
    n = _load_pds(JCLLIB, "jcl", "*.jcl")
    _load_pds("ZLAB.ASM.SOURCE", "asm", "*.asm")
    if (state.REPO / "cobol").exists():
        _load_pds("ZLAB.COBOL.SOURCE", "cobol", "*.cbl")
        _load_pds("ZLAB.COBOL.COPYLIB", "cobol/copybooks", "*.cpy")
    ds.allocate("ZLAB.LOADLIB", dsorg="PO", recfm="U", lrecl=0, volser="ZLAB01")
    steps.append(f"data sets      ZLAB.JCL.CNTL ({n} jobs), ASM/COBOL source, LOADLIB")
    r = submit_and_report(f"{JCLLIB}(RACFDEF)", quiet=True)
    steps.append(f"RACF           job RACFDEF {r['jobid']} ended RC={r['maxcc']:04d}")
    if have("ims"):
        m("db2").install()
        m("ims").install()
        state.save("db2/status.json", {"status": "UP"})
        r = submit_and_report(f"{JCLLIB}(COBCOMP)", quiet=True)
        how = "GnuCOBOL" if shutil.which("cobc") else "Python twins (cobc not installed)"
        steps.append(f"IMS + DB2      IMSA (CUSTDB loaded), DSNA; COBCOMP {r['jobid']} RC={r['maxcc']:04d} using {how}")
    if have("cics"):
        m("cics").install()
        m("mq").install()
        steps.append("CICS + MQ      CICSA (ACCTUPD), QM01 (BANK.TRANSFER.EVENTS)")
    if have("sysplex"):
        m("sysplex").install()
        steps.append("sysplex        ZLABPLEX: SYSA + SYSB, CF01 + CF02")
    if have("smpe"):
        r = submit_and_report(f"{JCLLIB}(SMPINST)", quiet=True)
        steps.append(f"SMP/E          job SMPINST {r['jobid']} RC={r['maxcc']:04d}: "
                     f"HZCL300 level {m('smpe').product_version().get('version')}")
        rc, lines = m("deploy").deploy("DEV")
        steps.append(f"deploy         {lines[-1].split(' (')[0]}")
    if have("zosconnect") and "--no-tls" not in args:
        ok, msg = m("zosconnect").tls_gen()
        steps.append(f"TLS            {msg if ok else 'skipped: ' + msg}")
    if have("zos"):
        _load_pds("SYS1.PARMLIB", "parmlib", "*.txt")
        m("zos").install()
        m("perf").set_enabled(False)
        steps.append("z/OS           SYS1.PARMLIB (IEASYS00, PROG00, SMFPRM00 ...), IPL done, APF + LNKLST built, SMF on")
    if have("sysauto"):
        pol = m("sysauto").policy()["resources"]
        state.save("sa/state.json", {"resources": {k: {"goal": "AVAILABLE", "restarts": [], "autostat": "IDLE"} for k in pol}})
    print("\n".join(f"  {x}" for x in steps))
    nxt = "python -m zlab demo" if have("zosconnect") else "python -m zlab jcl submit jcl/ALLOCDS.jcl"
    print(f"\nzlab system ready in {time.time() - t0:.1f}s. Next: {nxt}")
    return 0


def cmd_reset(args):
    if m("zosconnect").is_running():
        print(m("zosconnect").stop())
    shutil.rmtree(state.home(), ignore_errors=True)
    print("removed .zos/ - run python -m zlab init")
    return 0


def cmd_status(args):
    a = m("omegamon").collect()
    print(m("omegamon").dashboard(a, []).split("-" * 74)[0])
    return 0


def cmd_ds(args):
    sub = args[0] if args else "list"
    if sub == "list":
        for k, v in m("datasets").listcat(args[1] if len(args) > 1 else "").items():
            print(f"{k:<44} {v['dsorg']} {v['recfm']:<3} {v['lrecl']:>4} {v['volser']}")
    elif sub == "print":
        print("\n".join(m("datasets").read(args[1])))
    elif sub == "members":
        print("\n".join(m("datasets").members(args[1])))
    return 0


def cmd_jcl(args):
    if not args or args[0] != "submit":
        print("usage: jcl submit FILE")
        return 12
    r = submit_and_report(args[1])
    return 0 if not r["abend"] and r["maxcc"] <= 4 else 8


def cmd_spool(args):
    sp = state.sub("spool")
    files = sorted(sp.glob("JOB*.txt"))
    if not args:
        for f in files[-15:]:
            first = f.read_text(encoding="utf-8").splitlines()
            print(f"{f.stem}  {first[0][9:] if first else ''}  ->  {first[-1] if first else ''}")
        return 0
    print((sp / f"{args[0].upper()}.txt").read_text(encoding="utf-8"))
    return 0


def cmd_racf(args):
    try:
        print(m("racf").run(" ".join(args)))
        return 0
    except (m("racf").RacfError, KeyError, IndexError) as e:
        print(e)
        return 8


def cmd_asm(args):
    from pathlib import Path
    src = Path(args[0]).read_text(encoding="utf-8")
    try:
        rc, output, prog = m("hlasm").run_source(src)
    except m("hlasm").Abend as e:
        print(f"ABEND {e.code}: {e}")
        print(m("abend").explain(e.code))
        return 12
    print("\n".join(f"+{o}" for o in output))
    print(prog.regs_dump())
    print(f"RC={rc}")
    return 0


def cmd_ims(args):
    if not args:
        print(m("ims").command("/DIS TRAN ALL"))
        return 0
    if args[0] == "suspended":
        print(m("ims").suspended(args[1]))
        return 0
    if args[0] == "fix-balance":
        print(m("ims").fix_balance(args[1], args[2]))
        return 0
    if args[0] == "dli":
        pcb = m("ims").PCB(args[1].upper())
        for call in args[2:]:
            func, _, ssas = call.partition(" ")
            data = None
            parts = ssas.split()
            if func.upper() in ("ISRT", "REPL") and "DATA=" in ssas:
                ssas, _, data = ssas.partition("DATA=")
                parts = ssas.split()
            res = pcb.call(func, *parts, data=data)
            print(f"{func:<5} {' '.join(parts):<50} STATUS '{pcb.status}' SEG {pcb.segname:<8} {res!r}")
        pcb.commit()
        return 0
    try:
        print(m("ims").command(" ".join(args)))
        return 0
    except m("ims").ImsError as e:
        print(e)
        return 8


def cmd_db2(args):
    print(m("db2").spufi(" ".join(args)))
    return 0


def cmd_layout(args):
    name = args[0].upper().replace(".CPY", "")
    print(m("copybook").layout(m("copybook").load(state.REPO / "cobol/copybooks" / f"{name}.cpy")))
    return 0


def cmd_cics(args):
    try:
        print(m("cics").cemt(" ".join(args)))
        return 0
    except m("cics").CicsError as e:
        print(e)
        return 8


def _opt(args, name, default=None):
    if name in args:
        i = args.index(name)
        v = args[i + 1]
        del args[i:i + 2]
        return v
    return default


def cmd_zcee(args):
    sub = args[0] if args else "status"
    if sub == "run":
        m("zosconnect").run_foreground()
        return 0
    if sub == "start":
        ok, msg = m("zosconnect").start()
        print(msg)
        return 0 if ok else 8
    if sub == "stop":
        print(m("zosconnect").stop())
        return 0
    if sub == "status":
        up = m("zosconnect").is_running()
        cfg = m("zosconnect").load_config()
        print(f"ZCSRV1 {'RUNNING' if up else 'STOPPED'}  http://{cfg['host']}:{cfg['http']}"
              + (f"  https://{cfg['host']}:{cfg['https']}" if cfg["https"] else "")
              + f"  installed level {m('smpe').product_version().get('version', '-') if have('smpe') else '3.0.0 (base)'}")
        return 0 if up else 4
    if sub == "log":
        n = int(_opt(args, "-n", 25))
        f = state.sub("zcee", "logs") / "messages.log"
        print("\n".join(f.read_text(encoding="utf-8").splitlines()[-n:]) if f.exists() else "(no log yet)")
        return 0
    if sub == "call":
        a = list(args[1:])
        user = _opt(a, "--user", "APIUSER")
        pw = _opt(a, "--password", "LAB2026")
        https = "--https" in a
        verbose = "-v" in a
        a = [x for x in a if x not in ("--https", "-v")]
        method, path = a[0].upper(), a[1]
        body = json.loads(a[2]) if len(a) > 2 else None
        try:
            st, resp, hdrs = m("zosconnect").call(method, path, body, user=None if user == "-" else user, password=pw, https=https)
        except OSError as e:
            print(f"connection failed: {e} (is ZCSRV1 running? python -m zlab zcee start)")
            return 8
        print(f"HTTP {st}")
        if verbose:
            for k in ("X-ZCON-System", "Content-Type"):
                if k in hdrs:
                    print(f"{k}: {hdrs[k]}")
        out(resp)
        return 0 if st < 400 else 4
    if sub == "apireq":
        cfg = m("zosconnect").load_config()
        try:
            st, body = m("zosconnect").api_requester(cfg, args[1], args[2])
        except m("zosconnect").ApiError as e:
            print(e)
            return 8
        print(f"API requester {args[1]} -> HTTP {st}")
        out(body)
        return 0
    print(HELP)
    return 12


def cmd_tls(args):
    ok, msg = m("zosconnect").tls_gen()
    print(msg)
    return 0 if ok else 8


def cmd_tcpip(args):
    print(m("drills").tcpip_netstat())
    return 0


def cmd_smpe(args):
    rc, lines = m("smpe").run_commands(" ".join(args))
    print("\n".join(lines))
    return rc


def cmd_change(args):
    f, problems = m("deploy").validate_change(args[1])
    if problems:
        print(f"CHANGE {f.get('id', '?')} NOT VALID:")
        print("\n".join(f"  - {p}" for p in problems))
        return 8
    print(f"CHANGE {f['id']} VALID: {f['title']} | risk {f['risk']} | {f['status']} | window {f['window']}")
    return 0


def cmd_deploy(args):
    if not args or args[0] == "status":
        print(m("deploy").status())
        return 0
    a = list(args)
    ch = _opt(a, "--change")
    rc, lines = m("deploy").deploy(a[0], ch)
    print("\n".join(lines))
    return rc


def cmd_omegamon(args):
    return m("omegamon").main(args)


def cmd_sa(args):
    sub = args[0] if args else "status"
    if sub == "status":
        print(m("sysauto").status())
    elif sub == "start":
        print(m("sysauto").start(args[1] if len(args) > 1 else "ALL"))
    elif sub == "stop":
        print(m("sysauto").stop(args[1] if len(args) > 1 else "ALL"))
    elif sub == "recover":
        print(m("sysauto").recover())
    elif sub == "reset":
        print(m("sysauto").reset(args[1]))
    return 0


def cmd_sysplex(args):
    print(m("sysplex").command(" ".join(args) if args else "D XCF,SYSPLEX"))
    return 0


def cmd_mq(args):
    if args and args[0] == "consume":
        a = list(args[1:])
        fail = _opt(a, "--fail-on", "")
        lines = m("mq").consume(fail_on=fail)
        print("\n".join(lines) or "no messages")
        print(f"depth now {m("mq").depth('BANK.TRANSFER.EVENTS')}")
        return 0
    try:
        print(m("mq").mqsc(" ".join(args)))
        return 0
    except m("mq").MQError as e:
        print(e)
        return 8


def cmd_syslog(args):
    a = list(args)
    g = _opt(a, "--grep", "")
    n = int(_opt(a, "-n", 30))
    print("\n".join(state.tail_syslog(n, g)))
    return 0


def cmd_abend(args):
    print(m("abend").explain(args[0]))
    return 0


def cmd_drill(args):
    if not args:
        args = ["list"]
    try:
        print(m("drills").run(args[0], args[1] if len(args) > 1 else None))
    except RuntimeError as e:
        print(e)
        return 8
    return 0


def cmd_zos(args):
    if args and args[0] == "parmlib":
        a = args[1:] + [None, None, None]
        print(m("zos").parmlib(a[0] or "list", a[1], a[2]))
        return 0
    if args and args[0] == "ipl":
        print(m("zos").ipl())
        return 0
    print(m("zos").command(" ".join(args) if args else "D A,L"))
    return 0


def cmd_perf(args):
    p = m("perf")
    a = list(args) or ["status"]
    sub = a.pop(0)
    if sub in ("enable", "disable"):
        print(p.set_enabled(sub == "enable"))
    elif sub == "status":
        print(f"performance model {'ON' if p.enabled() else 'OFF'}; model file perf/model.json")
    elif sub == "run":
        print(p.run(_opt(a, "--rate"), _opt(a, "--seconds")))
    elif sub == "report":
        mins = _opt(a, "--minutes")
        print(p.report(float(mins) if mins else None))
    elif sub == "cpu":
        print(p.cpu_report(float(_opt(a, "--minutes", 1))))
    elif sub == "capacity":
        mins = _opt(a, "--minutes")
        print(p.capacity(float(_opt(a, "--growth", 0)), float(mins) if mins else None))
    elif sub == "batch":
        print(p.batch_report())
    elif sub == "wlm":
        print(p.wlm_report())
    else:
        print(HELP)
        return 12
    return 0


def cmd_smf(args):
    s = m("smf")
    if not args or args[0] == "list":
        print(s.summary())
        return 0
    a = list(args[1:])
    n = int(_opt(a, "-n", 5))
    for r in s.read(int(a[0]))[-n:]:
        print(json.dumps(r))
    return 0


def cmd_demo(args):
    def show(title, method, path, body=None, **kw):
        st, resp, h = m("zosconnect").call(method, path, body, **kw)
        print(f"\n--- {title}\n{method} {path}{' ' + json.dumps(body) if body else ''}\nHTTP {st}  (served by {h.get('X-ZCON-System', '-')})")
        out(resp)
    ok, msg = m("zosconnect").start()
    print(msg)
    if not ok:
        return 8
    show("1. IMS: one account (ACCTINQ, COBOL)", "GET", "/banking/v1/accounts/1000000001?customerNumber=00000001")
    show("2. IMS: a customer's accounts (CUSTLST, GU + GNP loop)", "GET", "/banking/v1/customers/00000001/accounts")
    show("3. CICS: transfer $25.00 (ACCTUPD; IMS + DB2 + MQ)", "POST", "/banking/v1/transfers",
         {"fromAccount": "1000000002", "toAccount": "1000000001", "amount": 25.00})
    show("4. A business error: no such account. Note the HTTP code at this service level!", "GET",
         "/banking/v1/accounts/1999999999?customerNumber=00000001")
    show("5. Security: a user without the EJBROLE", "GET", "/banking/v1/accounts/1000000001?customerNumber=00000001",
         user="NOROLE")
    print("\n--- 6. DB2 audit trail (SPUFI)")
    print(m("db2").spufi("SELECT FROM_ACCT, TO_ACCT, AMOUNT, RETURN_CODE, MESSAGE FROM BANK.TRANSFER_AUDIT"))
    print("\n--- 7. MQ event queue")
    print(m("mq").mqsc("DISPLAY QLOCAL(BANK.TRANSFER.EVENTS)"))
    print("\n--- 8. API requester (mainframe -> outside API)")
    print(m("zosconnect").api_requester(m("zosconnect").load_config(), "fxrates", "USD"))
    print("\n--- 9. Omegamon")
    a, f = m("omegamon").evaluate()
    print(m("omegamon").dashboard(a, f))
    print("\nStep 4 returned HTTP 200 for a missing account. That is APAR PH90002; Day 4 fixes it with SMP/E.")
    return 0


COMMANDS = {
    "init": cmd_init, "reset": cmd_reset, "status": cmd_status, "ds": cmd_ds, "jcl": cmd_jcl, "spool": cmd_spool,
    "racf": cmd_racf, "asm": cmd_asm, "ims": cmd_ims, "db2": cmd_db2, "layout": cmd_layout, "cics": cmd_cics,
    "zcee": cmd_zcee, "tls": cmd_tls, "tcpip": cmd_tcpip, "smpe": cmd_smpe, "change": cmd_change,
    "deploy": cmd_deploy, "omegamon": cmd_omegamon, "sa": cmd_sa, "sysplex": cmd_sysplex, "mq": cmd_mq,
    "syslog": cmd_syslog, "abend": cmd_abend, "drill": cmd_drill, "demo": cmd_demo,
    "zos": cmd_zos, "perf": cmd_perf, "smf": cmd_smf,
}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("help", "-h", "--help"):
        print(HELP)
        return 0
    cmd = COMMANDS.get(argv[0])
    if not cmd:
        print(f"unknown command {argv[0]}\n")
        print(HELP)
        return 12
    try:
        return cmd(argv[1:]) or 0
    except NotYet as e:
        print(e)
        return 12
    except Exception as e:
        # the lab's own error types (DatasetError, ImsError, SmpeError, MQError, ...) print like z/OS messages
        if type(e).__module__.startswith("zlab.") and type(e).__name__.endswith(("Error", "Abend")):
            print(e)
            return 8
        raise
