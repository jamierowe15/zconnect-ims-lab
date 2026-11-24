"""Day 5: Omegamon situations, System Automation, Parallel Sysplex, and all eight on-call drills."""
import json
import os
import signal
import subprocess
import time
import unittest

from tests.helpers import LabTest
from zlab import cics, drills, ims, mq, omegamon, racf, smpe, state, sysauto, sysplex, zosconnect


def fired():
    return {f["name"] for f in omegamon.evaluate()[1]}


class Monitoring(LabTest):
    start_server = True

    def test_quiet_then_alerts(self):
        zosconnect.call("GET", "/banking/v1/accounts/1000000001?customerNumber=00000001")
        self.assertEqual(fired(), set())
        ims.command("/STO TRAN ACCTINQ")
        cics.cemt("CEMT S PROG(ACCTUPD) DISABLED")
        self.assertTrue({"IMS_Tran_Stopped", "CICS_Program_Disabled"} <= fired())
        ims.command("/STA TRAN ACCTINQ")
        cics.cemt("CEMT S PROG(ACCTUPD) ENABLED")
        self.assertEqual(fired(), set())
        log = (state.home() / "omegamon" / "alerts.log").read_text()
        self.assertIn("OPEN  CRITICAL IMS_Tran_Stopped", log)
        self.assertIn("CLOSE          IMS_Tran_Stopped", log)


class Automation(LabTest):
    def test_stop_and_start_in_dependency_order(self):
        out = sysauto.stop("IMS")                                   # takes CICS and ZCEE down first
        self.assertLess(out.index("ZCEE"), out.index("STOPPED IMS"))
        self.assertEqual(sysauto.observe("CICS"), "DOWN")
        out = sysauto.start("ZCEE")                                 # brings up IMS, CICS first
        self.assertLess(out.index("IMS"), out.index("STARTED ZCEE"))
        self.assertEqual(sysauto.observe("ZCEE"), "UP")
        zosconnect.stop()

    def test_restart_limit_then_broken(self):
        sysauto.start("ALL")
        zosconnect.stop()
        out = sysauto.recover()
        self.assertIn("ZCEE WAS DOWN - RESTART 1/3", out)
        self.assertEqual(sysauto.observe("ZCEE"), "UP")
        s = state.load("sa/state.json", {})
        s["resources"]["ZCEE"]["restarts"] = [time.time()] * 3
        state.save("sa/state.json", s)
        zosconnect.stop()
        self.assertIn("BROKEN", sysauto.recover())
        self.assertIn("IS BROKEN", sysauto.recover())
        sysauto.reset("ZCEE")
        self.assertIn("RESTART 1/3", sysauto.recover())
        zosconnect.stop()


class Sysplex(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.old = os.environ.get("ZLAB_HOME")
        os.environ["ZLAB_HOME"] = tempfile.mkdtemp()
        sysplex.install()

    def tearDown(self):
        os.environ["ZLAB_HOME"] = self.old or ""
        if not self.old:
            os.environ.pop("ZLAB_HOME")

    def test_routing_failover_rebuild(self):
        seen = {sysplex.route() for _ in range(10)}
        self.assertEqual(seen, {"SYSA", "SYSB"})
        sysplex.command("V XCF,SYSB,OFFLINE")
        self.assertEqual({sysplex.route() for _ in range(10)}, {"SYSA"})
        self.assertIn("REJECTED", sysplex.command("V XCF,SYSA,OFFLINE"))   # never the last system
        sysplex.command("CF CF01,FAIL")
        self.assertTrue(sysplex.healthy()["lost_structures"])
        sysplex.command("SETXCF START,REBUILD,STRNAME=*,LOCATION=OTHER")
        self.assertEqual(sysplex.healthy()["lost_structures"], [])
        sysplex.command("IPL SYSB")
        self.assertEqual(len(sysplex.healthy()["active_systems"]), 2)


class Drills(LabTest):
    """Each drill: inject -> check says NOT fixed -> apply the runbook fix -> check says RESOLVED."""
    start_server = True

    def drill(self, n, fix):
        drills.run("start", n)
        ok, detail = drills.DRILLS[n]["check"]()
        self.assertFalse(ok, f"drill {n} should be broken after inject: {detail}")
        fix()
        ok, detail = drills.DRILLS[n]["check"]()
        self.assertTrue(ok, f"drill {n} not resolved: {detail}")

    def test_1_racf(self):
        def fix():
            racf.run(f"PERMIT {zosconnect.PROFILE} CLASS(EJBROLE) ID(ZCINVOKE) ACCESS(READ)")
            racf.run("SETROPTS RACLIST(EJBROLE) REFRESH")
        self.drill(1, fix)

    def test_2_ims_s0c7(self):
        def fix():
            ims.fix_balance("1000000005", 880.10)
            ims.command("/STA TRAN ACCTINQ")
        self.drill(2, fix)

    def test_3_cics(self):
        self.drill(3, lambda: cics.cemt("CEMT S PROG(ACCTUPD) ENABLED"))

    def test_4_port_in_use(self):
        def fix():
            ok, msg = zosconnect.start()
            self.assertFalse(ok)
            self.assertIn("CWWKO0221E", msg)
            b = state.load(drills.BLOCKER, {})
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(b["pid"]), "/F"], capture_output=True)
            else:
                os.kill(b["pid"], signal.SIGTERM)
            time.sleep(1)
            self.assertTrue(zosconnect.start()[0])
        self.drill(4, fix)

    def test_5_pe_ptf(self):
        def fix():
            smpe.run_commands("SET BDY(GLOBAL). RECEIVE HOLDDATA.\nSET BDY(ZLABT). RESTORE SELECT(UI90004).")
            zosconnect.stop()
            zosconnect.start()
        self.drill(5, fix)

    def test_6_mq(self):
        def fix():
            mq.mqsc("ALTER QLOCAL(BANK.TRANSFER.EVENTS) PUT(ENABLED)")
            mq.consume()
        self.drill(6, fix)

    def test_7_sysplex(self):
        def fix():
            st, _, h = zosconnect.call("GET", "/banking/v1/accounts/1000000002?customerNumber=00000001")
            self.assertEqual((st, h.get("X-ZCON-System")), (200, "SYSA"))      # still serving from SYSA
            sysplex.command("SETXCF START,REBUILD,STRNAME=*,LOCATION=OTHER")
            sysplex.command("IPL SYSB")
        self.drill(7, fix)

    def test_8_sa_broken(self):
        from zlab import deploy

        def fix():
            self.assertIn("BROKEN", sysauto.status())
            deploy.deploy("DEV")
            sysauto.reset("ZCEE")
            sysauto.recover()
        self.drill(8, fix)


if __name__ == "__main__":
    unittest.main()
