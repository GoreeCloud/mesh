# SPDX-License-Identifier: Apache-2.0
"""Owner status projection, alone and through the real supervised worker."""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

import worker_sandbox as sandbox
from test_worker_sandbox import ConfinedProcess, simulate
from test_worker_slots import instance
from worker_coordinator import run
from worker_inspection import RecoverySummary, inspect_recovery
from worker_ledger import Ledger, Unavailable
from worker_status import MAX_FRAME, project

HERE = Path(__file__).resolve().parent
STAMP = "2026-11-09T21:00:00.000Z"
NOW = datetime(2026, 11, 9, 21, tzinfo=timezone.utc).timestamp()


def frame(code=200, state="ok", at=STAMP, schema="wardveil.status.v1", tail="}\n"):
    return (f'{code}\n{{"schema_version":"{schema}","state":"{state}","observed_at":"{at}"' + tail).encode()


def stamp(offset=0):
    at = datetime.fromtimestamp(time.time() + offset, timezone.utc)
    return at.strftime("%Y-%m-%dT%H:%M:%S.") + f"{at.microsecond // 1000:03}Z"


class ProjectionTests(unittest.TestCase):
    def test_accepts_only_consistent_responses(self):
        self.assertEqual(project(frame(), NOW), "ok")
        self.assertEqual(project(frame(503, "degraded"), NOW), "degraded")
        for code, state in ((200, "degraded"), (503, "ok"), (202, "ok"), (500, "degraded"), (200, "private")):
            self.assertIsNone(project(frame(code, state), NOW))

    def test_rejects_any_other_encoding(self):
        good = frame()
        for bad in (b"", good[:-1], good + b"\n", good + b"x", b" " + good, good.replace(b"\n{", b"\r\n{"),
                    good[4:], frame(schema="wardveil.status.v2"), frame(tail=',"secret":"private"}\n'),
                    good.replace(b'"state":"ok"', b'"state":"ok","state":"degraded"'),
                    good.replace(b'"state":"ok"', b'"state": "ok"'), good.replace(b"ok", b"OK"),
                    b"\xff" * 64, b"9" * (MAX_FRAME + 1)):
            self.assertIsNone(project(bad, NOW), bad)

    def test_freshness_and_impossible_dates(self):
        for offset, expected in ((30, "ok"), (-30, "ok"), (30.001, None), (-30.001, None)):
            self.assertEqual(project(frame(), NOW + offset), expected)
        for at in ("2026-02-30T21:00:00.000Z", "2026-11-09T24:00:00.000Z", "2026-11-09T21:00:60.000Z",
                   "0000-11-09T21:00:00.000Z", "2026-11-09T21:00:00Z", "2026-11-09T21:00:00.000+00:00"):
            self.assertIsNone(project(frame(at=at), NOW), at)


class SourceFilterTests(ConfinedProcess, unittest.TestCase):
    def test_filter_allows_reading_standard_input_only(self):
        self.assertEqual(simulate(0), sandbox.DENY)
        self.assertEqual(simulate(0, source=True), sandbox.ALLOW)
        for fd in (1, 2, 3, 7, 2**31, 2**32 - 1):
            self.assertEqual(simulate(0, (fd, 0, 0, 0, 0, 0), source=True), sandbox.DENY)
        for nr in range(1, 1024):
            if nr not in (sandbox.MMAP, sandbox.MPROTECT):
                self.assertEqual(simulate(nr, source=True), simulate(nr), nr)

    def test_kernel_blocks_reading_the_presence_file(self):
        with tempfile.NamedTemporaryFile() as f:
            f.write(b"record")
            f.flush()
            r = self.confined("""
                real = s.enter
                s.enter = lambda parent: real(parent, source=True)
                def body():
                    if os.read(0, 8) != b"":
                        return 1
                    try:
                        os.pread(fds[0], 8, 0)
                    except PermissionError:
                        pass
                    else:
                        return 2
                    try:
                        os.read(fds[0], 8)
                    except PermissionError:
                        return 0
                    return 3
            """, (f.fileno(),))
            self.assertEqual(r.returncode, 0)


class SupervisedStatusTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = instance(tmp.name)

    def status(self, data, close=True):
        source, feed = os.pipe()
        try:
            os.write(feed, data)
            if close:
                os.close(feed)
            return run(self.root, "status", source=source)
        finally:
            os.close(source)
            if not close:
                os.close(feed)

    def test_ready_degraded_and_invalid(self):
        self.assertEqual(self.status(frame(at=stamp())), "ok")
        self.assertEqual(self.status(frame(503, "degraded", stamp())), "degraded")
        # A degraded owner is a successful read, not a worker failure.
        self.assertEqual(inspect_recovery(self.root), RecoverySummary("no-recorded-lease", 2, 0))
        self.assertEqual(self.status(frame(at=stamp(-60))), "unavailable")
        self.assertEqual(self.status(b"x" * 4096), "unavailable")
        self.assertEqual(inspect_recovery(self.root), RecoverySummary("no-recorded-lease", 4, 2))
        self.assertEqual(self.status(frame(at=stamp())), "ok")

    def test_stalled_source_ends_at_the_deadline(self):
        start = time.monotonic()
        self.assertEqual(self.status(frame(at=stamp()), close=False), "unavailable")
        self.assertLess(time.monotonic() - start, 4)
        self.assertEqual(inspect_recovery(self.root).state, "no-recorded-lease")

    def test_source_and_mode_must_match(self):
        for mode, source in (("status", None), ("ok", 0), ("hang", 0)):
            with self.assertRaises(Unavailable):
                run(self.root, mode, source=source)
        self.assertFalse((self.root / "worker.sqlite3").exists())

    def test_command_requires_a_pipe(self):
        Ledger(self.root)
        base = [sys.executable, "-I", "-B", str(HERE / "worker_coordinator.py"), str(self.root), "status"]
        # Give descriptor 3 a chosen target through a shell.
        for redirect in ("3<&-", "3</dev/null", f"3<{HERE / 'worker_status.py'}"):
            with subprocess.Popen(["sh", "-c", 'exec "$@" ' + redirect, "sh", *base], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
                self.assertEqual((p.wait(timeout=5), p.stdout.read(), p.stderr.read()), (1, b"", b""))
        self.assertEqual(inspect_recovery(self.root), RecoverySummary("no-recorded-lease", 0, 0))


if __name__ == "__main__":
    unittest.main()
