"""Every test class gets its own fresh simulated system in a temp folder."""
import contextlib
import io
import os
import shutil
import tempfile
import unittest

from zlab import cli


class LabTest(unittest.TestCase):
    start_server = False

    @classmethod
    def setUpClass(cls):
        cls._home = tempfile.mkdtemp(prefix="zlab-test-")
        cls._old = os.environ.get("ZLAB_HOME")
        os.environ["ZLAB_HOME"] = cls._home
        os.environ["ZLAB_AUTOMATED"] = "1"
        os.environ.setdefault("ZLAB_PORT_BASE", "19000")   # never clash with your own running lab server
        cls.run_cli("init")
        if cls.start_server:
            from zlab import zosconnect
            ok, msg = zosconnect.start()
            assert ok, msg

    @classmethod
    def tearDownClass(cls):
        if cli.have("zosconnect"):
            from zlab import zosconnect
            zosconnect.stop()
        if cls._old is None:
            os.environ.pop("ZLAB_HOME", None)
        else:
            os.environ["ZLAB_HOME"] = cls._old
        shutil.rmtree(cls._home, ignore_errors=True)

    @staticmethod
    def run_cli(*argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(list(argv))
        return rc, buf.getvalue()
