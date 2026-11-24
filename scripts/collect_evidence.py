"""Run the lab end to end on a fresh simulated system and save the output to evidence/.

  python scripts/collect_evidence.py          all days built so far
  python scripts/collect_evidence.py --day 3  one day

The files are plain text so they read well on GitHub and in an interview.
"""
import contextlib
import io
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
EVID = ROOT / "evidence"
ACCT = "/banking/v1/accounts/1000000001?customerNumber=00000001"


def day_built():
    import re
    f = ROOT / ".zlab-lab"
    m = re.search(r"day=(\d+)", f.read_text()) if f.exists() else None
    return int(m.group(1)) if m else 6


def z(*argv):
    from zlab import cli
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            rc = cli.main(list(argv))
        except SystemExit as e:
            rc = e.code
    return rc, buf.getvalue()


class Report:
    def __init__(self, name, title):
        self.path = EVID / name
        self.lines = [f"# {title}", f"# generated {time.strftime('%Y-%m-%d %H:%M:%S')} on {platform.system()} "
                      f"Python {platform.python_version()}; COBOL: {cobol()}",
                      "# (evidence runs use ports 29080/29443 so they never clash with a lab server you have running)", ""]

    def run(self, *argv):
        rc, out = z(*argv)
        shown = " ".join(f'"{a}"' if " " in a else a for a in argv)
        self.lines += [f"$ python -m zlab {shown}", out.rstrip(), f"[rc={rc}]", ""]
        return rc, out

    def note(self, text):
        self.lines += [f"## {text}", ""]

    def save(self):
        EVID.mkdir(exist_ok=True)
        self.path.write_text("\n".join(self.lines) + "\n", encoding="utf-8")
        print(f"wrote {self.path.relative_to(ROOT)}")


def cobol():
    c = shutil.which("cobc")
    if not c:
        return "Python twins (GnuCOBOL not installed)"
    return subprocess.run([c, "--version"], capture_output=True, text=True).stdout.splitlines()[0]


def day1():
    r = Report("day1-zos-foundations.txt", "Day 1: data sets, JCL, RACF, ABENDs, Assembler")
    r.run("jcl", "submit", "jcl/ALLOCDS.jcl")
    r.run("ds", "list", "ZLAB")
    r.run("racf", "LISTUSER APIUSER")
    r.run("racf", "RLIST EJBROLE BBGZDFLT.zos.connect.access.roles.zosConnectAccess")
    r.run("jcl", "submit", "jcl/ASMRUN.jcl")
    r.run("abend", "S0C7")
    r.save()


def day2():
    r = Report("day2-ims-cobol-db2.txt", "Day 2: IMS DB/TM, COBOL, batch, DB2")
    r.run("ims", "dli", "ACCTPSB", "GU CUSTOMER(CUSTNO=00000001)", "GNP ACCOUNT", "GNP ACCOUNT", "GNP ACCOUNT")
    r.run("ims", "dli", "INQPSB", "GHU ACCOUNT(ACCTNO=1000000001)", "REPL DATA=x")
    r.run("ims", "/DIS TRAN ALL")
    r.run("jcl", "submit", "jcl/INTCALC.jcl")
    r.run("ds", "print", "ZLAB.INTEREST.MONTHLY")
    r.run("layout", "ACCTSEG")
    r.run("db2", "SELECT * FROM BANK.NOPE")
    r.save()


def day3():
    r = Report("day3-zos-connect.txt", "Day 3: z/OS Connect, CICS, MQ, TCP/IP")
    r.run("zcee", "start")
    r.run("zcee", "call", "GET", ACCT, "-v")
    r.run("zcee", "call", "GET", "/banking/v1/customers/00000001/accounts")
    r.run("zcee", "call", "POST", "/banking/v1/transfers", '{"fromAccount":"1000000002","toAccount":"1000000001","amount":25}')
    r.note("business error at the base level: still HTTP 200 (APAR PH90002, fixed on Day 4)")
    r.run("zcee", "call", "GET", "/banking/v1/accounts/1999999999?customerNumber=00000001")
    r.run("zcee", "call", "GET", ACCT, "--user", "NOROLE")
    r.run("zcee", "call", "GET", ACCT, "--https")
    r.run("db2", "SELECT FROM_ACCT, TO_ACCT, AMOUNT, MESSAGE, API_USER FROM BANK.TRANSFER_AUDIT")
    r.run("mq", "DISPLAY QLOCAL(BANK.*)")
    r.run("zcee", "apireq", "fxrates", "USD")
    r.run("zcee", "stop")
    r.save()


def day4():
    r = Report("day4-smpe-change.txt", "Day 4: SMP/E maintenance, change control, promotion")
    r.run("zcee", "start")
    r.run("jcl", "submit", "jcl/SMPPTF.jcl")
    r.run("zcee", "call", "GET", "/zosConnect/info")
    r.run("zcee", "stop")
    r.run("zcee", "start")
    r.note("after the PTF and restart: not found is now 404")
    r.run("zcee", "call", "GET", "/banking/v1/accounts/1999999999?customerNumber=00000001")
    r.run("zcee", "call", "GET", "/zosConnect/health")
    r.run("change", "validate", "change/CHG0001-zcee-ptf-ui90003.md")
    r.run("deploy", "QAT")
    r.run("deploy", "PROD")
    r.run("deploy", "PROD", "--change", "change/CHG0001-zcee-ptf-ui90003.md")
    r.run("deploy", "status")
    r.run("jcl", "submit", "jcl/SMPACC.jcl")
    r.run("zcee", "stop")
    r.save()


