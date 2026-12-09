#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Guarded owner-local Vikunja task registration (non-distributed)."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import math
import os
import re
from pathlib import Path
import stat
import subprocess
import sys
import time

# The launcher pins this directory and invokes Python in isolated mode.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from work_ownership_audit import (
    Blocked, REF, collect, integer, normalized, native_uuid, owner_client, proposed_task, require, whitespace,
    collect_with_references as collect_native, PLANE_PREFIX, PLANE_REF,
)

MAX_RESPONSE = 8 * 1024 * 1024
WORKSPACE = "goreecloud"
VERSION = "0.3.0-dev"

def valid_request(project, ref, title, description, priority):
    require(integer(project) and project > 0 and isinstance(ref,str) and REF.fullmatch(ref)
            and isinstance(title,str) and 0 < len(title) <= 240 and bool(normalized(title))
            and not any(ord(c)<32 or 127<=ord(c)<=159 for c in title)
            and isinstance(description,str) and len(description)<=16000
            and not any(x.strip().casefold().startswith("reference:") for x in description.splitlines())
            and integer(priority) and 0<=priority<=5, "invalid_request")
    require(not ref.startswith(PLANE_PREFIX),"reference_namespace_reserved")
    return dict(project_id=project,reference=ref,title=title,description=description)

def collect_with_references(call,workspace):
    return collect_native(call,workspace)

def assert_execution_reference(inventory,reference):
    require(not reference.startswith(PLANE_PREFIX),"reference_namespace_reserved")
    require(not any(ref is not None and ref.casefold()==reference.casefold()
                    for _,ref in inventory["plane_external"].values()),"reference_owned_by_plane")

def existing_owner(inventory, request):
    assert_execution_reference(inventory,request["reference"])
    require(request["project_id"] in inventory["target_projects"], "target_not_verified")
    rows = inventory["records"]
    for markers in inventory.get("reference_declarations",{}).values():
        require(not any(ref.casefold()==request["reference"].casefold() and not canonical for ref,canonical in markers),"malformed_reference_marker")
    matches = [r for r in rows if r["service"]=="vikunja" and any(marker.casefold()==request["reference"].casefold() for marker in r["refs"])]
    require(len(matches)<=1,"reference_conflict")
    if not matches:
        return None
    row=matches[0]
    require(row["refs"].count(request["reference"])==1 and sum(marker.casefold()==request["reference"].casefold() for marker in row["refs"])==1,"malformed_reference_marker")
    require(row["project"]==request["project_id"],"reference_owned_by_other_project")
    # A legacy title may have belonged to a Plane milestone. Reuse the known
    # task; never create a second record merely because it was renamed.
    require(not any(r["service"]=="vikunja" and r["id"]!=row["id"]
                    and r["title"]==normalized(request["title"]) for r in rows),
            "title_conflict")
    return row["id"]

def admit(inventory, request):
    assert_execution_reference(inventory,request["reference"])
    require(bool(request["description"].strip()), "description_required")
    decision=proposed_task(inventory,request)
    require(decision.get("status")=="eligible","unexpected_preflight_result")
    # Audit records retain the stable marker in the normalized full description.
    # Compare again with the leading owner marker removed to catch short copies.
    body=normalized(request["description"])
    for r in inventory["records"]:
        if r["service"]!="vikunja":
            continue
        for ref in r["refs"]:
            prefix=normalized("Reference: "+ref)+" "
            if r["description"].startswith(prefix):
                require(r["description"][len(prefix):]!=body,"description_overlap")
    return decision

def snapshot_key(inventory):
    # Canonical in-memory comparison; no private record text written to disk.
    rows=[]
    for r in inventory["records"]:
        rows.append({**r,"paragraphs":sorted(r["paragraphs"]),"refs":sorted(r["refs"])})
    data={"records":sorted(rows,key=lambda r:(r["service"],str(r["id"]))),
          "plane_projects":inventory["plane_projects"],"vikunja_projects":inventory["vikunja_projects"],
          "target_projects":sorted(inventory["target_projects"]),
          "plane_external":inventory.get("plane_external",{}),
          "plane_targets":sorted(inventory.get("plane_targets",())),
          "reference_declarations":inventory.get("reference_declarations",{})}
    return hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=True).encode()).digest()

def safe_directory(root):
    s=root.lstat()
    require(stat.S_ISDIR(s.st_mode) and s.st_uid==os.getuid()
            and stat.S_IMODE(s.st_mode)==0o700,"insecure_registration_directory")

