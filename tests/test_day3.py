"""Day 3: copybook mapping, the z/OS Connect server, CICS, MQ events, TLS, security."""
import unittest

from tests.helpers import LabTest
from zlab import cics, db2, mq, zosconnect
from zlab import copybook as cb
from zlab.state import REPO

CPY = REPO / "cobol" / "copybooks"
ACCT = "/banking/v1/accounts/1000000001?customerNumber=00000001"


class Copybooks(unittest.TestCase):
    def test_sizes_and_offsets(self):
        self.assertEqual(cb.load(CPY / "ACCTSEG.cpy").size, 40)
        self.assertEqual(cb.load(CPY / "INQRSP.cpy").size, 68)
        x = cb.load(CPY / "XFERCA.cpy")
        self.assertEqual({f.name: f.offset for f in cb.leaves(x)}["XF-AMOUNT"], 20)

    def test_round_trip_and_errors(self):
        root = cb.load(CPY / "XFERCA.cpy")
        data = {"xfFromAcct": "1000000001", "xfToAcct": "1000000002", "xfAmount": -1234.56}
        rec = cb.to_record(root, data)
        self.assertEqual(rec[20:32], "-00000123456")
        self.assertEqual(cb.from_record(root, rec)["xfAmount"], -1234.56)
        with self.assertRaises(cb.CopybookError):
            cb.to_record(root, {"xfFromAcct": "12345678901"})       # longer than PIC X(10)
        with self.assertRaises(cb.CopybookError):
            cb.to_record(root, {"xfAmount": 10 ** 10})               # does not fit S9(9)V99

    def test_comp3(self):
        root = cb.parse("       01 R.\n           05 A PIC S9(5)V99 COMP-3.\n           05 B PIC X(2).\n")
        self.assertEqual(root.size, 6)
        raw = cb.to_bytes(root, {"a": -123.45, "b": "OK"})
        self.assertEqual(raw[:4].hex().upper(), "0012345D")
        self.assertEqual(cb.from_bytes(root, raw), {"a": -123.45, "b": "OK"})


