# SPDX-License-Identifier: Apache-2.0
"""Restart-failure conformance fixture; NEVER enroll as a live authority."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile

import work_ownership_registration as reg
from work_ownership_registration_recovery import _read
from work_writer_barrier_fixture import FixtureBarrier


class DurableFixture:
    """Single cooperating process, private disposable state, no live adapter."""
    def __init__(self, root):
        self.root = root
        self.path = root / "barrier.json"
        self.inner = FixtureBarrier()
        self.expected = None
        self.poisoned = False
        self.active = False

    @staticmethod
    def initialize(root):
        # Explicit fixture initialization only; never repair missing state.
        root.mkdir(mode=0o700)
        obj = DurableFixture(root)
        obj._save("ready", None)

    def _save(self, phase, binding):
        raw = (json.dumps({"version": 1, "phase": phase, "binding": binding},
                          sort_keys=True, separators=(",", ":")) + "\n").encode()
        name = None
        try:
            fd, name = tempfile.mkstemp(prefix=".barrier-", dir=self.root)
            with os.fdopen(fd, "wb") as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
            name = None
            reg.Pending(self.root).sync_directory()
            reg.require(_read(self.path)[0] == raw, "barrier_state_mismatch")
            self.expected = raw
        except BaseException:
            self.poisoned = True
            raise
        finally:
            if name is not None:
                os.unlink(name)

    def _check(self, phase):
        reg.require(self.active and not self.poisoned, "barrier_unavailable")
        try:
            raw, _ = _read(self.path)
            reg.require(raw == self.expected, "barrier_state_mismatch")
            reg.require(json.loads(raw)["phase"] == phase, "writers_frozen")
        except BaseException:
            self.poisoned = True
            raise

    @contextmanager
    def session(self):
        # The existing private local lock is reused ONLY in a disposable root.
        with reg.registration_lock(self.root):
            ready = b'{"binding":null,"phase":"ready","version":1}\n'
            reg.require(_read(self.path)[0] == ready, "barrier_restart_review_required")
            self._save("session-open", None)
            self.active = True
            try:
                yield self
            except BaseException:
                # A failed or interrupted session must never reopen.
                raise
            else:
                with self.inner.cv:
                    if not self.poisoned and self.inner.state == "open" and self.inner.active == 0:
                        self._check("session-open")
                        self._save("ready", None)
            finally:
                with self.inner.cv:
                    self.active = False

    @contextmanager
    def writer(self, path):
        with self.inner.cv:
            # Denial in closed states must not poison a normal recovery.
            reg.require(self.inner.state == "open", "writers_frozen")
            reg.require(self.expected == b'{"binding":null,"phase":"session-open","version":1}\n', "writers_frozen")
            self._check("session-open")
            scope = self.inner.writer(path)
            scope.__enter__()
        try:
            yield
        finally:
            scope.__exit__(None, None, None)

    @contextmanager
    def freeze(self, binding, *, budget=1.0):
        with self.inner.cv:
            reg.require(self.inner.state == "open", "barrier_already_closed")
            reg.require(self.expected == b'{"binding":null,"phase":"session-open","version":1}\n', "barrier_already_closed")
            self._check("session-open")
            self._save("draining", binding)
        try:
            with self.inner.freeze(binding, budget=budget) as inner_check:
                with self.inner.cv:
                    self._check("draining")
                    self._save("frozen", binding)

                def check(candidate):
                    with self.inner.cv:
                        self._check("frozen")
                        return inner_check(candidate)

                yield check
        finally:
            with self.inner.cv:
                if not self.poisoned:
                    # Never overwrite changed evidence.
                    try:
                        reg.require(_read(self.path)[0] == self.expected,
                                    "barrier_state_mismatch")
                    except BaseException:
                        self.poisoned = True
                        raise
                    self._save("review", binding)

    def resume(self, binding):
        with self.inner.cv:
            self._check("review")
            self.inner.resume(binding)
            self._save("session-open", None)
