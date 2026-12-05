#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only Plane planning admission using the shared ownership registration lock."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import subprocess

sys.path.insert(0,str(Path(__file__).resolve().parent))
from work_ownership_audit import (
    Blocked, collect, normalized, native_uuid, owner_client, require, whitespace,
)
from work_ownership_registration import (
    Pending, registration_lock, live_client, snapshot_key,
)

SOURCE="goreecloud-work-ownership"
PLANE_REF=re.compile(r"PLANE-[A-Z0-9][A-Z0-9-]{2,73}")
KINDS=("milestone","requirement")
WORKSPACE="goreecloud"

def request_value(project,reference,kind,title,description):
    native_uuid(project)
    require(isinstance(reference,str) and PLANE_REF.fullmatch(reference)
            and kind in KINDS and isinstance(title,str) and 0<len(title)<=240
            and bool(normalized(title)) and not any(ord(c)<32 or 127<=ord(c)<=159 for c in title)
            and isinstance(description,str) and 0<len(description)<=16000
            and bool(normalized(description)), "invalid_request")
    require(not any(x.strip().startswith("Reference: ") for x in description.splitlines()),
            "embedded_reference")
    return dict(project_id=project,reference=reference,kind=kind,title=title,description=description)

def inventory(call,workspace=WORKSPACE):
    # Reuse the existing bounded collector. Retain only metadata needed for
    # Plane-owned registration identities, not a second inventory or database.
    native={}
    targets=set()
    project_path=f"workspaces/{workspace}/projects/"
    def get(service,path):
        value=call(service,"get",path)
        if service=="plane" and isinstance(value,dict) and isinstance(value.get("results"),list):
            for row in value["results"]:
                if not isinstance(row,dict):
                    continue
                if path==project_path:
                    if row.get("archived_at") is None and row.get("deleted_at") is None:
                        targets.add(native_uuid(row.get("id")))
                else:
                    key=native_uuid(row.get("id"))
                    require(key not in native,"repeated_plane_id")
                    source=row.get("external_source")
                    ref=row.get("external_id")
                    require(source is None or isinstance(source,str),"invalid_external_source")
                    require(ref is None or isinstance(ref,str),"invalid_external_id")
                    if source==SOURCE:
                        require(isinstance(ref,str) and PLANE_REF.fullmatch(ref),"invalid_owned_reference")
                    native[key]=(source,ref)
        return value
    observed=collect(get,workspace)
    require(set(native)=={r["id"] for r in observed["records"] if r["service"]=="plane"},
            "incomplete_plane_metadata")
    return observed,native,targets

def plan(observed,native,targets,request):
    require(request["project_id"] in targets,"target_not_verified")
    ref=request["reference"]; title=normalized(request["title"]); desc=normalized(request["description"])
    paragraphs={whitespace(x) for x in request["description"].splitlines() if len(whitespace(x))>=100}
    rows=observed["records"]
    matches=[r for r in rows if r["service"]=="plane" and native[r["id"]]==(SOURCE,ref)]
    require(len(matches)<=1,"reference_conflict")
    # A stable identifier must never acquire a second service owner.
    require(not any(ref in r["refs"] for r in rows if r["service"]=="vikunja"),
            "reference_owned_by_vikunja")
    if matches:
        row=matches[0]
        require(row["project"]==request["project_id"],"reference_owned_by_other_project")
        require(not any(r["title"]==title for r in rows if
                        (r["service"],r["id"])!=("plane",row["id"])),"title_conflict")
        return {"status":"reuse","reason":"existing_plane_reference","work_item_id":row["id"],"atomic":False}
    # Never take over another integration's external ID or a legacy record.
    require(not any(external_id==ref for _,external_id in native.values()),"external_reference_conflict")
    require(not any(r["title"]==title for r in rows),"title_conflict")
    for r in rows:
        require(r["description"]!=desc and not r["paragraphs"]&paragraphs,"description_overlap")
        if r["service"]=="vikunja":
            for marker in r["refs"]:
                prefix=normalized("Reference: "+marker)+" "
                if r["description"].startswith(prefix):
                    require(r["description"][len(prefix):]!=desc,"description_overlap")
    return {"status":"eligible","reason":"no_exact_conflict_observed","atomic":False}

def preflight(call,request,pending,workspace=WORKSPACE):
    first=inventory(call,workspace)
    result=plan(*first,request)
    if result["status"]=="reuse":
        id=result["work_item_id"]
        row=call("plane","get",f"workspaces/{workspace}/projects/{request['project_id']}/work-items/{id}/")
        require(isinstance(row,dict) and row.get("id")==id
                and row.get("project")==request["project_id"]
                and row.get("external_source")==SOURCE and row.get("external_id")==request["reference"],
                "work_item_readback_mismatch")
        return {**result,"pending_review":pending.present()}
    require(not pending.present(),"pending_write_requires_review")
    second=inventory(call,workspace)
    require(snapshot_key(first[0])==snapshot_key(second[0])
            and first[1:]==second[1:],"inventory_changed")
    require(plan(*second,request)==result,"inventory_changed")
    # No live POST: the installed Plane version's external-ID create/readback,
    # API authorization and distributed writer coordination are not qualified.
    return {**result,"write_enabled":False,"pending_review":False}

def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project",required=True)
    p.add_argument("--ref",required=True)
    p.add_argument("--kind",required=True,choices=KINDS)
    p.add_argument("--title",required=True)
    p.add_argument("--description",required=True)
    a=p.parse_args()
    try:
        req=request_value(a.project,a.ref,a.kind,a.title,a.description)
        root=Path.home()/".config/goreecloud/vikunja-cli"
        with registration_lock(root):
            result=preflight(live_client(owner_client()),req,Pending(root))
        print(json.dumps(result,sort_keys=True))
        return 0
    except Blocked as e:
        print(json.dumps({"status":"blocked","reason":str(e)}),file=sys.stderr)
    except (OSError,ValueError,TypeError,UnicodeError,subprocess.TimeoutExpired,RecursionError):
        print(json.dumps({"status":"blocked","reason":"local_or_remote_failure"}),file=sys.stderr)
    return 1
if __name__=="__main__":
    sys.exit(main())
