# SPDX-License-Identifier: Apache-2.0
"""Worker confinement, checked in real child processes and by simulation."""
import errno
import fcntl
import os
import signal
import struct
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

import worker_sandbox as sandbox

HERE = Path(__file__).resolve().parent


def simulate(nr, args=(0,) * 6, arch=sandbox.ARCH, source=False):
    """Run the filter the way the kernel does, for one call."""
    data = struct.pack("=iIQ6Q", nr, arch, 0, *args)
    code, at, value = sandbox.program(source), 0, 0
    while True:
        op, yes, no, k = code[at]
        at += 1
        if op == sandbox.LOAD:
            value = struct.unpack_from("=I", data, k)[0]
        elif op == sandbox.JUMP_EQ:
            at += yes if value == k else no
        elif op == sandbox.JUMP_SET:
            at += yes if value & k else no
        elif op == sandbox.RETURN:
            return k
        else:
            raise AssertionError("unknown opcode")


class FilterTests(unittest.TestCase):
    def test_only_listed_calls_are_allowed(self):
        for nr in range(1024):
            expected = sandbox.ALLOW if nr in sandbox.ALLOWED else sandbox.DENY
            if nr not in (sandbox.MMAP, sandbox.MPROTECT):
                self.assertEqual(simulate(nr), expected, nr)

    def test_other_architectures_and_x32_never_pass(self):
        for nr in (*sandbox.ALLOWED, sandbox.MMAP, 0, 1, 2):
            self.assertEqual(simulate(nr, arch=0x40000003), sandbox.KILL)  # i386
            self.assertEqual(simulate(nr | 0x40000000), sandbox.DENY)  # x32

    def test_memory_rules(self):
        def mmap(prot, flags):
            return simulate(sandbox.MMAP, (0, 4096, prot, flags, 3, 0))
        self.assertEqual(mmap(3, 0x22), sandbox.ALLOW)
        for prot, flags in ((3, 0x02), (3, 0x01), (7, 0x22), (4, 0x22), (1, 0)):
            self.assertEqual(mmap(prot, flags), sandbox.DENY)
        self.assertEqual(simulate(sandbox.MPROTECT, (0, 4096, 3, 0, 0, 0)), sandbox.ALLOW)
        self.assertEqual(simulate(sandbox.MPROTECT, (0, 4096, 5, 0, 0, 0)), sandbox.DENY)


class ConfinedProcess:
    def confined(self, body, fds=()):
        """Run body after enter(). It can only report through its exit code."""
        script = textwrap.dedent("""
            import ctypes, errno, os, sys
            sys.path.insert(0, sys.argv[1])
            import worker_sandbox as s
            fds = [int(x) for x in sys.argv[3:]]
            libc = ctypes.CDLL(None, use_errno=True)
            def denied(nr, *args):
                ctypes.set_errno(0)
                r = libc.syscall(ctypes.c_long(nr), *[ctypes.c_ulong(a) for a in args])
                return r == -1 and ctypes.get_errno() == errno.EPERM
            code = 99
            try:
                s.enter(int(sys.argv[2]))
                code = 98
                code = body()
            except MemoryError:
                code = 97
            finally:
                os._exit(code)
        """)
        script = script.replace("code = 99\n", textwrap.dedent(body) + "\ncode = 99\n", 1)
        return subprocess.run([sys.executable, "-I", "-B", "-c", script, str(HERE), str(os.getpid()), *map(str, fds)],
                              stdin=subprocess.DEVNULL, capture_output=True, pass_fds=fds, timeout=20)


