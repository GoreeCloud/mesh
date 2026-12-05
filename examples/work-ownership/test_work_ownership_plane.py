# SPDX-License-Identifier: Apache-2.0
from pathlib import Path
import tempfile
import unittest
from work_ownership_plane import (
    Blocked, SOURCE, Pending, preflight, registration_lock, request_value,
)
P="11111111-1111-4111-8111-111111111111"
W="22222222-2222-4222-8222-222222222222"
Q="33333333-3333-4333-8333-333333333333"
REF="PLANE-FIXTURE-001"
LONG="Fictional acceptance: "+("reviewed isolated recovery and source validation "*5).strip()
def envelope(rows): return dict(results=rows,total_count=len(rows),next_page_results=False,prev_page_results=False)
def item(id=W,project=P,source=None,ref=None,title="Release readiness",body="<p>Project acceptance requirements</p>"):
    return dict(id=id,project=project,name=title,description_html=body,external_source=source,external_id=ref)
def req(**kw):
    values=dict(project=P,reference=REF,kind="milestone",title="Recovery acceptance",description="Define measurable release acceptance.")
    values.update(kw)
    return request_value(**values)
class Fake:
    def __init__(self):
        self.plane=[item()]
        self.tasks=[dict(id=7,project_id=1,title="Run isolated tests",description="Reference: EXEC-001\nPreviously observed work")]
        self.projects=[dict(id=P,archived_at=None,deleted_at=None),dict(id=Q,archived_at=None,deleted_at=None)]
        self.collections=0
        self.change=False
        self.fail=False
        self.bad_readback=False
        self.methods=[]
    def call(self,service,method,path):
        self.methods.append(method)
        assert method=="get","write route not allowed"
        if service=="plane":
            if self.fail: raise Blocked("service_read_failed")
            if path=="workspaces/goreecloud/projects/":
                self.collections+=1
                if self.change and self.collections==2: self.plane[0]["external_id"]="changed"
                return envelope(self.projects)
            if path.endswith("/work-items/"):
                return envelope([r.copy() for r in self.plane if r["project"]==path.split("/")[3]])
            if "/work-items/" in path:
                r=next(r.copy() for r in self.plane if r["id"]==path.split("/")[-2])
                if self.bad_readback: r["external_id"]="wrong"
                return r
        if service=="vikunja":
            if path.startswith("projects?"): return [dict(id=1,is_archived=False)]
            if path.startswith("projects/1/tasks?"): return self.tasks
        raise AssertionError((service,method,path))
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        self.pending=Pending(self.root); self.f=Fake()
    def tearDown(self): self.tmp.cleanup()
    def check(self,request=None):
        with registration_lock(self.root): return preflight(self.f.call,request or req(),self.pending)
    def refuse(self,reason,fn):
        with self.assertRaisesRegex(Blocked,"^"+reason+"$"): fn()
    def test_eligible_never_write(self):
        r=self.check(); self.assertEqual(r["status"],"eligible"); self.assertFalse(r["write_enabled"])
        self.assertEqual(self.f.collections,2); self.assertEqual(set(self.f.methods),{"get"})
    def test_existing_reference(self):
        self.f.plane=[item(source=SOURCE,ref=REF)]
        self.assertEqual(self.check()["work_item_id"],W)
    def test_existing_reference_pending_readonly(self):
        self.f.plane=[item(source=SOURCE,ref=REF)]
        self.pending.begin(dict(project_id=1,reference="EXEC-002",title="A",description="B"),0)
        self.assertTrue(self.check()["pending_review"])
    def test_readback_mismatch(self):
        self.f.plane=[item(source=SOURCE,ref=REF)]; self.f.bad_readback=True
        self.refuse("work_item_readback_mismatch",self.check)
    def test_cross_service_reference(self):
        self.f.tasks[0]["description"]="Reference: "+REF+"\nWork"
        self.refuse("reference_owned_by_vikunja",self.check)
    def test_cross_service_title(self):
        self.refuse("title_conflict",lambda:self.check(req(title="ＲＵＮ—isolated tests")))
    def test_legacy_plane_title_blocked(self):
        self.refuse("title_conflict",lambda:self.check(req(title="Release readiness")))
    def test_short_execution_copy(self):
        self.refuse("description_overlap",lambda:self.check(req(description="Previously observed work")))
    def test_long_copy(self):
        self.f.tasks[0]["description"]+="\n"+LONG
        self.refuse("description_overlap",lambda:self.check(req(description=LONG+"\nAdditional scope")))
    def test_cross_project_reference(self):
        self.f.plane=[item(project=Q,source=SOURCE,ref=REF)]
        self.refuse("reference_owned_by_other_project",self.check)
    def test_other_external_source(self):
        self.f.plane=[item(source="other",ref=REF)]
        self.refuse("external_reference_conflict",self.check)
    def test_duplicate_owned_reference(self):
        self.f.plane=[item(source=SOURCE,ref=REF),item(id="44444444-4444-4444-8444-444444444444",project=Q,source=SOURCE,ref=REF)]
        self.refuse("reference_conflict",self.check)
    def test_changed_metadata(self):
        self.f.change=True; self.refuse("inventory_changed",self.check)
    def test_pending_fence(self):
        self.pending.begin(dict(project_id=1,reference="EXEC-002",title="A",description="B"),0)
        self.refuse("pending_write_requires_review",self.check)
    def test_shared_lock(self):
        with registration_lock(self.root): self.refuse("registration_busy",self.check)
    def test_archived_project(self):
        self.f.projects[0]["archived_at"]="fictional"
        self.refuse("target_not_verified",self.check)
    def test_unavailable_plane(self):
        self.f.fail=True; self.refuse("service_read_failed",self.check)
    def test_reference_namespace(self):
        self.refuse("invalid_request",lambda:req(reference="EXEC-001"))
    def test_no_embedded_reference(self):
        self.refuse("embedded_reference",lambda:req(description="Reference: EXEC-001\nOther"))
    def test_case_insensitive_cross_service_marker(self):
        self.f.tasks[0]["description"]="Reference: "+REF.lower()+"\nWork"
        self.refuse("reference_owned_by_vikunja",self.check)
    def test_reuse_with_foreign_case_collision(self):
        self.f.plane=[item(source=SOURCE,ref=REF),item(id="44444444-4444-4444-8444-444444444444",project=Q,source="other",ref=REF.lower())]
        self.refuse("external_reference_conflict",self.check)
    def test_missing_active_project_metadata(self):
        del self.f.projects[0]["archived_at"]
        self.refuse("target_not_verified",self.check)
    def test_noncanonical_task_marker_conflict(self):
        self.f.tasks[0]["description"]="  reference : "+REF+"  \nBody"
        self.refuse("reference_owned_by_vikunja",self.check)
    def test_disguised_marker(self):
        self.refuse("embedded_reference",lambda:req(description="  REFERENCE: EXEC-001"))
    def test_invalid_owned_marker(self):
        self.f.plane=[item(source=SOURCE,ref="invalid")]
        self.refuse("invalid_owned_reference",self.check)
if __name__=="__main__": unittest.main()
