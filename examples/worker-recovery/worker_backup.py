"""Synthetic ledger snapshot and quarantine restore; never overwrite live state."""
import os
import sqlite3
import stat
import time
import tempfile
from contextlib import closing
from pathlib import Path
from worker_ledger import Unavailable

MAX_BYTES = 1024 * 1024

def private_dir(directory):
    p=Path(directory)
    s=p.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.getuid() or stat.S_IMODE(s.st_mode)!=0o700:
        raise Unavailable("private directory required")
    return p

def copy_database(source, destination, *, quarantine):
    # Both directories are trusted, private and distinct. Never replace a
    # database or use a caller-selected executable.
    info=source.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=0o600 or info.st_nlink!=1 or not 0<info.st_size<=MAX_BYTES:
        raise Unavailable("invalid private source")
    if source.parent.samefile(destination.parent):
        raise Unavailable("distinct private directories required")
    if destination.exists() or destination.is_symlink():
        raise Unavailable("destination exists")
    fd, name=tempfile.mkstemp(prefix=".worker-stage-",dir=destination.parent)
    os.close(fd)
    stage=Path(name)
    try:
        with closing(sqlite3.connect(source.absolute().as_uri()+"?mode=ro",uri=True,timeout=1)) as src, closing(sqlite3.connect(stage.absolute().as_uri()+"?mode=rw",uri=True,timeout=1)) as dst:
            src.execute("PRAGMA query_only=ON")
            if src.execute("PRAGMA page_count").fetchone()[0]*src.execute("PRAGMA page_size").fetchone()[0]>MAX_BYTES:
                raise Unavailable("database too large")
            deadline=time.monotonic()+3
            def progress(status,remaining,total):
                if time.monotonic()>deadline or total*src_page_size>MAX_BYTES:
                    raise Unavailable("snapshot bounds exceeded")
            src_page_size=src.execute("PRAGMA page_size").fetchone()[0]
            src.backup(dst,pages=16,progress=progress,sleep=0.025)
            if dst.execute("PRAGMA integrity_check").fetchall()!=[("ok",)]:
                raise Unavailable("snapshot integrity failed")
            if dst.execute("SELECT COUNT(*) FROM state WHERE id=1").fetchone()[0]!=1:
                raise Unavailable("state missing")
            dst.execute("SELECT COUNT(*) FROM starts").fetchone()
            # A recovered copy can be stale. It is deliberately inadmissible
            # until a separate future reconciliation procedure exists.
            if quarantine:
                dst.execute("UPDATE state SET boot='quarantine-restore' WHERE id=1")
                dst.commit()
        with stage.open("rb") as f: os.fsync(f.fileno())
        # Publish exclusively only after quarantine is committed. A crash
        # before publication cannot leave an admissible recovery database.
        os.link(stage,destination,follow_symlinks=False)
        stage.unlink()
        dir_fd=os.open(destination.parent,os.O_RDONLY|os.O_DIRECTORY)
        try: os.fsync(dir_fd)
        finally: os.close(dir_fd)
    except (sqlite3.Error,OSError,Unavailable):
        raise Unavailable("snapshot unavailable") from None
    finally:
        stage.unlink(missing_ok=True)

def snapshot(source_dir, backup_dir):
    source=private_dir(source_dir)/"worker.sqlite3"
    # Snapshot itself is quarantined: it cannot be renamed into active state
    # without passing future reconciliation. Preserve lease and launch history.
    destination=private_dir(backup_dir)/"worker.snapshot.sqlite3"
    copy_database(source,destination,quarantine=True)

def restore_quarantined(backup_dir, recovery_dir):
    source=private_dir(backup_dir)/"worker.snapshot.sqlite3"
    destination=private_dir(recovery_dir)/"worker.sqlite3"
    copy_database(source,destination,quarantine=True)
