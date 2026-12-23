"""Synthetic private support recovery ledger. No transport, personal data or live integration."""
import os
import re
import sqlite3
import stat
from contextlib import closing, contextmanager
from pathlib import Path

class Unavailable(RuntimeError):
    pass

def identifier(value):
    return type(value) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", value) is not None

def digest(value):
    return type(value) is str and re.fullmatch(r"[a-f0-9]{64}", value) is not None

class SupportLedger:
    """Trusted owner-only synthetic state; never auto-initialize on reopen."""
    def __init__(self, directory, *, initialize=False):
        directory = Path(directory).absolute()
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise Unavailable("private directory required")
        self.path = directory / "support.sqlite3"
        if initialize is True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
                os.close(fd)
            except OSError:
                raise Unavailable("exclusive initialization failed") from None
        with self.transaction() as db:
            if initialize is True:
                db.execute("CREATE TABLE meta (version INTEGER NOT NULL CHECK(version=1))")
                db.execute("INSERT INTO meta VALUES(1)")
                db.execute("CREATE TABLE requests (scope TEXT NOT NULL, request TEXT NOT NULL, route TEXT NOT NULL, binding TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','accepted')), reference TEXT, PRIMARY KEY(scope,request), CHECK((state='pending' AND reference IS NULL) OR (state='accepted' AND reference IS NOT NULL)))")
            if db.execute("SELECT version FROM meta").fetchall() != [(1,)]:
                raise Unavailable("unknown ledger version")
            db.execute("SELECT scope,request,route,binding,state,reference FROM requests LIMIT 0")

    @contextmanager
    def transaction(self):
        try:
            info = self.path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1:
                raise Unavailable("private ledger required")
            with closing(sqlite3.connect(self.path.as_uri()+"?mode=rw",uri=True,timeout=2,isolation_level=None)) as db:
                db.execute("PRAGMA synchronous=FULL")
                db.execute("BEGIN IMMEDIATE")
                try:
                    yield db
                    db.execute("COMMIT")
                except BaseException:
                    if db.in_transaction:
                        db.execute("ROLLBACK")
                    raise
        except (sqlite3.Error,OSError):
            raise Unavailable("ledger unavailable") from None

    @staticmethod
    def validate(scope,request,route,binding):
        if not all(identifier(x) for x in (scope,request,route)) or not digest(binding):
            raise Unavailable("invalid operation identity")

    def reserve(self, scope, request, route, binding):
        """Only a newly committed reservation authorizes one synthetic handoff.
        Existing pending operations require reconciliation, never re-send.
        Scope, stable request ID and keyed payload binding are host-owned."""
        self.validate(scope,request,route,binding)
        with self.transaction() as db:
            row = db.execute("SELECT route,binding,state,reference FROM requests WHERE scope=? AND request=?",(scope,request)).fetchone()
            if row is not None:
                if row[:2] != (route,binding):
                    raise Unavailable("operation binding conflict")
                return {"admitted":False,"state":row[2],"reference":row[3]}
            if db.execute("SELECT COUNT(*) FROM requests").fetchone()[0] >= 1000:
                raise Unavailable("capacity reached; authorized retention required")
            db.execute("INSERT INTO requests VALUES(?,?,?,?,'pending',NULL)",(scope,request,route,binding))
            return {"admitted":True,"state":"pending","reference":None}

    def reconcile(self, scope, request, route, binding, reference, *, verify):
        """Trusted host verifier authenticates a receipt for all bound fields.
        No implicit release of pending reservations or acceptance by timeout."""
        self.validate(scope,request,route,binding)
        if not identifier(reference) or not callable(verify):
            raise Unavailable("receipt required")
        receipt = (scope,request,route,binding,reference)
        try:
            verified = verify(receipt) is True
        except Exception:
            verified = False
        if not verified:
            raise Unavailable("receipt not verified")
        with self.transaction() as db:
            row = db.execute("SELECT route,binding,state,reference FROM requests WHERE scope=? AND request=?",(scope,request)).fetchone()
            if row is None or row[:2] != (route,binding):
                raise Unavailable("unknown or mismatched operation")
            if row[2] == "accepted":
                if row[3] != reference:
                    raise Unavailable("conflicting receipt")
            else:
                db.execute("UPDATE requests SET state='accepted',reference=? WHERE scope=? AND request=?",(reference,scope,request))
            return {"admitted":False,"state":"accepted","reference":reference}
