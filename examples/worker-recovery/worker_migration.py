"""Explicit offline migration of the known legacy synthetic ledger."""
import os
import sqlite3
import stat
import time
from contextlib import closing
from pathlib import Path
from worker_ledger import Unavailable, LIMIT, MAX_COOLDOWN_NS

LEGACY = {
    "state": "CREATE TABLE state (id INTEGER PRIMARY KEY CHECK(id=1), boot TEXT NOT NULL, lease TEXT)",
    "starts": "CREATE TABLE starts (ns INTEGER NOT NULL)",
}

def migrate(directory, *, offline_confirmed=False):
    # The caller must stop every old coordinator; a legacy binary could
    # otherwise ignore the new circuit table. Not a production lock manager.
    if offline_confirmed is not True:
        raise Unavailable("offline migration required")
    directory = Path(directory)
    info = directory.lstat()
    path = directory / "worker.sqlite3"
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise Unavailable("private directory required")
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1:
        raise Unavailable("private ledger required")
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    try:
        with closing(sqlite3.connect(path.absolute().as_uri()+"?mode=rw",uri=True,timeout=1,isolation_level=None)) as db:
            db.execute("PRAGMA synchronous=EXTRA")
            db.execute("BEGIN IMMEDIATE")
            try:
                schema = dict(db.execute("SELECT name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"))
                if schema != LEGACY or db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise Unavailable("unrecognized legacy schema")
                if db.execute("SELECT id,boot,lease FROM state").fetchall() != [(1,boot,None)]:
                    raise Unavailable("unresolved or cross-boot state")
                now = time.monotonic_ns()
                starts = db.execute("SELECT ns FROM starts LIMIT ?", (LIMIT+1,)).fetchall()
                if len(starts)>LIMIT or any(type(ns) is not int or not 0<=ns<=now for (ns,) in starts):
                    raise Unavailable("invalid launch history")
                # Prior worker outcomes were not recorded. Conservatively open
                # a maximum cooldown, preserving all prior launch history.
                db.execute("CREATE TABLE circuit (id INTEGER PRIMARY KEY CHECK(id=1), failures INTEGER NOT NULL, until_ns INTEGER, backoff INTEGER NOT NULL)")
                db.execute("INSERT INTO circuit VALUES(1,3,?,?)", (now+MAX_COOLDOWN_NS,MAX_COOLDOWN_NS))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
    except sqlite3.Error:
        raise Unavailable("migration unavailable") from None