def day5():
    from zlab import cics, ims, mq, racf, smpe, sysauto, sysplex, zosconnect, deploy, drills, state
    fixes = {
        1: lambda: (racf.run(f"PERMIT {zosconnect.PROFILE} CLASS(EJBROLE) ID(ZCINVOKE) ACCESS(READ)"),
                    racf.run("SETROPTS RACLIST(EJBROLE) REFRESH")),
        2: lambda: (ims.fix_balance("1000000005", 880.10), ims.command("/STA TRAN ACCTINQ")),
        3: lambda: cics.cemt("CEMT S PROG(ACCTUPD) ENABLED"),
        4: lambda: (_kill(state.load(drills.BLOCKER, {})["pid"]), time.sleep(1), zosconnect.start()),
        5: lambda: (smpe.run_commands("SET BDY(GLOBAL). RECEIVE HOLDDATA.\nSET BDY(ZLABT). RESTORE SELECT(UI90004)."),
                    zosconnect.stop(), zosconnect.start()),
        6: lambda: (mq.mqsc("ALTER QLOCAL(BANK.TRANSFER.EVENTS) PUT(ENABLED)"), mq.consume()),
        7: lambda: (sysplex.command("SETXCF START,REBUILD,STRNAME=*,LOCATION=OTHER"), sysplex.command("IPL SYSB")),
        8: lambda: (deploy.deploy("DEV"), sysauto.reset("ZCEE"), sysauto.recover()),
    }
    r = Report("day5-operations.txt", "Day 5: Omegamon, System Automation, Sysplex, on-call drills (automated run)")
    r.run("zcee", "start")
    r.run("omegamon")
    r.run("sa", "status")
    r.run("sysplex", "D XCF,STR")
    for n in range(1, 9):
        r.note(f"drill {n}: {drills.DRILLS[n]['title']}")
        r.run("drill", "start", str(n))
        r.run("omegamon")
        r.run("drill", "check", str(n))
        fixes[n]()
        r.run("drill", "check", str(n))
    r.run("omegamon")
    r.run("zcee", "stop")
    r.save()


def day6():
    from zlab import ims, perf, zos, zosconnect
    r = Report("day6-zos-architecture-performance.txt", "Day 6: z/OS architecture and performance analysis")
    r.run("zos", "D A,L")
    r.run("zos", "D PROG,APF")
    r.run("zos", "D SMF")
    r.run("zos", "parmlib", "check")
    r.run("zcee", "start")
    r.run("perf", "enable")
    r.note("baseline: 2 IMS regions")
    r.run("perf", "run")
    r.run("perf", "report")
    r.note("experiment: stop one region -> queueing (WAIT) dominates")
    r.run("ims", "/STO REGION 2")
    r.run("perf", "run")
    r.run("perf", "report")
    r.run("perf", "capacity", "--growth", "50")
    r.run("ims", "/STA REGION 2")
    r.note("experiment: a CPU hog misclassified into STCHIGH -> execution (EXEC) slows")
    zos.start_job("ZLABLOOP", "STC", cpu_util=0.85)
    r.run("perf", "run")
    r.run("perf", "report")
    r.run("perf", "cpu", "--minutes", "0.1")
    r.run("zos", "RESET ZLABLOOP,SRVCLASS=DISCRETN")
    r.run("perf", "run")
    r.run("perf", "report")
    r.run("zos", "C ZLABLOOP")
    r.note("APF: dynamic SETPROG is lost at IPL unless PROG00 has it")
    r.run("zos", "parmlib", "del", "PROG00", "ZLAB.SBAQLIB")
    r.run("zos", "ipl")
    r.run("zcee", "call", "GET", ACCT)
    r.run("zos", "SETPROG APF,ADD,DSNAME=ZLAB.SBAQLIB,SMS")
    r.run("zos", "parmlib", "add", "PROG00", "APF ADD DSNAME(ZLAB.SBAQLIB) SMS")
    r.run("zos", "P ZCSRV1")
    r.run("zos", "S ZCSRV1")
    r.run("zcee", "call", "GET", ACCT)
    r.run("perf", "batch")
    r.run("perf", "disable")
    r.run("zcee", "stop")
    r.save()


def _kill(pid):
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
    else:
        import signal
        os.kill(pid, signal.SIGTERM)


def main():
    days = [int(sys.argv[sys.argv.index("--day") + 1])] if "--day" in sys.argv else list(range(1, day_built() + 1))
    home = tempfile.mkdtemp(prefix="zlab-evidence-")
    os.environ["ZLAB_HOME"] = home
    os.environ["ZLAB_AUTOMATED"] = "1"
    os.environ.setdefault("ZLAB_PORT_BASE", "29000")
    os.chdir(ROOT)
    try:
        rc, out = z("init")
        (EVID).mkdir(exist_ok=True)
        (EVID / "init.txt").write_text(out, encoding="utf-8")
        for d in days:
            if d > 1:
                z("init")                    # each day's evidence starts from a clean system
            {1: day1, 2: day2, 3: day3, 4: day4, 5: day5, 6: day6}[d]()
        p = subprocess.run([sys.executable, "scripts/check_requirements.py"], capture_output=True, text=True)
        (EVID / "requirements.txt").write_text(p.stdout, encoding="utf-8")
        print("wrote evidence/requirements.txt")
    finally:
        try:
            from zlab import zosconnect
            zosconnect.stop()
        except ImportError:
            pass
        shutil.rmtree(home, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
