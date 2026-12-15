#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Independent owner-local scheduler watchdog, aggregate-only notifications."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
from work_ownership_observer import private_bytes, safe_dir, pinned, locked, publisher

OBSERVER_COMMIT="20244f4bafa856e177bbda382c02b0947c5c5276"
OBSERVER_SHA="0fe20dcaf2fd3692196051795ebdf2d03d7029bfc1fd18a5cadd7a89d59429f1"
LAUNCHER_SHA="6a6f0110c1948851e6ef3b382cfcda30270c2fe99fbdaf037d967c3978e71cf1"
ATTENTION=("unverified_state","timer_not_active_enabled","timer_stale","execution_overdue","service_failed","completion_unverified","observer_receipt_stale","delivery_uncertain","audit_unverified","timestamp_unverified","health_read_unverified")
MAX_GAP=2400
MIN_GAP=300
TEST_MESSAGE="Work ownership watchdog delivery test only. No observer failure is being reported."

def classify(result,code):
    if not isinstance(result,dict) or set(result)!={"status","reason","scope"} or result["scope"]!="observer_liveness_only":
        return "attention"
    if code==0 and result["status"]=="healthy" and result["reason"]=="scheduled_observer_fresh":
        return "healthy"
    if code==1 and result["status"]=="running" and result["reason"]=="execution_in_progress":
        return "running"
    return "attention"

def observe(home):
    try:
        launcher=home/".local/bin/gc-work-ownership-observer"
        source=home/".local/share/goreecloud/work-ownership"/OBSERVER_COMMIT/"work_ownership_observer.py"
        pinned(launcher,0o700,LAUNCHER_SHA)
        pinned(source,0o600,OBSERVER_SHA)
        p=subprocess.run([str(launcher),"--health"],capture_output=True,timeout=20)
        if len(p.stdout)>4096: return "attention"
        return classify(json.loads(p.stdout),p.returncode)
    except (OSError,ValueError,TypeError,subprocess.TimeoutExpired):
        return "attention"

def baseline():
    return {"schema":1,"state":"healthy","delivery":"baseline","streak":0,"observed_at":0}

def valid(s):
    return isinstance(s,dict) and set(s)=={"schema","state","delivery","streak","observed_at"} and type(s["schema"]) is int and s["schema"]==1 and s["state"] in ("healthy","attention") and s["delivery"] in ("baseline","delivered","uncertain") and type(s["streak"]) is int and 0<=s["streak"]<=2 and type(s["observed_at"]) is int and s["observed_at"]>=0

def load(root):
    try: s=json.loads(private_bytes(root/"watchdog.json",0o600,4096))
    except FileNotFoundError: return baseline()
    if not valid(s): raise ValueError("invalid watchdog state")
    return s

def save(root,s):
    if not valid(s): raise ValueError("invalid watchdog state")
    fd,tmp=tempfile.mkstemp(prefix=".watchdog-",dir=root)
    try:
        with os.fdopen(fd,"w") as f:
            os.fchmod(f.fileno(),0o600)
            json.dump(s,f,sort_keys=True,separators=(",",":")); f.write("\n");f.flush();os.fsync(f.fileno())
        os.replace(tmp,root/"watchdog.json")
        fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try: os.fsync(fd)
        finally: os.close(fd)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def route(root,observed,now,send):
    old=load(root)
    if observed not in ("healthy","attention","running") or type(now) is not int or now<=0 or now<old["observed_at"]:
        raise ValueError("invalid observation")
    # An in-flight observer execution is neither evidence of recovery nor failure.
    if observed=="running": return "running"
    # Do not turn repeated manual invocations into independent failure observations.
    if observed=="attention" and old["observed_at"] and now-old["observed_at"]<MIN_GAP:
        return "uncertain" if old["delivery"]=="uncertain" else "transient"
    streak=0 if observed=="healthy" else min(2,(old["streak"] if old["observed_at"] and now-old["observed_at"]<=MAX_GAP else 0)+1)
    target="healthy" if observed=="healthy" else ("attention" if streak==2 else old["state"])
    new={**old,"streak":streak,"observed_at":now}
    if target==old["state"]:
        save(root,new)
        return "uncertain" if old["delivery"]=="uncertain" else ("transient" if streak==1 else "unchanged")
    marker={**new,"state":target,"delivery":"uncertain"}
    save(root,marker)
    text=("Work ownership observer needs review: repeated scheduler or verification health failure. Review local diagnostics. This is not a duplication report." if target=="attention" else "Work ownership observer recovery: scheduler and verification health are fresh. This is not a data-uniqueness assertion.")
    try: outcome=send(text)
    except Exception: outcome="uncertain"
    if outcome=="delivered": save(root,{**marker,"delivery":"delivered"})
    elif outcome=="rejected": save(root,new)
    else: outcome="uncertain"
    return outcome

def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--test-delivery",action="store_true")
    a=p.parse_args()
    try:
        if os.getuid()==0: raise ValueError("owner only")
        home=Path.home(); root=home/".local/state/gc-work-ownership-watchdog"
        safe_dir(root); fd=locked(root)
        try:
            result=publisher(home)(TEST_MESSAGE) if a.test_delivery else route(root,observe(home),int(time.time()),lambda msg:publisher(home)(msg))
            print("gc-work-ownership-watchdog: "+result)
            return 0 if result in ("unchanged","delivered","running","transient") else 1
        finally: os.close(fd)
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        print("gc-work-ownership-watchdog: local qualification unavailable",file=sys.stderr);return 2
if __name__=="__main__": sys.exit(main())
