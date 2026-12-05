#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Owner-local work ownership monitor; aggregate state and fixed transition alerts."""
import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import time
import types

AUDIT_SHA="969f38e4947dac63e65980a034377e054bedb26bc80a7ed686c975c6c101e910"
PUBLISHER_SHA="fa83a570513d129724b3a9ac72596bf1669f4b7e648dcea54b5ee026134ce650"
COUNTERS=("matching_title_pairs","identical_description_pairs","long_paragraph_pairs","conflicting_reference_markers","plane_external_reference_conflicts","cross_service_reference_conflicts","reserved_vikunja_reference_markers","invalid_plane_owned_references","malformed_vikunja_reference_markers")
SIZES=("plane_projects","plane_items","vikunja_projects","vikunja_tasks")
FLAGS=("overlap","pending","unverified")
MESSAGES={
    "overlap":"exact overlap or reference conflict detected",
    "pending":"registration outcome requires owner review",
    "unverified":"repeated audit verification failure",
}
TEST_MESSAGE="Work ownership monitoring delivery test only. No duplication or outage is being reported."
MAX_AGE=5400
MAX_BYTES=65536

def private_bytes(path,mode,limit=MAX_BYTES):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        s=os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or stat.S_IMODE(s.st_mode)!=mode or s.st_nlink!=1 or s.st_size>limit:
            raise ValueError("unsafe local file")
        data=f.read(limit+1)
        if len(data)>limit: raise ValueError("oversized local file")
        return data

def safe_dir(root):
    s=root.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.getuid() or stat.S_IMODE(s.st_mode)!=0o700 or root.resolve()!=root:
        raise ValueError("unsafe local directory")

def pinned(path,mode,digest):
    data=private_bytes(path,mode)
    if hashlib.sha256(data).hexdigest()!=digest: raise ValueError("unreviewed dependency")
    return data

def validate_audit(raw):
    keys={"status","scope","atomic",*COUNTERS,*SIZES}
    if not isinstance(raw,dict) or set(raw)!=keys or raw["status"]!="observed" or raw["scope"]!="visible_authorized_records" or raw["atomic"] is not False:
        raise ValueError("unverified audit")
    if any(type(raw[k]) is not int or not 0<=raw[k]<=4000000 for k in COUNTERS+SIZES):
        raise ValueError("invalid counters")
    if not raw["plane_projects"] or not raw["vikunja_projects"]:
        raise ValueError("unverified empty project scope")
    return any(raw[k]>0 for k in COUNTERS)

def observed(home):
    path=Path(__file__).resolve().parent/"work_ownership_audit.py"
    try:
        pinned(path,0o600,AUDIT_SHA)
        p=subprocess.run(["/usr/bin/python3","-I","-B",str(path),"--workspace","goreecloud","audit-native"],
                         capture_output=True,timeout=90,
                         env={"HOME":str(home),"PATH":"/usr/bin:/bin","LANG":"C.UTF-8"})
        if p.returncode or len(p.stdout)>4096: return None
        return validate_audit(json.loads(p.stdout))
    except (OSError,ValueError,TypeError,subprocess.TimeoutExpired):
        return None

