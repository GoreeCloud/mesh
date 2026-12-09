# SPDX-License-Identifier: Apache-2.0
"""Synthetic admission-barrier oracle, not a production authority or installer."""
from contextlib import contextmanager
import threading
import time

from work_ownership_registration import Blocked, require


class FixtureBarrier:
    """One in-memory serialization boundary for fictional writer paths.

    A real deployment must prove that every mutator uses a persistent,
    server-enforced boundary. No local assertion can establish that.
    """
    paths = frozenset(("vikunja-http", "plane-http", "background",
                       "internal-api", "database", "automation"))

    def __init__(self):
        self.cv = threading.Condition()
        self.state = "open"
        self.active = 0
        self.binding = None
        self.scope_active = False
        self.completed = False

    @contextmanager
    def writer(self, path):
        with self.cv:
            require(path in self.paths, "unclassified_writer")
            require(self.state == "open", "writers_frozen")
            self.active += 1
        try:
            yield
        finally:
            with self.cv:
                self.active -= 1
                self.cv.notify_all()

    @contextmanager
    def freeze(self, binding, *, budget=1.0):
        with self.cv:
            require(self.state == "open", "barrier_already_closed")
            self.state = "draining"
            self.binding = binding
            self.cv.notify_all()
            deadline = time.monotonic() + budget
            while self.active:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self.state = "review"
                    raise Blocked("writer_drain_timeout")
                self.cv.wait(remaining)
            self.state = "frozen"
            self.scope_active = True

        def check(candidate):
            with self.cv:
                return (self.state == "frozen" and self.scope_active
                        and candidate == self.binding and self.active == 0)

        try:
            yield check
        except BaseException:
            # Never reopen on exception, timeout or interruption.
            raise
        else:
            with self.cv:
                self.completed = True
        finally:
            with self.cv:
                self.scope_active = False
                self.state = "review"

    def resume(self, binding):
        # Fictional final acceptance only; not a live authorization API.
        with self.cv:
            require(self.state == "review" and self.completed
                    and not self.scope_active and self.active == 0
                    and binding == self.binding, "resume_not_qualified")
            self.binding = None
            self.completed = False
            self.state = "open"