@contextmanager
def registration_lock(root):
    safe_directory(root)
    fd=os.open(root/"task-registration.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        s=os.fstat(fd)
        require(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid()
                and stat.S_IMODE(s.st_mode)==0o600 and s.st_nlink==1,"insecure_registration_lock")
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise Blocked("registration_busy") from None
        yield
    finally:
        os.close(fd)

class Pending:
    """A local durable fence; an ambiguous result requires explicit operator review."""
    def __init__(self,root):
        self.root=root
        self.path=root/"task-registration.pending.json"
    def present(self):
        try:
            s=self.path.lstat()
        except FileNotFoundError:
            return False
        require(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid()
                and stat.S_IMODE(s.st_mode)==0o600 and s.st_nlink==1,"insecure_pending_record")
        return True
    def sync_directory(self):
        fd=os.open(self.root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try: os.fsync(fd)
        finally: os.close(fd)
    def begin(self,request,priority):
        require(not self.present(),"pending_write_requires_review")
        # No title, description, auth data or remote response in the journal.
        data=json.dumps({"version":1,"project_id":request["project_id"],
                         "reference":request["reference"],
                         "request_sha256":hashlib.sha256(json.dumps(
                             [request,priority],sort_keys=True).encode()).hexdigest()}).encode()+b"\n"
        fd=os.open(self.path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"wb") as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        self.sync_directory()
    def finish(self):
        require(self.present(),"pending_record_missing")
        self.path.unlink()
        self.sync_directory()

def read_task(call, task_id, request, priority=None):
    require(integer(task_id) and task_id>0,"invalid_task_id")
    row=call("vikunja","get",f"tasks/{task_id}")
    require(isinstance(row,dict) and integer(row.get("id")) and row["id"]==task_id
            and integer(row.get("project_id")) and row["project_id"]==request["project_id"]
            and isinstance(row.get("description"),str)
            and ("Reference: "+request["reference"]) in row["description"].splitlines()
            and type(row.get("done")) is bool,"task_readback_mismatch")
    if priority is not None:
        require(row.get("title")==request["title"]
                and row["description"]=="Reference: "+request["reference"]+"\n"+request["description"]
                and integer(row.get("priority")) and row["priority"]==priority
                and row["done"] is False,"created_task_readback_mismatch")
    return row

def register(call, request, priority, apply, pending, workspace=WORKSPACE):
    # call only permits approved API routes in the live adapter. Hold the same
    # owner-local lock across collection, mutation and post-write verification.
    def get(service,path): return call(service,"get",path)
    first=collect_with_references(get,workspace)
    existing=existing_owner(first,request)
    if existing is not None:
        row=read_task(call,existing,request)
        return dict(status="existing",id=existing,project_id=request["project_id"],
                    reference=request["reference"],done=row["done"],
                    pending_review=pending.present(),atomic=False)
    require(not pending.present(),"pending_write_requires_review")
    admit(first,request)
    if not apply:
        return dict(status="would_create",project_id=request["project_id"],
                    reference=request["reference"],atomic=False)
    # The two snapshots mitigate observed changes, but do not provide CAS.
    second=collect_with_references(get,workspace)
    require(snapshot_key(first)==snapshot_key(second),"inventory_changed")
    require(existing_owner(second,request) is None,"inventory_changed")
    admit(second,request)
    # Independently verify destination still exists and is active before PUT.
    project=call("vikunja","get",f"projects/{request['project_id']}")
    require(isinstance(project,dict) and project.get("id")==request["project_id"]
            and project.get("is_archived") is False,"target_not_verified")
    pending.begin(request,priority)
    # No retry. If any step raises, leave the pending fence intact.
    body={"title":request["title"],"description":"Reference: "+request["reference"]+"\n"+request["description"],
          "priority":priority}
    result=call("vikunja","put",f"projects/{request['project_id']}/tasks",body)
    require(isinstance(result,dict),"ambiguous_creation_result")
    task_id=result.get("id")
    row=read_task(call,task_id,request,priority)
    third=collect_with_references(get,workspace)
    require(existing_owner(third,request)==task_id,"postwrite_reference_conflict")
    require(not any(r["service"]=="plane" and r["title"]==normalized(request["title"])
                    for r in third["records"]),"postwrite_title_conflict")
    # Re-evaluate the proposal after excluding only the newly created task:
    # this catches observed cross-service copied bodies as well as other titles.
    rest={**third,"records":[r for r in third["records"] if not
                            (r["service"]=="vikunja" and r["id"]==task_id)]}
    admit(rest,request)
    pending.finish()
    return dict(status="created",id=task_id,project_id=request["project_id"],
                reference=request["reference"],done=row["done"],pending_review=False,atomic=False)

def strict_service_json(raw):
    """Reject ambiguous object keys and non-JSON constants at every depth."""
    def unique(pairs):
        out = {}
        for key, value in pairs:
            key.encode("utf-8", errors="strict")
            if key in out:
                raise ValueError("duplicate provider key")
            out[key] = value
        return out
    def reject_constant(_):
        raise ValueError("nonfinite provider value")
    def finite_float(value):
        result = float(value)
        if not math.isfinite(result):
            raise ValueError("nonfinite provider value")
        return result
    result = json.loads(raw.decode("utf-8", errors="strict"),
                        object_pairs_hook=unique, parse_constant=reject_constant,
                        parse_float=finite_float)
    # Reject nested shapes beyond the provider contract without recursive walking.
    # Iterators keep the traversal's auxiliary memory bounded by depth.
    stack = [(iter((result,)), 0)]
    while stack:
        iterator, depth = stack[-1]
        try:
            value = next(iterator)
        except StopIteration:
            stack.pop()
            continue
        if isinstance(value, str):
            value.encode("utf-8", errors="strict")
        if isinstance(value, (dict, list)):
            if depth >= 32:
                raise ValueError("provider nesting limit")
            stack.append((iter(value.values() if isinstance(value, dict) else value), depth+1))
    return result

def live_client(client, budget=240, *, runner=subprocess.run,
                clock=time.monotonic, sleep=time.sleep):
    """Pace owner-local calls; retry only classified transient GET failures."""
    deadline=clock()+budget
    next_call=clock()
    def call(service,method,path,body=None):
        nonlocal next_call
        require(service in ("plane","vikunja"),"invalid_service")
        args=[client,service,method,path]
        if method=="put":
            require(service=="vikunja" and isinstance(path,str)
                    and re.fullmatch(r"projects/[1-9][0-9]{0,18}/tasks",path)
                    and body is not None,"invalid_write_route")
            args+=["--data-file","-","--apply"]
        else:
            require(method=="get" and body is None,"invalid_method")
        for attempt in range(2 if method=="get" else 1):
            delay=max(0,next_call-clock())
            require(deadline-clock()>delay,"registration_budget_exhausted")
            if delay:
                sleep(delay)
            remaining=deadline-clock()
            require(remaining>0,"registration_budget_exhausted")
            timed_out=False
            try:
                proc=runner(args,input=json.dumps(body).encode() if body is not None else None,
                            capture_output=True,timeout=min(25,remaining))
            except subprocess.TimeoutExpired:
                timed_out=True
            finally:
                next_call=clock()+0.65
            if timed_out:
                # subprocess.run kills and waits for its child on timeout.
                # Only a GET can be attempted again; never replay a PUT.
                if method=="get" and attempt==0 and deadline-clock()>16:
                    next_call=max(next_call,clock()+15)
                    continue
                raise Blocked("write_result_uncertain" if method=="put" else "service_read_timeout")
            if proc.returncode==0:
                require(len(proc.stdout)<=MAX_RESPONSE,"response_too_large")
                try:
                    return strict_service_json(proc.stdout)
                except (ValueError,UnicodeError,RecursionError):
                    raise Blocked("invalid_service_json") from None
            # Match only gc-work's sanitized terminal failure line; never
            # print response bodies or retry an uncertain write.
            lines=proc.stderr.decode("utf-8",errors="replace").splitlines()
            last=lines[-1] if lines else ""
            retryable=last in {
                f"gc-work: {service} GET: rate-limit HTTP 429; no further retry",
                *(f"gc-work: {service} GET: upstream HTTP {code}; no further retry"
                  for code in (502,503,504)),
            }
            if method=="get" and attempt==0 and retryable and deadline-clock()>16:
                next_call=max(next_call,clock()+15)
                continue
            raise Blocked("write_result_uncertain" if method=="put" else "service_read_failed")
    return call

def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version",action="version",version="gc-vikunja-task "+VERSION)
    parser.add_argument("--project",type=int,default=2)
    parser.add_argument("--ref",required=True)
    parser.add_argument("--title",required=True)
    parser.add_argument("--description",default="")
    parser.add_argument("--priority",type=int,choices=range(6),default=0)
    parser.add_argument("--apply",action="store_true")
    args=parser.parse_args()
    try:
        req=valid_request(args.project,args.ref,args.title,args.description,args.priority)
        root=Path.home()/".config/goreecloud/vikunja-cli"
        # Reuse the already enrolled helper's owner-private directory, no new credentials.
        with registration_lock(root):
            result=register(live_client(owner_client()),req,args.priority,args.apply,Pending(root))
        print(json.dumps(result,sort_keys=True))
        return 0
    except Blocked as e:
        print(json.dumps({"status":"blocked","reason":str(e)}),file=sys.stderr)
    except (OSError,ValueError,TypeError,UnicodeError,subprocess.TimeoutExpired,RecursionError):
        print(json.dumps({"status":"blocked","reason":"local_or_remote_failure_review_pending"}),file=sys.stderr)
    return 1

if __name__=="__main__":
    sys.exit(main())
