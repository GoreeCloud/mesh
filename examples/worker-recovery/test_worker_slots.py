# SPDX-License-Identifier: Apache-2.0
"""The limit on simultaneous workers across instances and programs."""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from worker_coordinator import run
from worker_inspection import inspect_recovery
from worker_ledger import Ledger, Unavailable
from worker_presence import SLOT_NAME, SLOTS, hold, slot

HERE = Path(__file__).resolve().parent


def instance(root, name="alpha"):
    path = Path(root) / name
    path.mkdir(mode=0o700)
    return path


class SlotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def start(self, path, code=HERE, mode="hang"):
        proc = subprocess.Popen([sys.executable, "-I", "-B", str(code / "worker_coordinator.py"), str(path), mode],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.addCleanup(self.stop, proc)
        return proc

    @staticmethod
    def stop(proc):
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        proc.stdin.close()
        proc.stdout.close()

    def free(self):
        """Count the free slots without keeping any.

        This takes every free slot for a moment, so a program that starts
        meanwhile is refused. Never poll it while one is starting.
        """
        with ExitStack() as stack:
            for count in range(SLOTS + 1):
                try:
                    stack.enter_context(slot(self.root / "any"))
                except Unavailable:
                    return count

    @staticmethod
    def children(pid):
        return [int(p) for p in Path(f"/proc/{pid}/task/{pid}/children").read_text().split()]

    def until(self, check, seconds=5):
        deadline = time.monotonic() + seconds
        while not check():
            self.assertLess(time.monotonic(), deadline, "condition not reached")
            time.sleep(0.01)

    def test_the_limit(self):
        self.assertEqual(SLOTS, 4)
        self.assertEqual(self.free(), 4)

    def test_a_launch_without_a_slot_costs_nothing(self):
        path = instance(self.root)
        with ExitStack() as stack:
            for _ in range(SLOTS):
                stack.enter_context(slot(path))
            Ledger(path)
            # More refusals than the failure circuit or launch budget allow.
            for _ in range(20):
                with self.assertRaises(Unavailable):
                    run(path, "ok")
            summary = inspect_recovery(path)
            self.assertEqual((summary.recorded_starts, summary.consecutive_failures), (0, 0))
        self.assertEqual(run(path, "ok"), "ok")
        self.assertEqual(self.free(), SLOTS)

    def test_separate_programs_share_the_limit(self):
        paths = [instance(self.root, f"i{n}") for n in range(SLOTS + 3)]
        for path in paths:
            Ledger(path)
        # Stopped before their deadlines, so that all of them overlap.
        running = []
        for path in paths[:SLOTS]:
            proc = self.start(path)
            running.append(proc)
            # It starts its watchdog only once it has a slot.
            self.until(lambda: self.children(proc.pid))
            os.kill(proc.pid, signal.SIGSTOP)
            self.assertEqual(self.free(), SLOTS - len(running))
        for path in paths[SLOTS:]:
            refused = self.start(path, mode="ok")
            self.assertEqual((refused.wait(5), refused.stdout.read()), (1, b""))
            self.assertEqual(inspect_recovery(path).recorded_starts, 0)
        for proc in running:
            os.kill(proc.pid, signal.SIGCONT)
            proc.wait(10)
        self.assertEqual(self.free(), SLOTS)
        self.assertEqual(run(paths[-1], "ok"), "ok")

    def test_a_second_launch_of_one_instance_takes_no_slot(self):
        path = instance(self.root)
        Ledger(path)
        with hold(path, create=True), patch("worker_coordinator.slot", side_effect=AssertionError("asked for a slot")):
            with self.assertRaises(Unavailable):
                run(path, "ok")

    def test_orphans_keep_their_slot(self):
        # Substitute an unconfined worker, which can outlive its watchdog.
        staged = tempfile.TemporaryDirectory()
        self.addCleanup(staged.cleanup)
        code = Path(staged.name)
        for name in ("worker_coordinator.py", "worker_ledger.py", "worker_presence.py", "worker_watchdog.py"):
            shutil.copy(HERE / name, code)
        pids = code / "pids"
        (code / "worker_sandbox.py").write_text(
            f"import os, time; open({str(pids)!r}, 'w').write(f'{{os.getppid()}} {{os.getpid()}} '); time.sleep(30)")
        path = instance(self.root)
        Ledger(path)
        proc = self.start(path, code)
        self.until(lambda: pids.exists() and pids.read_text().endswith(" "))
        watchdog, worker = map(int, pids.read_text().split())
        try:
            os.kill(watchdog, signal.SIGSTOP)
            proc.kill()
            proc.wait()
            self.assertEqual(self.free(), SLOTS - 1, "the watchdog lost the slot")
            os.kill(watchdog, signal.SIGKILL)
            time.sleep(0.2)
            self.assertEqual(self.free(), SLOTS - 1, "the worker lost the slot")
        finally:
            os.kill(worker, signal.SIGKILL)
        self.until(lambda: self.free() == SLOTS)

    def test_every_process_of_a_launch_has_a_memory_limit(self):
        path = instance(self.root)
        Ledger(path)
        # Hold the watchdog, so that all three processes can be inspected.
        proc = self.start(path)
        self.until(lambda: self.children(proc.pid) and self.children(self.children(proc.pid)[0]))
        watchdog = self.children(proc.pid)[0]
        os.kill(watchdog, signal.SIGSTOP)
        try:
            worker = self.children(watchdog)[0]
            self.until(lambda: "Seccomp:\t2" in Path(f"/proc/{worker}/status").read_text())
            for name, pid in (("coordinator", proc.pid), ("watchdog", watchdog), ("worker", worker)):
                limits = {line[:25].strip(): line[25:].split()[:2] for line in Path(f"/proc/{pid}/limits").read_text().splitlines()}
                with self.subTest(process=name):
                    self.assertEqual(limits["Max address space"], [str(128 * 1024 * 1024)] * 2)
                    self.assertEqual(limits["Max core file size"], ["0", "0"])
        finally:
            os.kill(watchdog, signal.SIGCONT)

    def test_unsafe_state_is_refused(self):
        path = instance(self.root)
        for mode in (0o770, 0o707, 0o1777):
            self.root.chmod(mode)
            with self.subTest(mode=oct(mode)), self.assertRaises(Unavailable):
                run(path, "ok")
        self.root.chmod(0o755)  # Others may look, but not replace files.
        self.assertEqual(run(path, "ok"), "ok")
        link = self.root / "link"
        link.symlink_to(self.root)
        with self.assertRaises(Unavailable), slot(link / "alpha"):
            pass

    def test_an_unsafe_slot_file_only_lowers_the_limit(self):
        self.assertEqual(self.free(), SLOTS)
        (self.root / SLOT_NAME.format(0)).chmod(0o666)
        self.assertEqual(self.free(), SLOTS - 1)
        second = self.root / SLOT_NAME.format(1)
        second.unlink()
        second.symlink_to("/dev/null")
        self.assertEqual(self.free(), SLOTS - 2)


if __name__ == "__main__":
    unittest.main()
