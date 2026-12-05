#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Owner-local, read-only work-management audit and proposed-task preflight."""
import argparse
import collections
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import unicodedata
import uuid

MAX_ROWS = 2000
MAX_PAGES = 40
MAX_PROJECTS = 100
MAX_RESPONSE = 8 * 1024 * 1024
MAX_TEXT = 16 * 1024 * 1024
REF = re.compile(r"[A-Z0-9][A-Z0-9-]{2,79}")
WORKSPACE = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
PLANE_PREFIX="PLANE-"
PLANE_SOURCE="goreecloud-work-ownership"
PLANE_REF=re.compile(r"PLANE-[A-Z0-9][A-Z0-9-]{2,73}")
NATIVE_COUNTERS=("plane_external_reference_conflicts","cross_service_reference_conflicts","reserved_vikunja_reference_markers","invalid_plane_owned_references","malformed_vikunja_reference_markers")

class Blocked(Exception):
    """Only fixed, non-sensitive outcome codes may appear in this exception."""

def require(ok, reason):
    if not ok:
        raise Blocked(reason)

def integer(x):
    return type(x) is int

def normalized(s):
    return " ".join("".join(c if c.isalnum() else " " for c in
        unicodedata.normalize("NFKC", s).casefold()).split())

def whitespace(s):
    return " ".join(s.split())

