"""Day 4: SMP/E install and maintenance, restart after HOLD, change control and promotion."""
import unittest

from tests.helpers import LabTest
from zlab import deploy, jcl, smpe, zosconnect
from zlab.state import REPO

CHG = str(REPO / "change" / "CHG0001-zcee-ptf-ui90003.md")


def smp(text):
    return smpe.run_commands(text)


class SmpeRules(LabTest):
    def test_base_installed_by_init(self):
        c = smpe.csi()
        self.assertIn("HZCL300", c["target"]["sysmods"])
        self.assertIn("HZCL300", c["dlib"]["sysmods"])
        self.assertEqual(smpe.product_version()["version"], "3.0.0")

    def test_requisites_holds_restore_accept(self):
        smp("SET BDY(GLOBAL). RECEIVE.")
        rc, out = smp("SET BDY(ZLABT). APPLY SELECT(UI90002).")
        self.assertEqual(rc, 8)
        self.assertTrue(any("REQUISITE" in l for l in out))
        rc, out = smp("SET BDY(ZLABT). APPLY CHECK SELECT(UI90002) GROUPEXTEND.")
        self.assertEqual(rc, 0)
        self.assertNotIn("UI90001", smpe.csi()["target"]["sysmods"])        # CHECK changes nothing
        rc, out = smp("SET BDY(ZLABT). APPLY SELECT(UI90003) GROUPEXTEND.")
        self.assertEqual(rc, 8)                                               # SYSTEM HOLD stops UI90003
        self.assertTrue(any("SYSTEM HOLD" in l for l in out))
        self.assertIn("UI90002", smpe.csi()["target"]["sysmods"])
        rc, _ = smp("SET BDY(ZLABT). APPLY SELECT(UI90003) BYPASS(HOLDSYSTEM).")
        self.assertEqual(rc, 4)
        self.assertEqual(smpe.product_config()["max_payload_kb"], 256)
        rc, out = smp("SET BDY(ZLABT). RESTORE SELECT(UI90002).")
        self.assertEqual(rc, 8)                                               # UI90003 needs it
        rc, _ = smp("SET BDY(ZLABD). ACCEPT SELECT(UI90001).")
        self.assertEqual(rc, 0)
        rc, _ = smp("SET BDY(ZLABT). RESTORE SELECT(UI90002 UI90003).")
        self.assertEqual(rc, 0)
        self.assertEqual(smpe.product_version()["version"], "3.0.1")
        rc, out = smp("SET BDY(ZLABT). RESTORE SELECT(UI90001).")
        self.assertEqual(rc, 8)                                               # accepted: cannot restore
        self.assertTrue(any("ALREADY ACCEPTED" in l for l in out))

    def test_wrong_zone(self):
        rc, out = smp("SET BDY(GLOBAL). APPLY SELECT(UI90001).")
        self.assertEqual(rc, 12)


class ErrorHolds(LabTest):
    def test_report_errsysmods(self):
        smp("SET BDY(GLOBAL). RECEIVE.\nSET BDY(ZLABT). APPLY SELECT(UI90004) GROUPEXTEND BYPASS(HOLDSYSTEM).")
        from zlab import state
        (state.sub("smpe", "holdin") / "h.txt").write_text(
            "++HOLD(UI90004) ERROR FMID(HZCL300) REASON(PH90005) DATE(26320)\n  COMMENT(SLOW).\n")
        rc, out = smp("SET BDY(GLOBAL). RECEIVE HOLDDATA. REPORT ERRSYSMODS.")
        self.assertEqual(rc, 4)
        self.assertTrue(any("UI90004 IS APPLIED AND IN ERROR" in l for l in out))
        smp("SET BDY(ZLABT). RESTORE SELECT(UI90004).")
        rc, out = smp("SET BDY(GLOBAL). REPORT ERRSYSMODS.")
        self.assertEqual(rc, 0)


class Maintenance(LabTest):
    start_server = True

    def test_ptf_fixes_error_mapping_after_restart(self):
        missing = "/banking/v1/accounts/1999999999?customerNumber=00000001"
        self.assertEqual(zosconnect.call("GET", missing)[0], 200)            # APAR PH90002 present
        r = jcl.submit((REPO / "jcl/SMPPTF.jcl").read_text())
        self.assertLessEqual(r["maxcc"], 4, "\n".join(r["log"]))
        st, info, _ = zosconnect.call("GET", "/zosConnect/info")
        self.assertTrue(info["restartNeeded"])                                # HOLD SYSTEM: restart needed
        self.assertEqual(zosconnect.call("GET", missing)[0], 200)            # not active until restart
        zosconnect.stop()
        ok, msg = zosconnect.start()
        self.assertTrue(ok, msg)
        self.assertEqual(zosconnect.call("GET", missing)[0], 404)
        self.assertEqual(zosconnect.call("GET", "/zosConnect/health", user=None)[0], 200)
        st, info, _ = zosconnect.call("GET", "/zosConnect/info")
        self.assertEqual((info["runningLevel"]["version"], info["restartNeeded"]), ("3.0.3", False))
        st, body, _ = zosconnect.call("POST", "/banking/v1/transfers", {"fromAccount": "1000000003", "toAccount": "1000000001", "amount": 999})
        self.assertEqual(st, 409)
        st, body, _ = zosconnect.call("POST", "/banking/v1/transfers", {"fromAccount": "1000000002", "toAccount": "1000000001", "amount": 1})
        self.assertEqual(st, 201)
        r = jcl.submit((REPO / "jcl/SMPACC.jcl").read_text())
        self.assertEqual(r["maxcc"], 0, "\n".join(r["log"]))


class ChangeControl(LabTest):
    def test_change_records(self):
        f, problems = deploy.validate_change(CHG)
        self.assertEqual(problems, [])
        f, problems = deploy.validate_change(str(REPO / "change" / "CHG-TEMPLATE.md"))
        self.assertTrue(problems)

    def test_promotion_gates(self):
        self.assertEqual(deploy.deploy("PROD", CHG)[0], 8)                   # nothing in QAT yet
        self.assertEqual(deploy.deploy("QAT")[0], 0)
        self.assertEqual(deploy.deploy("PROD")[0], 8)                        # no change record
        rc, out = deploy.deploy("PROD", CHG)
        self.assertEqual(rc, 0, out)
        self.assertEqual(deploy.bundle_hash(deploy.env_dir("PROD")), deploy.bundle_hash(deploy.env_dir("QAT")))

    def test_bad_bundle_blocked(self):
        self.assertEqual(deploy.validate_bundle(), [])
        import shutil, tempfile
        from pathlib import Path
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(REPO / "zosconnect", tmp / "z", ignore=shutil.ignore_patterns("tls"))
        spec = tmp / "z/apis/banking-v1/openapi.json"
        spec.write_text(spec.read_text().replace('"x-zcon-service": "xfer"', '"x-zcon-service": "nosuch"'))
        self.assertTrue(any("nosuch" in p for p in deploy.validate_bundle(tmp / "z")))
        shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
