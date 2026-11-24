"""Day 6: z/OS architecture (PARMLIB, IPL, APF, LINKLIST, SMF, address spaces) and performance (WLM, bottlenecks, capacity)."""
import unittest

from tests.helpers import LabTest
from zlab import datasets, drills, ims, jcl, perf, smf, zos, zosconnect
from zlab.state import REPO

ACCT = "/banking/v1/accounts/1000000002?customerNumber=00000001"


class Architecture(LabTest):
    def test_parmlib_and_ipl(self):
        self.assertIn("PROG00", datasets.members("SYS1.PARMLIB"))
        self.assertIn("OK", zos.parmlib("check"))
        self.assertTrue(zos.apf_ok("ZLAB.SBAQLIB"))
        self.assertIn("ZLAB.SDFSRESL", zos.st()["lnklst"])
        self.assertIn("IEASYS LIST = (00)", zos.command("D IPLINFO"))
        self.assertEqual(zos.st()["ssn"], ["JES2", "DSNA", "QM01", "IMSA"])

    def test_setprog_is_lost_at_ipl_unless_in_progxx(self):
        zos.command("SETPROG APF,ADD,DSNAME=ZLAB.LOADLIB,SMS")
        self.assertTrue(zos.apf_ok("ZLAB.LOADLIB"))
        out = zos.ipl(start_stcs=False)
        self.assertIn("ARE GONE: ZLAB.LOADLIB", out)
        self.assertFalse(zos.apf_ok("ZLAB.LOADLIB"))
        zos.parmlib("add", "PROG00", "APF ADD DSNAME(ZLAB.LOADLIB) SMS")
        zos.ipl(start_stcs=False)
        self.assertTrue(zos.apf_ok("ZLAB.LOADLIB"))
        zos.parmlib("del", "PROG00", "ZLAB.LOADLIB")
        zos.ipl(start_stcs=False)

    def test_parmlib_syntax_and_catalog_checks(self):
        zos.parmlib("add", "PROG00", "APF ADD DSN(ZLAB.BAD) SMS")
        zos.parmlib("add", "PROG00", "APF ADD DSNAME(ZLAB.NOT.CATALOGED) SMS")
        errs = zos.check_member("PROG00")
        self.assertTrue(any("SYNTAX ERROR" in e for e in errs))
        self.assertTrue(any("NOT CATALOGED" in e for e in errs))
        zos.parmlib("del", "PROG00", "ZLAB.BAD")
        zos.parmlib("del", "PROG00", "ZLAB.NOT.CATALOGED")
        self.assertEqual(zos.check_member("PROG00"), [])

    def test_smf_types_from_smfprm(self):
        self.assertEqual(zos.parse_types("30,70:72,123"), [30, 70, 71, 72, 123])
        self.assertTrue(smf.recording(123))
        jcl.submit((REPO / "jcl/ALLOCDS.jcl").read_text())
        jobs = [r for r in smf.read(30) if r["record"] == "JOB" and r["jobname"] == "ALLOCDS"]
        self.assertEqual(jobs[-1]["steps"], 5)
        zos.parmlib("del", "SMFPRM00", "SYS(TYPE")
        zos.parmlib("add", "SMFPRM00", "SYS(TYPE(30),INTERVAL(001500))")
        zos.ipl(start_stcs=False)
        self.assertFalse(smf.recording(123))                 # no TYPE(123): no z/OS Connect data at all
        self.assertFalse(smf.write(123, {"op": "x"}))

    def test_address_spaces_and_wlm(self):
        names = [r[0] for r in zos.address_spaces()]
        for n in ("*MASTER*", "JES2", "IMSA", "IMSAMPP1", "DSNADBM1", "CICSA", "QM01MSTR", "BBGZANGL"):
            self.assertIn(n, names)
        self.assertEqual(zos.classify("ZCON", "anything"), "ONLINE_API")
        self.assertEqual(zos.classify("JES", "INTCALC"), "BATCH")
        self.assertEqual(zos.classify("STC", "SOMETASK"), "STCHIGH")    # the over-broad rule drill 11 is about
        zos.start_job("TESTJOB", "STC", 0.1)
        self.assertIn("IWM063I", zos.command("RESET TESTJOB,SRVCLASS=DISCRETN"))
        self.assertEqual(zos.running_jobs()["TESTJOB"]["srvclass"], "DISCRETN")
        self.assertIn("CANCEL COMMAND ACCEPTED", zos.command("C TESTJOB"))