class ConfinementTests(ConfinedProcess, unittest.TestCase):
    def test_kernel_denies_every_other_call(self):
        r = self.confined("""
            def body():
                for nr in range(512):
                    if nr in s.ALLOWED or nr in (s.MMAP, s.MPROTECT, 335, 336):
                        continue
                    if not denied(nr, 0, 0, 0, 0, 0, 0):
                        return 1 + nr % 90
                return 0
        """)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""))

    def test_kernel_probe_calls_give_nothing(self):
        # Newer kernels pass uretprobe (335) and uprobe (336) around filters for
        # their own tracing. From ordinary code they fail or kill the caller.
        for nr in (335, 336):
            r = self.confined(f"""
                def body():
                    return 0 if libc.syscall(ctypes.c_long({nr}), 0, 0, 0, 0, 0, 0) == -1 else 1
            """)
            self.assertIn(r.returncode, (0, -signal.SIGILL), nr)

    def test_inherited_lock_cannot_be_released_or_changed(self):
        with tempfile.NamedTemporaryFile() as f:
            f.write(b"record")
            f.flush()
            fcntl.flock(f, fcntl.LOCK_EX)
            r = self.confined("""
                def body():
                    fd = fds[0]
                    buf = ctypes.create_string_buffer(b"broken")
                    at = ctypes.addressof(buf)
                    tries = [(73, fd, 8), (3, fd), (1, fd, at, 6), (18, fd, at, 6, 0), (77, fd, 0),
                             (33, 0, fd), (292, 0, fd, 0), (436, fd, fd, 0), (72, fd, 4, 0),
                             (9, 0, 4096, 3, 1, fd, 0), (59, 0, 0, 0)]
                    for i, t in enumerate(tries):
                        if not denied(*t):
                            return 1 + i
                    return 0
            """, (f.fileno(),))
            self.assertEqual(r.returncode, 0)
            self.assertEqual(Path(f.name).read_bytes(), b"record")
            with open(f.name) as other, self.assertRaises(BlockingIOError):
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_memory_limit(self):
        r = self.confined("""
            def body():
                bytearray(s.MEMORY_BYTES)
                return 0
        """)
        self.assertEqual(r.returncode, 97)

    def test_cpu_limit(self):
        r = self.confined("""
            def body():
                while True:
                    pass
        """)
        self.assertEqual(r.returncode, -signal.SIGKILL)

    def test_ordinary_work_still_runs(self):
        r = self.confined("""
            def body():
                import time
                time.sleep(0.01)
                return 0 if sum(len(bytes(2**20)) for _ in range(20)) == 20 * 2**20 else 1
        """)
        self.assertEqual(r.returncode, 0)


class WorkerTests(unittest.TestCase):
    def worker(self, *args):
        r = subprocess.run([sys.executable, "-I", "-B", str(HERE / "worker_sandbox.py"), *map(str, args)],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
        self.assertEqual((r.stdout, r.stderr), (b"", b""))
        return r.returncode

    def test_exit_codes(self):
        self.assertEqual(self.worker("ok", os.getpid()), 0)
        self.assertEqual(self.worker("other", os.getpid()), 2)
        self.assertEqual(self.worker("ok"), 2)
        self.assertEqual(self.worker("ok", "invalid"), 4)

    def test_wrong_parent_refuses(self):
        self.assertEqual(self.worker("ok", 1 if os.getppid() != 1 else 2), 4)

    def test_missing_filter_is_not_success(self):
        # The self-check must notice an absent filter instead of reporting ready.
        code = ("import sys; sys.path.insert(0, sys.argv.pop(1)); import worker_sandbox as s; "
                "s.enter = lambda parent, source: None; sys.exit(s.main())")
        r = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(HERE), "ok", "1"], timeout=10)
        self.assertEqual(r.returncode, 3)

    def test_failed_filter_is_not_success(self):
        code = ("import sys; sys.path.insert(0, sys.argv.pop(1)); import worker_sandbox as s; "
                "s.program = lambda source: [(0xffff, 0, 0, 0)]; s.main()")
        r = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(HERE), "ok", str(os.getpid())],
                           capture_output=True, timeout=10)
        self.assertEqual(r.returncode, 1)
        self.assertIn(b"confinement unavailable", r.stderr)

    def test_unsupported_platform_refuses(self):
        code = ("import sys; sys.path.insert(0, sys.argv.pop(1)); import worker_sandbox as s; "
                "s.platform.machine = lambda: 'aarch64'; s.main()")
        r = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(HERE), "ok", str(os.getpid())],
                           capture_output=True, timeout=10)
        self.assertEqual(r.returncode, 1)
        self.assertIn(b"unsupported platform", r.stderr)


if __name__ == "__main__":
    unittest.main()
