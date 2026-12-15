# SPDX-License-Identifier: Apache-2.0
"""Disposable ledger backup/restore: quarantine is permanent in this fixture."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import tempfile
import time

from work_operation_ledger import SCHEMA, private_root, require, tag, TAG

MAX_BYTES=32*1024*1024
MAX_ROWS=10000
FIELDS={"schema","bytes","sha256","checkpoint","unresolved"}
MODES=("active","quarantine")

def private_read(path):
    path=Path(path);private_root(path)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as stream:
        st=os.fstat(stream.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid()
                and stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1
                and 0<st.st_size<=MAX_BYTES,"unsafe_snapshot")
        raw=stream.read(MAX_BYTES+1)
        require(len(raw)==st.st_size and len(raw)<=MAX_BYTES,"snapshot_size_changed")
        return raw

def schema_rows(db):
    return db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name").fetchall()

def expected_schema():
    with contextlib.closing(sqlite3.connect(":memory:")) as db:
        db.executescript(SCHEMA)
        return schema_rows(db)

def inspect(db,mode):
    require(db.execute("PRAGMA user_version").fetchone()[0]==3,"unsupported_schema")
    require(schema_rows(db)==expected_schema(),"unexpected_schema")
    require(db.execute("PRAGMA page_count").fetchone()[0]*db.execute("PRAGMA page_size").fetchone()[0]<=MAX_BYTES,"database_size_limit")
    require(db.execute("PRAGMA integrity_check(1)").fetchall()==[("ok",)],"integrity_failure")
    require(db.execute("PRAGMA foreign_key_check").fetchone() is None,"foreign_key_failure")
    require(db.execute("SELECT singleton,mode FROM admission").fetchall()==[(1,mode)],"admission_mode_unverified")
    rows=db.execute("SELECT operation,actor,service,reference,proposal,ticket_hash,phase,evidence FROM operations ORDER BY operation LIMIT ?",(MAX_ROWS+1,)).fetchall()
    receipts=db.execute("SELECT operation,reviewer,evidence,previous_phase,outcome,basis FROM recoveries ORDER BY operation LIMIT ?",(MAX_ROWS+1,)).fetchall()
    require(len(rows)<=MAX_ROWS and len(receipts)<=MAX_ROWS,"ledger_capacity")
    indexed={r[0]:r for r in rows}
    unresolved=0
    for op,actor,service,ref,proposal,ticket,phase,evidence in rows:
        for value in (op,actor,ref,proposal,ticket):tag(value)
        require(service in ("plane","vikunja") and phase in ("reserved","dispatching","committed","no_write"),"invalid_operation")
        if phase in ("reserved","dispatching"):
            unresolved+=1;require(evidence is None,"invalid_operation_evidence")
        elif phase=="committed":tag(evidence)
        elif evidence is not None:tag(evidence)
    require(unresolved<=1,"multiple_unresolved")
    for op,reviewer,evidence,previous,outcome,basis in receipts:
        for value in (op,reviewer,evidence):tag(value)
        require(op in indexed and indexed[op][6:]==(outcome,evidence),"receipt_outcome_mismatch")
        require((previous,outcome,basis) in (("reserved","no_write","reservation_never_dispatched"),("dispatching","committed","exact_owner_readback"),("dispatching","no_write","authoritative_terminal_no_write")),"invalid_recovery_receipt")
    # This is an opaque logical digest for a separately held trusted checkpoint,
    # not proof of recency or a signature. Never expose the underlying rows.
    digest=hashlib.sha256(json.dumps([rows,receipts],separators=(",",":"),ensure_ascii=True).encode()).hexdigest()
    return {"checkpoint":digest,"unresolved":unresolved}

def reject_sidecars(path):
    require(not any(os.path.lexists(str(path)+s) for s in ("-journal","-wal","-shm")),"unverified_sidecar")

def snapshot(path):
    path=Path(path);private_root(path)
    st=path.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid()
            and stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1
            and 0<st.st_size<=MAX_BYTES,"unsafe_source")
    # No recovery of a hot journal from a read-only snapshot operation.
    reject_sidecars(path)
    memory=sqlite3.connect(":memory:",isolation_level=None)
    try:
        with contextlib.closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,isolation_level=None,timeout=3)) as source:
            source.execute("PRAGMA trusted_schema=OFF")
            source.execute("BEGIN")
            before=inspect(source,"active")
            deadline=time.monotonic()+5
            def progress(status,remaining,total):
                require(time.monotonic()<deadline and total*source.execute("PRAGMA page_size").fetchone()[0]<=MAX_BYTES,"snapshot_limit")
            source.backup(memory,pages=64,progress=progress,sleep=0.01)
            source.execute("ROLLBACK")
        require(inspect(memory,"active")==before,"snapshot_changed")
        # Do not create even a temporary active database on disk.
        memory.execute("UPDATE admission SET mode='quarantine' WHERE singleton=1")
        require(inspect(memory,"quarantine")==before,"snapshot_changed")
        return memory,before
    except BaseException:
        memory.close();raise

def publish(path,raw):
    path=Path(path);private_root(path)
    require(not os.path.lexists(path),"destination_exists")
    reject_sidecars(path)
    require(0<len(raw)<=MAX_BYTES,"snapshot_size_limit")
    fd,tmp=tempfile.mkstemp(prefix=".quarantined-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            os.fchmod(stream.fileno(),0o600)
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
        # No replacement, including existing symlinks; only a quarantined image
        # may reach this function from the reviewed backup/restore paths.
        os.link(tmp,path,follow_symlinks=False)
        os.unlink(tmp)
        directory=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(directory)
        finally:os.close(directory)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    require(private_read(path)==raw,"published_snapshot_mismatch")

def backup(source,destination):
    db,info=snapshot(source)
    try:
        raw=db.serialize()
        manifest={"schema":3,"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest(),**info}
        publish(destination,raw)
        return manifest
    finally:db.close()

def manifest_valid(value):
    return isinstance(value,dict) and set(value)==FIELDS and type(value["schema"]) is int and value["schema"]==3 and type(value["bytes"]) is int and 0<value["bytes"]<=MAX_BYTES and isinstance(value["sha256"],str) and TAG.fullmatch(value["sha256"]) and isinstance(value["checkpoint"],str) and TAG.fullmatch(value["checkpoint"]) and type(value["unresolved"]) is int and 0<=value["unresolved"]<=1

def restore(source,destination,expected_manifest,current_checkpoint=None):
    # The expected manifest must be obtained independently from a trusted
    # custodian. This fixture provides integrity, not origin authentication.
    require(manifest_valid(expected_manifest),"invalid_expected_manifest")
    if current_checkpoint is not None:tag(current_checkpoint)
    raw=private_read(source);reject_sidecars(source)
    require(len(raw)==expected_manifest["bytes"] and hashlib.sha256(raw).hexdigest()==expected_manifest["sha256"],"backup_integrity_failure")
    with contextlib.closing(sqlite3.connect(":memory:",isolation_level=None)) as db:
        db.deserialize(raw)
        db.execute("PRAGMA trusted_schema=OFF")
        info=inspect(db,"quarantine")
        require(all(info[k]==expected_manifest[k] for k in info),"manifest_state_mismatch")
    # Equality is not sufficient proof that all original writers are excluded.
    freshness="unknown" if current_checkpoint is None else ("matches_checkpoint" if current_checkpoint==info["checkpoint"] else "checkpoint_mismatch")
    publish(destination,raw)
    return {"status":"quarantined","dispatch_allowed":False,"freshness":freshness,"unresolved":info["unresolved"]}

def checkpoint(path):
    db,info=snapshot(path)
    db.close()
    return info["checkpoint"]