class Apf(LabTest):
    start_server = True

    def test_angel_needs_apf(self):
        self.assertEqual(zosconnect.call("GET", ACCT)[0], 200)
        zos.parmlib("del", "PROG00", "ZLAB.SBAQLIB")
        zos.ipl()                                             # restarts ZCSRV1 via COMMND00
        st, body, _ = zosconnect.call("GET", ACCT)
        self.assertEqual(st, 500)
        self.assertIn("BAQR0410E", body["errorMessage"])
        zos.command("SETPROG APF,ADD,DSNAME=ZLAB.SBAQLIB,SMS")
        self.assertEqual(zosconnect.call("GET", ACCT)[0], 500)   # authorized services are checked at server start
        zosconnect.stop()
        zosconnect.start()
        self.assertEqual(zosconnect.call("GET", ACCT)[0], 200)
        zos.parmlib("add", "PROG00", "APF ADD DSNAME(ZLAB.SBAQLIB) SMS")


class Performance(LabTest):
    start_server = True

    def measure(self, seconds=4):
        import time
        t0 = time.time()
        perf.run(seconds=seconds)
        return perf.analyse(since=t0)

    def test_regions_are_the_bottleneck(self):
        perf.set_enabled(True)
        try:
            ims.command("/STO REGION 2")
            one = self.measure()
            self.assertGreater(one["all"]["pi"], 1.0)
            self.assertGreater(one["all"]["wait"], 0.4 * one["all"]["avg"])
            self.assertIn("WAITING", perf.verdict(one))
            self.assertIn("ADD REGIONS", perf.capacity())
            ims.command("/STA REGION 2")
            two = self.measure()
            self.assertLess(two["all"]["pi"], 1.0)
            self.assertLess(two["all"]["p90"], 0.6 * one["all"]["p90"])
            self.assertIn("meeting its goal", perf.verdict(two))
        finally:
            ims.command("/STA REGION 2")
            perf.set_enabled(False)

    def test_cpu_contention_and_wlm_reset(self):
        perf.set_enabled(True)
        try:
            zos.start_job("HOGSTC", "STC", cpu_util=0.8)
            bad = self.measure()
            self.assertIn("starved of CPU", perf.verdict(bad))
            self.assertGreater(perf.cpu_by_address_space(0.2).get("HOGSTC", 0), 70)
            zos.command("RESET HOGSTC,SRVCLASS=DISCRETN")
            good = self.measure()
            self.assertLess(good["all"]["exec"], 0.5 * bad["all"]["exec"])
            self.assertLess(good["all"]["pi"], 1.0)
        finally:
            zos.command("C HOGSTC")
            perf.set_enabled(False)

    def test_reports_render(self):
        perf.run(seconds=1)
        self.assertIn("WORKLOAD ACTIVITY", perf.report(1))
        self.assertIn("CPU ACTIVITY", perf.cpu_report(1))
        self.assertIn("ONLINE_API", perf.wlm_report())
        self.assertIn("JOBNAME", perf.batch_report())


class Day6Drills(LabTest):
    start_server = True

    def drill(self, n, fix):
        drills.run("start", n)
        ok, detail = drills.DRILLS[n]["check"]()
        self.assertFalse(ok, f"drill {n} should be broken: {detail}")
        fix()
        ok, detail = drills.DRILLS[n]["check"]()
        self.assertTrue(ok, f"drill {n} not resolved: {detail}")

    def test_9_regions(self):
        self.drill(9, lambda: ims.command("/STA REGION 2"))

    def test_10_apf(self):
        def fix():
            zos.command("SETPROG APF,ADD,DSNAME=ZLAB.SBAQLIB,SMS")
            zos.parmlib("add", "PROG00", "APF ADD DSNAME(ZLAB.SBAQLIB) SMS")
            zosconnect.stop()
            zosconnect.start()
        self.drill(10, fix)

    def test_11_cpu(self):
        self.drill(11, lambda: zos.command("RESET ZLABLOOP,SRVCLASS=DISCRETN"))
        zos.command("C ZLABLOOP")
        perf.set_enabled(False)


if __name__ == "__main__":
    unittest.main()
