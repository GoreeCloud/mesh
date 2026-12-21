"""Fixed synthetic worker durable admission ledger, Linux only; no live owner integration."""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import stat
import time
from contextlib import contextmanager, closing
from pathlib import Path

WINDOW_NS = 60_000_000_000
LIMIT = 16
INITIAL_COOLDOWN_NS = 1_000_000_000
MAX_COOLDOWN_NS = 30_000_000_000

class Unavailable(RuntimeError):
    pass

def boot_id():
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()

def lease_digest(lease):
    return hashlib.sha256(lease.encode("ascii")).hexdigest()

class Ledger:
    def __init__(self, directory, *, create=True):
        directory = Path(directory)
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise Unavailable("private state directory required")
        self.path = directory / "worker.sqlite3"
        self.boot = boot_id()
        created = False
        if create:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
            except FileExistsError:
                pass
            else:
                os.close(fd)
                created = True
        try:
            info = self.path.lstat()
        except FileNotFoundError:
            raise Unavailable("ledger missing") from None
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1:
            raise Unavailable("private ledger required")
        with self.transaction() as db:
            if created:
                db.execute("CREATE TABLE state (id INTEGER PRIMARY KEY CHECK(id=1), boot TEXT NOT NULL, lease TEXT)")
                db.execute("CREATE TABLE starts (ns INTEGER NOT NULL)")
                db.execute("INSERT INTO state VALUES(1,?,NULL)", (self.boot,))
                db.execute("CREATE TABLE circuit (id INTEGER PRIMARY KEY CHECK(id=1), failures INTEGER NOT NULL, until_ns INTEGER, backoff INTEGER NOT NULL)")
                db.execute("INSERT INTO circuit VALUES(1,0,NULL,?)", (INITIAL_COOLDOWN_NS,))
            # An interrupted initialization or damaged existing ledger must
            # not silently recreate state and forget previously charged work.
            if db.execute("SELECT COUNT(*) FROM state WHERE id=1").fetchone()[0] != 1:
                raise Unavailable("ledger state missing")
            db.execute("SELECT COUNT(*) FROM starts").fetchone()
            if db.execute("SELECT COUNT(*) FROM circuit WHERE id=1").fetchone()[0] != 1:
                raise Unavailable("circuit state missing")

    @contextmanager
    def transaction(self):
        # One writer serializes checks and charges across coordinator processes.
        # EXTRA also syncs the directory after the rollback journal is deleted.
        # With FULL, a power loss can bring that journal back, and the next open
        # would then undo an admission that had already started a worker.
        try:
            # Even if the file disappears after validation, never let SQLite
            # silently create a fresh database during admission or settlement.
            uri = self.path.absolute().as_uri() + "?mode=rw"
            with closing(sqlite3.connect(uri, uri=True, timeout=1, isolation_level=None)) as db:
                db.execute("PRAGMA synchronous=EXTRA")
                db.execute("BEGIN IMMEDIATE")
                try:
                    yield db
                    db.execute("COMMIT")
                except BaseException:
                    db.execute("ROLLBACK")
                    raise
        except sqlite3.Error:
            raise Unavailable("ledger unavailable") from None

    def admit(self, announce=None):
        with self.transaction() as db:
            boot, active = db.execute("SELECT boot,lease FROM state WHERE id=1").fetchone()
            # Neither restart nor timeout proves a worker is gone. A reboot
            # changes monotonic epoch; do not silently reset old accounting.
            if boot != self.boot or active is not None:
                raise Unavailable("reconciliation required")
            now = time.monotonic_ns()
            failures, until_ns, backoff = db.execute("SELECT failures,until_ns,backoff FROM circuit WHERE id=1").fetchone()
            if until_ns is not None and now < until_ns:
                raise Unavailable("circuit open")
            db.execute("DELETE FROM starts WHERE ns<=?", (now-WINDOW_NS,))
            if db.execute("SELECT COUNT(*) FROM starts").fetchone()[0] >= LIMIT:
                raise Unavailable("launch budget exhausted")
            lease = secrets.token_hex(32)
            # Name the lease durably before it can exist. If this fails, the
            # admission rolls back and nothing is charged.
            if announce is not None:
                announce(lease_digest(lease))
            db.execute("INSERT INTO starts VALUES(?)", (now,))
            db.execute("UPDATE state SET lease=? WHERE id=1", (lease,))
            return lease

    def settle(self, lease, *, observed_close, succeeded=None):
        # Only trusted supervisor code may call this after actual OS cleanup.
        # This prototype does not authenticate that assertion.
        if observed_close is not True or type(lease) is not str or len(lease) != 64 or type(succeeded) is not bool:
            raise Unavailable("cleanup not verified")
        with self.transaction() as db:
            result = db.execute("UPDATE state SET lease=NULL WHERE id=1 AND boot=? AND lease=?", (self.boot,lease))
            if result.rowcount != 1:
                raise Unavailable("unknown lease")
            self._record(db, succeeded)

    def settle_orphan(self, announced):
        # The caller must hold the presence lock, which proves every process of
        # the launch it names has ended. A lease that was never announced there
        # stays outstanding, as does one from another boot or a restored copy.
        with self.transaction() as db:
            boot, active = db.execute("SELECT boot,lease FROM state WHERE id=1").fetchone()
            if boot != self.boot:
                raise Unavailable("reconciliation refused")
            if active is None:
                return False
            if not hmac.compare_digest(lease_digest(active).encode(), announced.encode()):
                raise Unavailable("reconciliation refused")
            db.execute("UPDATE state SET lease=NULL WHERE id=1")
            self._record(db, False)
            return True

    def advance_boot(self, same_host):
        # The caller must hold the presence lock, and same_host must confirm
        # that the recorded epoch was a boot of this machine. That boot is over,
        # so none of its processes can remain.
        with self.transaction() as db:
            boot, active = db.execute("SELECT boot,lease FROM state WHERE id=1").fetchone()
            if boot == self.boot:
                return False
            if not re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", boot) or not same_host(boot):
                raise Unavailable("reconciliation refused")
            # Old monotonic times mean nothing now. Restart every charge and an
            # open cooldown from this moment, so a reboot never grants capacity.
            now = time.monotonic_ns()
            db.execute("UPDATE starts SET ns=?", (now,))
            db.execute("UPDATE circuit SET until_ns=?+backoff WHERE id=1 AND until_ns IS NOT NULL", (now,))
            db.execute("UPDATE state SET boot=?,lease=NULL WHERE id=1", (self.boot,))
            if active is not None:
                self._record(db, False)
            return True

    @staticmethod
    def _record(db, succeeded):
        failures, until_ns, backoff = db.execute("SELECT failures,until_ns,backoff FROM circuit WHERE id=1").fetchone()
        if succeeded:
            db.execute("UPDATE circuit SET failures=0,until_ns=NULL,backoff=? WHERE id=1", (INITIAL_COOLDOWN_NS,))
        elif until_ns is not None or failures + 1 >= 3:
            db.execute("UPDATE circuit SET failures=3,until_ns=?,backoff=? WHERE id=1",
                       (time.monotonic_ns()+backoff,min(backoff*2,MAX_COOLDOWN_NS)))
        else:
            db.execute("UPDATE circuit SET failures=failures+1 WHERE id=1")
