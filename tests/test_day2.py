"""Day 2: IMS DB (DL/I), IMS TM, COBOL programs (and their Python twins), DB2."""
import os
import shutil
import subprocess
import unittest

from tests.helpers import LabTest
from zlab import copybook as cb
from zlab import datasets, db2, ims, jcl, programs, state
from zlab.state import REPO

CPY = REPO / "cobol" / "copybooks"


class DLI(LabTest):
    def test_status_codes(self):
        p = ims.PCB("ACCTPSB")
        self.assertIsNotNone(p.call("GU", "CUSTOMER(CUSTNO=00000002)", "ACCOUNT(ACCTNO=1000000004)"))
        self.assertEqual(p.status, "  ")
        p.call("GU", "ACCOUNT(ACCTNO=9999999999)")
        self.assertEqual(p.status, "GE")
        p.call("REPL", data="X")
        self.assertEqual(p.status, "DJ")                     # no hold
        p.call("ISRT", "CUSTOMER", data="00000001DUPLICATE")
        self.assertEqual(p.status, "II")                     # duplicate key
        data = p.call("GHU", "ACCOUNT(ACCTNO=1000000001)")
        p.call("REPL", data="1999999999" + data[10:])
        self.assertEqual(p.status, "DA")                     # key change not allowed
        q = ims.PCB("INQPSB")
        q.call("GHU", "ACCOUNT(ACCTNO=1000000001)")
        q.call("REPL", data=data)
        self.assertEqual(q.status, "AM")                     # PROCOPT=G

    def test_gn_to_end_and_gnp(self):
        p = ims.PCB("ACCTPSB")
        n = 0
        p.call("GN", "ACCOUNT")
        while p.status == "  ":
            n += 1
            p.call("GN", "ACCOUNT")
        self.assertEqual((n, p.status), (7, "GE"))
        p2 = ims.PCB("ACCTPSB")
        while p2.status == "  ":
            p2.call("GN")
        self.assertEqual(p2.status, "GB")                    # unqualified GN hits end of database
        p.call("GU", "CUSTOMER(CUSTNO=00000001)")
        kids = []
        while True:
            a = p.call("GNP", "ACCOUNT")
            if p.status != "  ":
                break
            kids.append(a[:10])
        self.assertEqual(kids, ["1000000001", "1000000002"])

    def test_isrt_dlet_commit(self):
        p = ims.PCB("ACCTPSB")
        p.call("ISRT", "CUSTOMER", data="00000099TEST CUSTOMER")
        self.assertEqual(p.status, "  ")
        p.commit()
        q = ims.PCB("ACCTPSB")
        q.call("GHU", "CUSTOMER(CUSTNO=00000099)")
        q.call("DLET")
        self.assertEqual(q.status, "  ")
        q.commit()
        r = ims.PCB("ACCTPSB")
        r.call("GU", "CUSTOMER(CUSTNO=00000099)")
        self.assertEqual(r.status, "GE")


class IMSTM(LabTest):
    def req(self, acct, cust="00000001"):
        return cb.to_record(cb.load(CPY / "INQREQ.cpy"), {"inqTrancode": "ACCTINQ", "inqCustNo": cust, "inqAcctNo": acct})

    def test_inquiry(self):
        st, out = ims.submit("ACCTINQ", self.req("1000000001"))
        self.assertEqual(st, "OK")
        rsp = cb.from_record(cb.load(CPY / "INQRSP.cpy"), out)
        self.assertEqual((rsp["rspReturnCode"], rsp["rspBalance"]), (0, 12500.5))

    def test_stopped_tran_queues(self):
        ims.command("/STO TRAN ACCTINQ")
        st, _ = ims.submit("ACCTINQ", self.req("1000000001"))
        self.assertEqual(st, "QUEUED")
        self.assertIn("STOPPED", ims.command("/DIS TRAN ACCTINQ"))
        ims.command("/STA TRAN ACCTINQ")                     # queued message runs on restart
        self.assertEqual(ims.sysstate()["transactions"]["ACCTINQ"]["queue"], [])

    def test_bad_data_abends_and_stops_tran(self):
        ims.fix_balance("1000000007", 5150)
        roots = ims.load_db("CUSTDB")
        roots[3]["children"][0]["data"] = roots[3]["children"][0]["data"][:13] + " " * 12 + roots[3]["children"][0]["data"][25:]
        ims.save_db("CUSTDB", roots)
        st, out = ims.submit("ACCTINQ", self.req("1000000007", "00000004"))
        self.assertEqual(st, "ABEND")
        self.assertIn("S0C7", out)
        t = ims.sysstate()["transactions"]["ACCTINQ"]
        self.assertEqual((t["status"], len(t["suspend"])), ("STOPPED", 1))
        ims.fix_balance("1000000007", 5150)
        ims.command("/STA TRAN ACCTINQ")
        self.assertEqual(ims.sysstate()["transactions"]["ACCTINQ"]["suspend"], [])


