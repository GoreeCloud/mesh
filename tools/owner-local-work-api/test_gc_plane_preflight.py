#!/usr/bin/env python3
import importlib.machinery,importlib.util,pathlib,sys,tempfile
from unittest.mock import patch
from types import SimpleNamespace
p=pathlib.Path(__file__).with_name("gc-plane-preflight")
l=importlib.machinery.SourceFileLoader("preflight",str(p));spec=importlib.util.spec_from_loader(l.name,l);m=importlib.util.module_from_spec(spec);l.exec_module(m)
P="00000000-0000-4000-8000-000000000001";I="00000000-0000-4000-8000-000000000002";W="example"
project={"id":P,"archived_at":None,"deleted_at":None,"is_member":True}
item={"id":I,"project":P,"external_source":m.SOURCE,"external_id":"PLANE-OLD","name":"Existing","description_html":"<p>Existing body</p>","updated_at":"x","archived_at":None,"deleted_at":None,"is_draft":False}
def env(r):return {"total_count":len(r),"next_page_results":False,"prev_page_results":False,"results":r}
def call(path):
 assert path.startswith("workspaces/"+W+"/")
 if path.endswith("/projects/"):return env([project])
 if path.endswith("/work-items/"):return env([item])
 if path.endswith("/"+I+"/"):return item
 raise AssertionError(path)
def req(ref="PLANE-NEW",title="New distinct",desc="Different body"):
 return m.request(P,ref,"requirement",title,desc)
def pf(r):return m.preflight(call,r,W,lambda:None)
def check(fn,reason):
 try:fn()
 except m.Blocked as e:assert str(e)==reason,(str(e),reason)
 else:raise AssertionError(reason)
assert pf(req())["write_enabled"] is False
assert pf(req("PLANE-OLD","Existing"))["status"]=="reuse_candidate"
check(lambda:pf(req(title="Existing")),"title_conflict")
check(lambda:pf(req(desc="Existing body")),"description_overlap")
check(lambda:m.rows({**env([item]),"next_page_results":True},20),"incomplete_inventory")
check(lambda:m.collect(lambda path:env([project]) if path.endswith("/projects/") else env([item,item]),W),"duplicate_or_wrong_project")
check(lambda:m.preflight(call,req(),W,lambda:(_ for _ in ()).throw(m.Blocked("pending_write_requires_review"))),"pending_write_requires_review")
check(lambda:m.request(P,"PLANE-NEW","requirement","x","Reference: fake"),"embedded_reference")
check(lambda:m.plan(((),(P,),()),req()),"target_not_verified")
check(lambda:m.collect(call,"../escape"),"invalid_workspace")
for field in ("is_draft","archived_at","deleted_at","updated_at","external_id"):
 check(lambda:m.collect(lambda path:env([project]) if path.endswith("/projects/") else env([{k:v for k,v in item.items() if k!=field}]),W),"missing_external_or_lifecycle_metadata")
check(lambda:m.plan(m.collect(lambda path:env([{**project,"is_member":False}]) if path.endswith("/projects/") else env([item]),W),req()),"target_not_verified")
check(lambda:m.plan(m.collect(lambda path:env([project]) if path.endswith("/projects/") else env([{**item,"is_draft":True}]),W),req("PLANE-OLD","Existing")),"reference_conflict")
n=[0]
def changed(path):
 if path.endswith("/projects/"):n[0]+=1;return env([project])
 return env([{**item,"updated_at":str(n[0])}])
check(lambda:m.preflight(changed,req(),W,lambda:None),"inventory_changed")
with tempfile.TemporaryDirectory() as d:
 root=pathlib.Path(d);(root/".local/bin").mkdir(parents=True);(root/".local/state").mkdir()
 c=root/".local/bin/gc-work";c.write_text("synthetic, never executed");c.chmod(0o700)
 with patch.object(m.Path,"home",return_value=root):
  times=[];state=[0.0]
  def clock():return state[0]
  def sleep(n):state[0]+=n
  def runner(*a,**kw):times.append(clock());return SimpleNamespace(returncode=0,stdout=b"{}",stderr=b"")
  client=m.client(clock,sleep,runner)
  for i in range(81):client("test")
  assert all(b-a>=1.5 for a,b in zip(times,times[1:])) and times[-1]==120.0
  def throttle(*a,**kw):return SimpleNamespace(returncode=1,stdout=b"",stderr=b"gc-work: plane GET: rate-limit HTTP 429; no further retry")
  check(lambda:m.client(clock,sleep,throttle)("test"),"provider_rate_limited")
  # Expired work cannot return a successful advisory response.
  state[0]=0.0
  def late_runner(*a,**kw):
   state[0]=240.0
   return SimpleNamespace(returncode=0,stdout=b"{}",stderr=b"")
  check(lambda:m.client(clock,sleep,late_runner)("test"),"scan_deadline")
  state[0]=0.0
  def late_decode(*a,**kw):
   state[0]=240.0
   return {}
  with patch.object(m.json,"loads",side_effect=late_decode):
   check(lambda:m.client(clock,sleep,runner)("test"),"scan_deadline")
  state[0]=0.0; budgets=[]
  def bounded_runner(*a,**kw):
   budgets.append(kw["timeout"])
   return SimpleNamespace(returncode=0,stdout=b"{}",stderr=b"")
  client=m.client(clock,sleep,bounded_runner)
  state[0]=239.75
  assert client("test")=={} and budgets==[0.25]
  check(lambda:client("test"),"scan_deadline")
  assert budgets==[0.25]
  with m.scan_lock():
   try:
    with m.scan_lock():raise AssertionError("overlapping lock")
   except m.Blocked as e:assert str(e)=="scan_busy"
  m.inspect_fence()
  fence=root/".config/goreecloud/plane-cli/task-registration.pending.json";fence.parent.mkdir(parents=True);fence.touch()
  check(m.inspect_fence,"pending_write_requires_review")
print("Synthetic planner, lifecycle, pacing, exclusion and deadline checks passed")