def pending_status(home):
    root=home/".config/goreecloud/vikunja-cli"
    try:
        safe_dir(root)
        # A marker during an active registration is not an abandoned write.
        # Observe it only while the registration helper's shared lock is held.
        fd=os.open(root/"task-registration.lock",os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        try:
            lock=os.fstat(fd)
            if not stat.S_ISREG(lock.st_mode) or lock.st_uid!=os.getuid() or stat.S_IMODE(lock.st_mode)!=0o600 or lock.st_nlink!=1:
                return None
            fcntl.flock(fd,fcntl.LOCK_SH|fcntl.LOCK_NB)
            path=root/"task-registration.pending.json"
            try: s=path.lstat()
            except FileNotFoundError: return False
            # No content or identifiers from pending marker are collected.
            if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or stat.S_IMODE(s.st_mode)!=0o600 or s.st_nlink!=1:
                return None
            return True
        finally: os.close(fd)
    except (OSError,ValueError):
        return None

def valid_state(s):
    return isinstance(s,dict) and set(s)=={"schema","latched","delivery","failures","checked_at"} and type(s["schema"]) is int and s["schema"]==1 and isinstance(s["latched"],list) and all(x in FLAGS for x in s["latched"]) and s["latched"]==[f for f in FLAGS if f in s["latched"]] and s["delivery"] in ("baseline","delivered","uncertain") and type(s["failures"]) is int and 0<=s["failures"]<=2 and type(s["checked_at"]) is int and s["checked_at"]>=0

def baseline():
    return {"schema":1,"latched":[],"delivery":"baseline","failures":0,"checked_at":0}

def load(root):
    try: data=private_bytes(root/"transition.json",0o600,4096)
    except FileNotFoundError: return baseline()
    s=json.loads(data)
    if not valid_state(s): raise ValueError("invalid state")
    return s

def save(root,state):
    if not valid_state(state): raise ValueError("invalid state")
    fd,tmp=tempfile.mkstemp(prefix=".ownership-",dir=root)
    try:
        with os.fdopen(fd,"w") as f:
            os.fchmod(f.fileno(),0o600)
            json.dump(state,f,sort_keys=True,separators=(",",":")); f.write("\n"); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,root/"transition.json")
        fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try: os.fsync(fd)
        finally: os.close(fd)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def transition(old, overlap, pending, now):
    if (overlap is not None and type(overlap) is not bool) or (pending is not None and type(pending) is not bool) or type(now) is not int or now<=0:
        raise ValueError("invalid observation")
    if now<old["checked_at"]: raise ValueError("clock reversed")
    flags=set(old["latched"])
    for flag, value in (("overlap",overlap),("pending",pending)):
        if value is True: flags.add(flag)
        elif value is False: flags.discard(flag)
    failure=overlap is None or pending is None
    # A long gap breaks the failure streak. An existing unverified condition is
    # kept until a successful observation, rather than treating absence as clear.
    prior=old["failures"] if old["checked_at"] and now-old["checked_at"]<=MAX_AGE else 0
    streak=min(2,prior+1) if failure else 0
    if failure:
        # Never announce full recovery while either observation is unknown.
        flags.update(old["latched"])
        if streak>=2: flags.add("unverified")
    else: flags.discard("unverified")
    return {**old,"latched":[f for f in FLAGS if f in flags],"failures":streak,"checked_at":now}

def message(flags):
    if not flags: return "Work ownership recovery: verified audit is clear; no pending registration marker."
    return "Work ownership attention: "+"; ".join(MESSAGES[x] for x in flags)+". Review owner-local diagnostics."

def route(root, overlap, pending, now, send):
    old=load(root)
    new=transition(old,overlap,pending,now)
    if new["latched"]==old["latched"]:
        save(root,new)
        return "uncertain" if old["delivery"]=="uncertain" else ("transient" if new["failures"] else "unchanged")
    # Persist the changed alert latch before delivery; unknown outcome is never
    # retried automatically for the same state. Rejection may retry next run.
    marker={**new,"delivery":"uncertain"}
    save(root,marker)
    try: outcome=send(message(new["latched"]))
    except Exception: outcome="uncertain"
    if outcome=="delivered": save(root,{**marker,"delivery":"delivered"})
    elif outcome=="rejected": save(root,{**new,"latched":old["latched"],"delivery":old["delivery"]})
    else: outcome="uncertain"
    return outcome

def publisher(home):
    # Reuse the existing source-pinned private NTFY publishing function, which
    # verifies local credential ownership, uses loopback, denies redirects and
    # checks the exact acknowledgment. Never read or copy its credential here.
    path=home/".local/bin/gc-work-notify"
    data=pinned(path,0o700,PUBLISHER_SHA)
    module=types.ModuleType("reviewed_work_publisher")
    module.__file__=str(path)
    exec(compile(data,str(path),"exec"),module.__dict__)
    return module.publish

