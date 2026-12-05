# SPDX-License-Identifier: Apache-2.0
"""Disposable SQLite single-authority operation ledger fixture; no live adapters."""
import contextlib
import hashlib
import os
from pathlib import Path
import re
import sqlite3
import stat
import secrets

TAG=re.compile(r"[a-f0-9]{64}")
SERVICES=("plane","vikunja")
SCHEMA="""
CREATE TABLE operations(
  operation TEXT PRIMARY KEY,
  actor TEXT NOT NULL,
  service TEXT NOT NULL CHECK(service IN ('plane','vikunja')),
  reference TEXT NOT NULL,
  proposal TEXT NOT NULL,
  ticket_hash TEXT NOT NULL,
  phase TEXT NOT NULL CHECK(phase IN ('reserved','dispatching','committed','no_write')),
  evidence TEXT
);
CREATE UNIQUE INDEX one_unresolved ON operations((1)) WHERE phase IN ('reserved','dispatching');
CREATE UNIQUE INDEX one_committed_reference ON operations(reference) WHERE phase='committed';
CREATE TABLE recoveries(
  operation TEXT PRIMARY KEY REFERENCES operations(operation),
  reviewer TEXT NOT NULL,
  evidence TEXT NOT NULL,
  previous_phase TEXT NOT NULL CHECK(previous_phase IN ('reserved','dispatching')),
  outcome TEXT NOT NULL CHECK(outcome IN ('committed','no_write')),
  basis TEXT NOT NULL CHECK(basis IN ('reservation_never_dispatched','exact_owner_readback','authoritative_terminal_no_write'))
);
CREATE TABLE admission(singleton INTEGER PRIMARY KEY CHECK(singleton=1),mode TEXT NOT NULL CHECK(mode IN ('active','quarantine')));
INSERT INTO admission VALUES (1,'active');
PRAGMA user_version=3;
"""

class Refused(Exception): pass

def require(condition,reason):
    if not condition: raise Refused(reason)

def tag(value):
    require(isinstance(value,str) and TAG.fullmatch(value),"invalid_opaque_tag")
    return value

def ticket_hash(value):
    return hashlib.sha256(tag(value).encode("ascii")).hexdigest()

def private_root(path):
    root=path.parent
    st=root.lstat()
    require(root.resolve()==root and stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid()
            and stat.S_IMODE(st.st_mode)==0o700,"unsafe_fixture_directory")

def initialize(path):
    path=Path(path);private_root(path)
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    os.close(fd)
    # Explicit initialization only; missing or corrupt stores cannot auto-reset.
    with contextlib.closing(sqlite3.connect(path,isolation_level=None)) as db:
        db.execute("PRAGMA journal_mode=DELETE")
        db.execute("PRAGMA synchronous=FULL")
        db.executescript("BEGIN IMMEDIATE;"+SCHEMA+"COMMIT;")
    fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try: os.fsync(fd)
    finally: os.close(fd)

@contextlib.contextmanager
def transaction(path):
    path=Path(path);private_root(path)
    s=path.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid()
            and stat.S_IMODE(s.st_mode)==0o600 and s.st_nlink==1,"unsafe_fixture_database")
    db=sqlite3.connect(path.as_uri()+"?mode=rw",uri=True,isolation_level=None,timeout=3)
    db.row_factory=sqlite3.Row
    try:
        require(db.execute("PRAGMA user_version").fetchone()[0]==3,"unsupported_schema")
        require(db.execute("PRAGMA journal_mode").fetchone()[0]=="delete","unexpected_journal_mode")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        admission=db.execute("SELECT singleton,mode FROM admission").fetchall()
        require([tuple(row) for row in admission]==[(1,"active")],"store_quarantined")
        yield db
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction: db.execute("ROLLBACK")
        raise
    finally: db.close()

def reserve(path,operation,actor,service,reference,proposal):
    # Tags are supplied only by a hypothetical trusted host adapter, never a
    # model/client-provided identity. The fixture has no authentication layer.
    for x in (operation,actor,reference,proposal): tag(x)
    require(service in SERVICES,"invalid_service")
    with transaction(path) as db:
        existing=db.execute("SELECT * FROM operations WHERE operation=?",(operation,)).fetchone()
        if existing:
            require(tuple(existing[x] for x in ("actor","service","reference","proposal"))==(actor,service,reference,proposal),"operation_identity_conflict")
            return {"status":existing["phase"],"dispatch_allowed":False}
        require(not db.execute("SELECT 1 FROM operations WHERE phase IN ('reserved','dispatching')").fetchone(),"unresolved_operation")
        require(not db.execute("SELECT 1 FROM operations WHERE reference=? AND phase='committed'",(reference,)).fetchone(),"reference_requires_owner_readback")
        require(db.execute("SELECT count(*) FROM operations").fetchone()[0]<10000,"ledger_capacity")
        ticket=secrets.token_hex(32)
        db.execute("INSERT INTO operations VALUES (?,?,?,?,?,?,'reserved',NULL)",(operation,actor,service,reference,proposal,ticket_hash(ticket)))
        return {"status":"reserved","dispatch_allowed":False,"ticket":ticket}

def claim(path,operation,actor,ticket):
    for x in (operation,actor): tag(x)
    digest=ticket_hash(ticket)
    with transaction(path) as db:
        result=db.execute("UPDATE operations SET phase='dispatching' WHERE operation=? AND actor=? AND ticket_hash=? AND phase='reserved'",(operation,actor,digest))
        require(result.rowcount==1,"dispatch_not_admitted")
        # COMMIT occurs before returning the only dispatch permission.
        return {"status":"dispatching","dispatch_allowed":True}

def cancel_before_dispatch(path,operation,actor,ticket):
    for x in (operation,actor):tag(x)
    digest=ticket_hash(ticket)
    with transaction(path) as db:
        result=db.execute("UPDATE operations SET phase='no_write' WHERE operation=? AND actor=? AND ticket_hash=? AND phase='reserved'",(operation,actor,digest))
        require(result.rowcount==1,"cancel_not_admitted")
        return {"status":"no_write","dispatch_allowed":False}

def record_verified_outcome(path,operation,actor,ticket,outcome,evidence):
    # The adapter MUST independently establish exact owner readback or definite
    # no-write evidence. This fixture cannot verify external evidence itself.
    for x in (operation,actor,evidence):tag(x)
    digest=ticket_hash(ticket)
    require(outcome in ("committed","no_write"),"unverified_outcome")
    with transaction(path) as db:
        result=db.execute("UPDATE operations SET phase=?, evidence=? WHERE operation=? AND actor=? AND ticket_hash=? AND phase='dispatching'",(outcome,evidence,operation,actor,digest))
        require(result.rowcount==1,"outcome_not_admitted")
        return {"status":outcome,"dispatch_allowed":False}

def status(path):
    with transaction(path) as db:
        rows=db.execute("SELECT phase,count(*) AS count FROM operations GROUP BY phase").fetchall()
        counts={row["phase"]:row["count"] for row in rows}
        return {"status":"observed","scope":"disposable_single_authority_fixture",
                "reserved":counts.get("reserved",0),"dispatching":counts.get("dispatching",0),
                "committed":counts.get("committed",0),"no_write":counts.get("no_write",0)}
