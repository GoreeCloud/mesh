"""Linux process boundary used by the Mesh Core fixture."""
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from worker_ledger import Ledger

SCRIPT = Path(__file__).with_name("worker_coordinator.py")


class CoordinatorControlTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)

    def invoke(self, mode, data=b""):
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(SCRIPT), str(self.directory), mode],
            input=data, capture_output=True, timeout=5, env={"LANG": "C.UTF-8"},
        )
        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b"", b""))

    def test_eof_or_data_before_admission_never_charges_a_start(self):
        ledger = Ledger(self.directory)
        self.invoke("ok")
        self.invoke("hang", b"unexpected")
        with closing(sqlite3.connect(ledger.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM starts").fetchone(), (0,))
            self.assertEqual(db.execute("SELECT lease FROM state").fetchone(), (None,))

    def test_explicit_initialization_never_reuses_a_directory(self):
        target = self.directory / "alpha"
        command = [sys.executable, "-I", "-B", str(SCRIPT), "--initialize", str(target)]
        subprocess.run(command, check=True, timeout=5)
        ledger = Ledger(target, create=False)
        ledger.admit()
        self.assertEqual(subprocess.run(command, timeout=5).returncode, 1)
        ledger.path.unlink()
        self.assertEqual(subprocess.run(command, timeout=5).returncode, 1)
        self.assertFalse(ledger.path.exists())

    def test_invalid_mode_or_unusable_state_is_silent(self):
        self.invoke("other")
        self.assertFalse((self.directory / "worker.sqlite3").exists())
        self.directory.chmod(0o755)
        self.invoke("ok")
        self.assertFalse((self.directory / "worker.sqlite3").exists())