class Batch(LabTest):
    def test_intcalc_job(self):
        r = jcl.submit((REPO / "jcl/INTCALC.jcl").read_text())
        self.assertEqual((r["maxcc"], r["abend"]), (0, None), "\n".join(r["log"]))
        out = {l[:10]: cb.from_record(cb.load(CPY / "INTOUT.cpy"), l) for l in datasets.read("ZLAB.INTEREST.MONTHLY")}
        self.assertEqual(sorted(out), ["1000000001", "1000000005", "1000000007"])   # active savings only
        self.assertAlmostEqual(out["1000000001"]["intInterest"], 15.63)          # 12500.50 * 1.5% / 12
        p = ims.PCB("ACCTPSB")
        seg = cb.from_record(cb.load(CPY / "ACCTSEG.cpy"), p.call("GU", "ACCOUNT(ACCTNO=1000000001)"))
        self.assertAlmostEqual(seg["acctBalance"], 12516.13)


@unittest.skipUnless(shutil.which("cobc"), "GnuCOBOL not installed: twin parity runs in CI")
class TwinParity(LabTest):
    """The Python twins must give byte-for-byte the same answers as the compiled COBOL."""

    def test_acctinq(self):
        seg = cb.load(CPY / "ACCTSEG.cpy")
        good = cb.to_record(seg, {"acctNo": "1000000001", "acctType": "SAV", "acctBalance": -12.34, "acctStatus": "A", "acctOpened": "2020-01-01"})
        closed = good[:25] + "C" + good[26:]
        bad = good[:13] + "  12X       " + good[25:]
        req = "ACCTINQ 000000011000000001"
        for lines in (["  ", req, good], ["GE", req, ""], ["AI", req, ""], ["  ", req, closed], ["  ", req, bad]):
            real = programs.call("ACCTINQ", lines)
            self.assertEqual([l.rstrip() for l in real], [l.rstrip() for l in programs.twin_acctinq(lines)], lines)

    def test_acctupd(self):
        root = cb.load(CPY / "XFERCA.cpy")
        base = {"xfFromAcct": "1000000001", "xfToAcct": "1000000002", "xfAmount": 10, "xfFromBal": 100, "xfFromStatus": "A",
                "xfToBal": 5, "xfToStatus": "A", "xfReturnCode": 0, "xfMessage": "", "xfNewFromBal": 0, "xfNewToBal": 0}
        cases = [base, {**base, "xfAmount": 1000}, {**base, "xfAmount": 0}, {**base, "xfToAcct": "1000000001"},
                 {**base, "xfToStatus": "F"}, {**base, "xfAmount": 99.99}]
        for c in cases:
            rec = cb.to_record(root, c)
            self.assertEqual([l.rstrip() for l in programs.call("ACCTUPD", [rec])],
                             [l.rstrip() for l in programs.twin_acctupd([rec])], c)

    def test_intcalc(self):
        r = jcl.submit((REPO / "jcl/INTCALC.jcl").read_text())
        real = datasets.read("ZLAB.INTEREST.MONTHLY")
        ext = state.home() / "twin-in.txt"
        p = ims.PCB("ACCTPSB")
        recs = []
        d = p.call("GN", "ACCOUNT")
        while p.status == "  ":
            recs.append(d)
            d = p.call("GN", "ACCOUNT")
        self.assertEqual(r["maxcc"], 0)
        ext.write_text("\n".join(recs) + "\n")
        env = {"DD_INFILE": str(ext), "DD_OUTFILE": str(state.home() / "twin-out.txt")}
        twin_lines, rc = programs.twin_intcalc(env, "0150")
        exe = programs.exe_path("INTCALC")
        envc = dict(os.environ, DD_INFILE=str(ext), DD_OUTFILE=str(state.home() / "cob-out.txt"))
        p2 = subprocess.run([str(exe)], input="0150\n", env=envc, capture_output=True, text=True)
        self.assertEqual(p2.stdout.splitlines(), twin_lines)
        self.assertEqual((state.home() / "cob-out.txt").read_text().split(), (state.home() / "twin-out.txt").read_text().split())
        self.assertTrue(real)


class DB2(LabTest):
    def test_sqlcodes(self):
        db2.execute("INSERT INTO BANK.TRANSFER_AUDIT (TRANSFER_ID, FROM_ACCT, TO_ACCT, AMOUNT, RETURN_CODE) VALUES ('T1','1','2',1,0)")
        with self.assertRaises(db2.SqlError) as cm:
            db2.execute("INSERT INTO BANK.TRANSFER_AUDIT (TRANSFER_ID, FROM_ACCT, TO_ACCT, AMOUNT, RETURN_CODE) VALUES ('T1','1','2',1,0)")
        self.assertEqual(cm.exception.sqlcode, -803)
        with self.assertRaises(db2.SqlError) as cm:
            db2.execute("SELECT * FROM BANK.NOPE")
        self.assertEqual(cm.exception.sqlcode, -204)
        self.assertEqual(db2.execute("SELECT * FROM BANK.TRANSFER_AUDIT WHERE TRANSFER_ID = 'ZZ'")[0], 100)
        db2.execute("INSERT INTO BANK.TRANSFER_AUDIT (TRANSFER_ID, FROM_ACCT, TO_ACCT, AMOUNT, RETURN_CODE) VALUES ('T2','1','2',1,0)")
        with self.assertRaises(db2.SqlError) as cm:
            db2.execute("SELECT TRANSFER_ID FROM BANK.TRANSFER_AUDIT", singleton=True)
        self.assertEqual(cm.exception.sqlcode, -811)


if __name__ == "__main__":
    unittest.main()