class PlaneText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.paragraphs = []
        self.active = None
    def handle_starttag(self, tag, attrs):
        if tag == "p":
            self.active = []
        if tag in {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append(" ")
            if self.active is not None:
                self.active.append(" ")
    def handle_endtag(self, tag):
        if tag == "p" and self.active is not None:
            self.paragraphs.append(whitespace("".join(self.active)))
            self.active = None
        if tag in {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append(" ")
    def handle_data(self, data):
        self.parts.append(data)
        if self.active is not None:
            self.active.append(data)

def plane_text(value):
    parser = PlaneText()
    parser.feed(value)
    parser.close()
    return whitespace("".join(parser.parts)), parser.paragraphs

def title_text(row, key):
    value = row.get(key)
    require(isinstance(value, str) and 0 < len(value) <= 1024
            and bool(normalized(value)), "invalid_title")
    return value

def body_text(row, key):
    value = row.get(key)
    require(value is None or isinstance(value, str), "invalid_description")
    return value or ""

def native_uuid(value):
    require(isinstance(value, str), "invalid_plane_id")
    try:
        require(str(uuid.UUID(value)) == value, "invalid_plane_id")
    except ValueError:
        raise Blocked("invalid_plane_id") from None
    return value

def row_objects(rows):
    require(isinstance(rows, list) and all(isinstance(x, dict) for x in rows),
            "invalid_inventory_shape")
    return rows

def plane_rows(call, path, limit):
    result = call("plane", path)
    require(isinstance(result, dict), "invalid_plane_envelope")
    rows = row_objects(result.get("results"))
    require(integer(result.get("total_count")) and result["total_count"] == len(rows)
            and result.get("next_page_results") is False
            and result.get("prev_page_results") is False
            and len(rows) <= limit, "incomplete_plane_inventory")
    return rows

def vik_rows(call, path, limit, allow_virtual=False):
    seen, rows = set(), []
    for page in range(1, MAX_PAGES + 1):
        batch = row_objects(call("vikunja", f"{path}?page={page}&per_page=50"))
        require(len(batch) <= 50, "invalid_vikunja_page")
        for row in batch:
            id = row.get("id")
            require(integer(id) and (id > 0 or (allow_virtual and id < 0))
                    and id not in seen, "invalid_or_repeated_vikunja_id")
            seen.add(id)
            if id > 0:
                rows.append(row)
            require(len(seen) <= limit, "inventory_limit")
        if len(batch) < 50:
            return rows
    raise Blocked("incomplete_vikunja_inventory")

def collect(call, workspace):
    require(isinstance(workspace, str) and WORKSPACE.fullmatch(workspace), "invalid_workspace")
    pp = plane_rows(call, f"workspaces/{workspace}/projects/", MAX_PROJECTS)
    vp = vik_rows(call, "projects", MAX_PROJECTS, allow_virtual=True)
    records = []
    total = 0
    project_ids = set()
    native_ids = set()
    def append(service, id, project, title, body):
        nonlocal total
        total += len(title.encode("utf-8")) + len(body.encode("utf-8"))
        require(total <= MAX_TEXT and len(records) < MAX_ROWS, "inventory_limit")
        require((service, id) not in native_ids, "repeated_cross_project_id")
        native_ids.add((service, id))
        if service == "plane":
            text, paragraphs = plane_text(body)
            refs = []
        else:
            text, paragraphs = body, body.splitlines()
            refs = [line.removeprefix("Reference: ") for line in paragraphs
                    if line.startswith("Reference: ")]
        records.append({"service":service,"id":id,"project":project,
                        "title":normalized(title),"description":normalized(text),
                        "paragraphs":{whitespace(x) for x in paragraphs if len(whitespace(x)) >= 100},
                        "refs":refs})
    for project in pp:
        id = native_uuid(project.get("id"))
        require(id not in project_ids, "repeated_plane_project")
        project_ids.add(id)
        for item in plane_rows(call, f"workspaces/{workspace}/projects/{id}/work-items/", MAX_ROWS):
            require(item.get("project") == id, "project_scope_mismatch")
            append("plane",native_uuid(item.get("id")),id,title_text(item,"name"),
                   body_text(item,"description_html"))
    for project in vp:
        id = project["id"]
        for task in vik_rows(call, f"projects/{id}/tasks", MAX_ROWS):
            require(task.get("project_id") == id, "project_scope_mismatch")
            append("vikunja",task["id"],id,title_text(task,"title"),body_text(task,"description"))
    return {"records":records, "plane_projects":len(pp), "vikunja_projects":len(vp),
            "target_projects":{x["id"] for x in vp if x.get("is_archived") is False}}

def collect_with_references(call,workspace,strict=True):
    """Extend the existing collector with native Plane external identities."""
    native={}
    declarations={}
    targets=set()
    project_path=f"workspaces/{workspace}/projects/"
    def get(service,path):
        value=call(service,path)
        if service=="plane" and isinstance(value,dict) and isinstance(value.get("results"),list):
            for row in value["results"]:
                if not isinstance(row,dict): continue
                key=native_uuid(row.get("id"))
                if path==project_path:
                    if "archived_at" in row and "deleted_at" in row and row["archived_at"] is None and row["deleted_at"] is None:
                        targets.add(key)
                else:
                    require(key not in native,"repeated_plane_id")
                    require("external_source" in row and "external_id" in row,"missing_plane_external_metadata")
                    source,ref=row.get("external_source"),row.get("external_id")
                    require(source is None or isinstance(source,str),"invalid_external_source")
                    require(ref is None or isinstance(ref,str),"invalid_external_id")
                    if strict and source==PLANE_SOURCE:
                        require(isinstance(ref,str) and PLANE_REF.fullmatch(ref),"invalid_owned_reference")
                    native[key]=(source,ref)
        if service=="vikunja" and isinstance(value,list) and "/tasks?" in path:
            for row in value:
                if not isinstance(row,dict): continue
                body=row.get("description") or ""
                require(isinstance(body,str),"invalid_description")
                markers=[]
                for line in body.splitlines():
                    match=re.fullmatch(r"\s*reference\s*:\s*(.*?)\s*",line,re.IGNORECASE)
                    if match:
                        ref=match.group(1)
                        markers.append((ref,line=="Reference: "+ref))
                declarations[row.get("id")]=markers
        return value
    observed=collect(get,workspace)
    require(set(native)=={r["id"] for r in observed["records"] if r["service"]=="plane"},"incomplete_plane_metadata")
    return {**observed,"plane_external":native,"plane_targets":targets,"reference_declarations":declarations}

def native_audit(inventory):
    """Aggregate only; count visible identity conflicts without exporting identifiers."""
    base=audit(inventory)
    native=inventory["plane_external"]
    counts=collections.Counter(ref.casefold() for source,ref in native.values() if ref)
    task_refs=collections.Counter()
    reserved=malformed=0
    for r in inventory["records"]:
        if r["service"]!="vikunja": continue
        markers=inventory["reference_declarations"].get(r["id"],[])
        refs=[ref for ref,_ in markers]
        folded=collections.Counter(ref.casefold() for ref in refs if ref)
        task_refs.update(folded.keys())
        reserved+=sum(ref.upper().startswith(PLANE_PREFIX) for ref in refs)
        malformed+=sum(not canonical or not REF.fullmatch(ref) for ref,canonical in markers)
        malformed+=sum(n-1 for n in folded.values() if n>1)
    return {**base,
            "plane_external_reference_conflicts":sum(n>1 for n in counts.values()),
            "cross_service_reference_conflicts":len(counts.keys() & task_refs.keys()),
            "reserved_vikunja_reference_markers":reserved,
            "invalid_plane_owned_references":sum(source==PLANE_SOURCE and
                (not isinstance(ref,str) or not PLANE_REF.fullmatch(ref)) for source,ref in native.values()),
            "malformed_vikunja_reference_markers":malformed}

def audit(inventory):
    records = inventory["records"]
    plane = [r for r in records if r["service"] == "plane"]
    vik = [r for r in records if r["service"] == "vikunja"]
    refs = collections.defaultdict(set)
    for r in vik:
        for ref in r["refs"]:
            refs[ref].add(r["id"])
    return {
        "status":"observed", "scope":"visible_authorized_records", "atomic":False,
        "plane_projects":inventory["plane_projects"], "plane_items":len(plane),
        "vikunja_projects":inventory["vikunja_projects"], "vikunja_tasks":len(vik),
        "matching_title_pairs":sum(x["title"] == y["title"] for x in plane for y in vik),
        "identical_description_pairs":sum(bool(x["description"]) and x["description"] == y["description"]
                                          for x in plane for y in vik),
        "long_paragraph_pairs":sum(bool(x["paragraphs"] & y["paragraphs"]) for x in plane for y in vik),
        "conflicting_reference_markers":sum(len(ids)>1 for ids in refs.values())
    }

def proposed_task(inventory, request):
    require(isinstance(request, dict) and set(request)=={"project_id","reference","title","description"},
            "invalid_request")
    project, ref, title, body = (request[k] for k in ("project_id","reference","title","description"))
    require(integer(project) and project in inventory["target_projects"], "target_not_verified")
    require(isinstance(ref,str) and REF.fullmatch(ref) and isinstance(title,str) and 0<len(title)<=240
            and bool(normalized(title)) and not any(ord(c)<32 or ord(c)==127 for c in title)
            and isinstance(body,str) and 0<len(body)<=16000 and bool(body.strip())
            and not any(line.startswith("Reference: ") for line in body.splitlines()), "invalid_request")
    rows = inventory["records"]
    nt, nb = normalized(title), normalized(body)
    paragraphs = {whitespace(x) for x in body.splitlines() if len(whitespace(x))>=100}
    owners = [r for r in rows if r["service"]=="vikunja" and ref in r["refs"]]
    require(len(owners)<=1, "reference_conflict")
    if owners:
        owner = owners[0]
        require(owner["project"]==project, "reference_owned_by_other_project")
        require(not any(r["service"]=="vikunja" and r["id"]!=owner["id"]
                        and r["title"]==nt for r in rows), "title_conflict")
        return {"status":"reuse","reason":"existing_reference","task_id":owner["id"],"atomic":False}
    require(not any(r["title"]==nt for r in rows),"title_conflict")
    require(not any(r["description"]==nb or r["paragraphs"] & paragraphs for r in rows),
            "description_overlap")
    return {"status":"eligible","reason":"no_exact_conflict_observed","atomic":False}

def owner_client():
    path=Path.home()/".local/bin/gc-work"
    s=path.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o700,
            "unverified_owner_client")
    return str(path)

def live_call(client):
    def call(service,path):
        proc=subprocess.run([client,service,"get",path],capture_output=True,timeout=25)
        require(proc.returncode==0 and len(proc.stdout)<=MAX_RESPONSE,"service_read_failed")
        try:
            return json.loads(proc.stdout)
        except (ValueError,UnicodeError):
            raise Blocked("invalid_service_json") from None
    return call

def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace",required=True)
    p.add_argument("operation",choices=["audit","audit-native","check-task"])
    args=p.parse_args()
    try:
        request=None
        if args.operation=="check-task":
            raw=sys.stdin.buffer.read(65537)
            require(len(raw)<=65536,"request_limit")
            request=json.loads(raw)
        call=live_call(owner_client())
        if args.operation=="audit-native":
            result=native_audit(collect_with_references(call,args.workspace,strict=False))
        else:
            inventory=collect(call,args.workspace)
            result=audit(inventory) if args.operation=="audit" else proposed_task(inventory,request)
        print(json.dumps(result,sort_keys=True))
        return 0
    except Blocked as exc:
        print(json.dumps({"status":"blocked","reason":str(exc)}))
        return 1
    except (OSError,ValueError,TypeError,UnicodeError,subprocess.TimeoutExpired,RecursionError):
        print(json.dumps({"status":"blocked","reason":"invalid_input_or_read_failure"}))
        return 1

if __name__=="__main__":
    sys.exit(main())