def locked(root):
    fd=os.open(root/"transition.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        s=os.fstat(fd)
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or stat.S_IMODE(s.st_mode)!=0o600 or s.st_nlink!=1:
            raise ValueError("unsafe lock")
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        return fd
    except BaseException:
        os.close(fd)
        raise

TIMER_UNIT="goreecloud-work-ownership-observer.timer"
SERVICE_UNIT="goreecloud-work-ownership-observer.service"
HEARTBEAT_MAX_AGE=2700

def timestamp(value):
    if not isinstance(value,str) or not value.endswith(" UTC"):
        raise ValueError("unverified timestamp")
    return int(dt.datetime.strptime(value,"%a %Y-%m-%d %H:%M:%S UTC").replace(tzinfo=dt.timezone.utc).timestamp())

def health_result(state,timer,service,now):
    def result(status,reason):
        return {"status":status,"reason":reason,"scope":"observer_liveness_only"}
    if not valid_state(state) or type(now) is not int or now<=0:
        return result("attention","unverified_state")
    if timer.get("ActiveState")!="active" or timer.get("UnitFileState")!="enabled":
        return result("attention","timer_not_active_enabled")
    try:
        last=timestamp(timer.get("LastTriggerUSec"))
        following=timestamp(timer.get("NextElapseUSecRealtime"))
        if not 0<=now-last<=HEARTBEAT_MAX_AGE or not 0<=following-now<=HEARTBEAT_MAX_AGE:
            return result("attention","timer_stale")
        active=service.get("ActiveState")
        if active in ("activating","active","deactivating"):
            started=timestamp(service.get("ExecMainStartTimestamp"))
            if 0<=now-started<=120:
                return result("running","execution_in_progress")
            return result("attention","execution_overdue")
        if active!="inactive" or service.get("Result")!="success" or service.get("ExecMainStatus")!="0":
            return result("attention","service_failed")
        exited=timestamp(service.get("ExecMainExitTimestamp"))
        if not last<=exited<=now:
            return result("attention","completion_unverified")
        if not last<=state["checked_at"]<=now or now-state["checked_at"]>HEARTBEAT_MAX_AGE:
            return result("attention","observer_receipt_stale")
        if state["delivery"]=="uncertain":
            return result("attention","delivery_uncertain")
        if state["failures"] or "unverified" in state["latched"]:
            return result("attention","audit_unverified")
        return result("healthy","scheduled_observer_fresh")
    except (ValueError,TypeError,OverflowError):
        return result("attention","timestamp_unverified")

def systemd_fields(unit,keys):
    p=subprocess.run(["/usr/bin/systemctl","--user","show",unit,*[a for k in keys for a in ("-p",k)]],
                     capture_output=True,text=True,timeout=8,
                     env={**os.environ,"LC_ALL":"C","TZ":"UTC"})
    if p.returncode or len(p.stdout)>4096:
        raise ValueError("systemd read failed")
    fields={}
    for line in p.stdout.splitlines():
        key,sep,value=line.partition("=")
        if not sep or key not in keys or key in fields:
            raise ValueError("invalid systemd output")
        fields[key]=value
    if set(fields)!=set(keys):
        raise ValueError("incomplete systemd output")
    return fields

def health(root):
    # Read existing scheduler and state independently; no network or mutation.
    try:
        timer=systemd_fields(TIMER_UNIT,("ActiveState","UnitFileState","LastTriggerUSec","NextElapseUSecRealtime"))
        service=systemd_fields(SERVICE_UNIT,("ActiveState","Result","ExecMainStatus","ExecMainStartTimestamp","ExecMainExitTimestamp"))
        return health_result(load(root),timer,service,int(time.time()))
    except (OSError,ValueError,TypeError,subprocess.TimeoutExpired):
        return {"status":"attention","reason":"health_read_unverified","scope":"observer_liveness_only"}

def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--test-delivery",action="store_true")
    mode.add_argument("--health",action="store_true")
    args=p.parse_args()
    try:
        if os.getuid()==0: raise ValueError("owner only")
        home=Path.home()
        root=home/".local/state/gc-work-ownership-observer"
        safe_dir(root)
        if args.health:
            status=health(root)
            print(json.dumps(status,sort_keys=True))
            return 0 if status["status"]=="healthy" else 1
        fd=locked(root)
        try:
            if args.test_delivery:
                outcome=publisher(home)(TEST_MESSAGE)
            else:
                # Lazy publisher evaluation: healthy baseline never needs a credential.
                outcome=route(root,observed(home),pending_status(home),int(time.time()),lambda msg:publisher(home)(msg))
            print("gc-work-ownership-observer: "+outcome)
            return 0 if outcome in ("unchanged","delivered","transient") else 1
        finally: os.close(fd)
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        print("gc-work-ownership-observer: local qualification unavailable",file=sys.stderr)
        return 2
if __name__=="__main__":
    sys.exit(main())
