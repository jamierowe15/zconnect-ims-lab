"""Day 1: data sets, JCL/JES, RACF, ABEND codes, Assembler."""
import unittest

from tests.helpers import LabTest
from zlab import abend, datasets, hlasm, jcl, racf
from zlab.state import REPO

PROFILE = "BBGZDFLT.zos.connect.access.roles.zosConnectAccess"


class Datasets(LabTest):
    def test_name_rules(self):
        for bad in ["1BAD.NAME", "TOOLONGQUAL.X", "A" * 9, "A." + "B" * 44]:
            with self.assertRaises(datasets.DatasetError):
                datasets.validate_name(bad)
        self.assertEqual(datasets.validate_name("'zlab.ok.name'"), "ZLAB.OK.NAME")

    def test_fixed_records_padded_and_too_long_rejected(self):
        datasets.allocate("ZLAB.T.FB", lrecl=20)
        datasets.write("ZLAB.T.FB", ["ABC"])
        self.assertEqual(datasets.read("ZLAB.T.FB"), ["ABC".ljust(20)])
        with self.assertRaises(datasets.DatasetError):
            datasets.write("ZLAB.T.FB", ["X" * 21])

    def test_pds_members(self):
        self.assertIn("ALLOCDS", datasets.members("ZLAB.JCL.CNTL"))


class Jcl(LabTest):
    def test_allocds_job(self):
        r = jcl.submit((REPO / "jcl/ALLOCDS.jcl").read_text())
        self.assertEqual(r["maxcc"], 0)
        self.assertIsNone(r["abend"])
        self.assertEqual([x[:8] for x in datasets.read("ZLAB.DAY1.SORTED")], ["00000001", "00000002", "00000003", "00000004"])
        # rerunnable thanks to IDCAMS DELETE + SET MAXCC=0
        self.assertEqual(jcl.submit((REPO / "jcl/ALLOCDS.jcl").read_text())["maxcc"], 0)

    def test_cond_and_if(self):
        text = """//T JOB
//S1 EXEC PGM=IDCAMS
//SYSPRINT DD SYSOUT=*
//SYSIN DD *
  DELETE ZLAB.DOES.NOT.EXIST
/*
//S2 EXEC PGM=IEFBR14,COND=(4,LT)
// IF (S1.RC = 8) THEN
//S3 EXEC PGM=IEFBR14
// ELSE
//S4 EXEC PGM=IEFBR14
// ENDIF
"""
        r = jcl.submit(text)
        steps = {s["name"]: s for s in r["steps"]}
        self.assertEqual(steps["S1"]["rc"], 8)
        self.assertTrue(steps["S2"].get("flushed"))     # 4 < 8, so S2 bypassed
        self.assertEqual(steps["S3"]["rc"], 0)
        self.assertTrue(steps["S4"].get("flushed"))

    def test_missing_program_abends_s806(self):
        r = jcl.submit("//T JOB\n//S1 EXEC PGM=NOSUCHPG\n")
        self.assertEqual(r["abend"], "S806")

    def test_missing_dataset_is_jcl_error(self):
        r = jcl.submit("//T JOB\n//S1 EXEC PGM=IEFBR14\n//DD1 DD DSN=ZLAB.NOT.THERE,DISP=SHR\n")
        self.assertEqual(r["abend"], "JCLERR")
        self.assertTrue(any("IEF212I" in l for l in r["log"]))


class Racf(LabTest):
    def test_users_from_racfdef(self):
        self.assertTrue(racf.authenticate("APIUSER", "LAB2026"))
        self.assertFalse(racf.authenticate("APIUSER", "WRONG"))

    def test_ejbrole_and_user_entry_beats_group(self):
        self.assertTrue(racf.check_access("APIUSER", "EJBROLE", PROFILE, "READ", log=False))
        # NOROLE is in ZCINVOKE (READ) but has its own ACCESS(NONE) entry, which wins
        self.assertFalse(racf.check_access("NOROLE", "EJBROLE", PROFILE, "READ", log=False))

    def test_raclist_refresh_needed(self):
        racf.run("RDEFINE EJBROLE TEST.ROLE UACC(NONE)")
        racf.run("SETROPTS RACLIST(EJBROLE) REFRESH")
        racf.run("PERMIT TEST.ROLE CLASS(EJBROLE) ID(APIUSER) ACCESS(READ)")
        self.assertFalse(racf.check_access("APIUSER", "EJBROLE", "TEST.ROLE", log=False))
        racf.run("SETROPTS RACLIST(EJBROLE) REFRESH")
        self.assertTrue(racf.check_access("APIUSER", "EJBROLE", "TEST.ROLE", log=False))

    def test_generic_dataset_profile(self):
        self.assertTrue(racf.check_access("ZLABUSR", "DATASET", "ZLAB.ANY.THING", "ALTER", log=False))
        self.assertFalse(racf.check_access("APIUSER", "DATASET", "ZLAB.ANY.THING", "READ", log=False))


class Assembler(unittest.TestCase):
    def test_addnums(self):
        rc, out, _ = hlasm.run_source((REPO / "asm/ADDNUMS.asm").read_text())
        self.assertEqual(rc, 0)
        self.assertIn("MATCHES", out[0])

    def test_packsum_and_s0c7(self):
        src = (REPO / "asm/PACKSUM.asm").read_text()
        rc, out, _ = hlasm.run_source(src)
        self.assertEqual((rc, out), (0, ["TOTAL CENTS=00000200000"]))
        bad = src.replace("BAL3     DC    PL6'-25049'", "BAL3     DC    C'12A'")
        with self.assertRaises(hlasm.Abend) as cm:
            hlasm.run_source(bad)
        self.assertEqual(cm.exception.code, "S0C7")

    def test_loop_detection(self):
        with self.assertRaises(hlasm.Abend) as cm:
            hlasm.run_source("X CSECT\nL1 B L1\n END\n")
        self.assertEqual(cm.exception.code, "S322")

    def test_abend_reference(self):
        self.assertIn("packed decimal", abend.explain("0C7"))
        self.assertIn("not found", abend.explain("S806"))


if __name__ == "__main__":
    unittest.main()