class Server(LabTest):
    start_server = True

    def call(self, *a, **k):
        st, body, _ = zosconnect.call(*a, **k)
        return st, body

    def test_get_account(self):
        st, body = self.call("GET", ACCT)
        self.assertEqual(st, 200)
        self.assertEqual((body["accountNumber"], body["type"]), ("1000000001", "SAV"))

    def test_list_accounts(self):
        st, body = self.call("GET", "/banking/v1/customers/00000002/accounts")
        self.assertEqual((st, len(body["accounts"])), (200, 2))

    def test_business_error_is_200_before_ptf(self):
        """APAR PH90002: at the base level a missing account still comes back as HTTP 200 (fixed on Day 4)."""
        st, body = self.call("GET", "/banking/v1/accounts/1999999999?customerNumber=00000001")
        self.assertEqual((st, body["message"]), (200, "ACCOUNT NOT FOUND"))

    def test_transfer_end_to_end(self):
        before = mq.depth("BANK.TRANSFER.EVENTS")
        st, body = self.call("POST", "/banking/v1/transfers", {"fromAccount": "1000000002", "toAccount": "1000000005", "amount": 10.10})
        self.assertIn(st, (200, 201))
        self.assertEqual(body["message"], "TRANSFER COMPLETE")
        st, a = self.call("GET", "/banking/v1/accounts/1000000005?customerNumber=00000003")
        self.assertAlmostEqual(a["balance"], 880.10 + 10.10, places=2)
        self.assertEqual(mq.depth("BANK.TRANSFER.EVENTS"), before + 1)
        code, cols, rows = db2.execute("SELECT AMOUNT, API_USER FROM BANK.TRANSFER_AUDIT WHERE RETURN_CODE = 0")
        self.assertIn((10.1, "APIUSER"), [(float(r[0]), r[1].strip()) for r in rows])

    def test_insufficient_funds_changes_nothing(self):
        _, a0 = self.call("GET", "/banking/v1/accounts/1000000003?customerNumber=00000002")
        st, body = self.call("POST", "/banking/v1/transfers", {"fromAccount": "1000000003", "toAccount": "1000000001", "amount": 999})
        self.assertEqual(body["message"], "INSUFFICIENT FUNDS")
        _, a1 = self.call("GET", "/banking/v1/accounts/1000000003?customerNumber=00000002")
        self.assertEqual(a0["balance"], a1["balance"])

    def test_security(self):
        self.assertEqual(self.call("GET", ACCT, user=None)[0], 401)
        self.assertEqual(self.call("GET", ACCT, password="WRONG")[0], 401)
        self.assertEqual(self.call("GET", ACCT, user="NOROLE")[0], 403)
        self.assertEqual(self.call("PUT", "/zosConnect/apis/banking-v1?status=stopped")[0], 403)   # APIUSER not admin

    def test_admin_stop_start_api(self):
        self.assertEqual(self.call("PUT", "/zosConnect/apis/banking-v1?status=stopped", user="APIADMIN")[0], 200)
        self.assertEqual(self.call("GET", ACCT)[0], 503)
        self.assertEqual(self.call("PUT", "/zosConnect/apis/banking-v1?status=started", user="APIADMIN")[0], 200)
        self.assertEqual(self.call("GET", ACCT)[0], 200)

    def test_cics_program_disabled(self):
        cics.cemt("CEMT S PROG(ACCTUPD) DISABLED")
        try:
            st, body = self.call("POST", "/banking/v1/transfers", {"fromAccount": "1000000002", "toAccount": "1000000001", "amount": 1})
            self.assertEqual(st, 503)
            self.assertIn("AEI0", body["errorMessage"])
        finally:
            cics.cemt("CEMT S PROG(ACCTUPD) ENABLED")

    def test_bad_requests(self):
        self.assertEqual(self.call("POST", "/banking/v1/transfers", {"fromAccount": "1000000002"})[0], 400)
        self.assertEqual(self.call("GET", "/banking/v1/nothing")[0], 404)
        self.assertEqual(self.call("GET", "/banking/v1/accounts/12345678901?customerNumber=00000001")[0], 400)

    def test_openapi_metrics_and_api_requester(self):
        st, spec = self.call("GET", "/openapi/banking-v1", user=None)
        self.assertEqual((st, spec["openapi"]), (200, "3.0.3"))
        st, text = self.call("GET", "/metrics", user=None)
        self.assertIn("zcon_requests_total", text)
        st, body = zosconnect.api_requester(zosconnect.load_config(), "fxrates", "USD")
        self.assertEqual((st, body["currency"]), (200, "USD"))

    def test_https(self):
        if not (zosconnect.ddir() / "tls" / "server.crt").exists():
            self.skipTest("no TLS certificate (openssl not available when init ran)")
        st, _, _ = zosconnect.call("GET", ACCT, https=True)
        self.assertEqual(st, 200)


class MQ(LabTest):
    def test_syncpoint_backout_and_boq(self):
        mq.mqsc("DEFINE QLOCAL(T.Q) MAXDEPTH(2) BOQNAME(T.BOQ) BOTHRESH(2)")
        mq.mqsc("DEFINE QLOCAL(T.BOQ)")
        mq.put("T.Q", "poison")
        for _ in range(2):
            mq.get("T.Q", syncpoint=True)
            mq.backout()
        self.assertEqual((mq.depth("T.Q"), mq.depth("T.BOQ")), (0, 1))
        mq.put("T.Q", "a", syncpoint=True)
        with self.assertRaises(mq.MQError) as cm:
            mq.get("T.Q")
        self.assertEqual(cm.exception.reason, 2033)           # not committed yet = not visible
        mq.commit()
        mq.put("T.Q", "b")
        with self.assertRaises(mq.MQError) as cm:
            mq.put("T.Q", "c")
        self.assertEqual(cm.exception.reason, 2053)           # queue full
        mq.mqsc("ALTER QLOCAL(T.Q) PUT(DISABLED)")
        mq.mqsc("CLEAR QLOCAL(T.Q)")
        with self.assertRaises(mq.MQError) as cm:
            mq.put("T.Q", "d")
        self.assertEqual(cm.exception.reason, 2051)


if __name__ == "__main__":
    unittest.main()
