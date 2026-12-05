# SPDX-License-Identifier: Apache-2.0
import unittest
from work_ownership_audit import Blocked, collect, audit, proposed_task, plane_text, collect_with_references, native_audit, NATIVE_COUNTERS

P="11111111-1111-4111-8111-111111111111"
W="22222222-2222-4222-8222-222222222222"
LONG="Fictional checkpoint: "+("bounded source evidence and reviewed execution history "*4).strip()
def envelope(rows):
    return {"results":rows,"total_count":len(rows),"next_page_results":False,"prev_page_results":False}
def project(id):
    return {"id":id,"is_archived":False}
def task(id=7,project_id=1,title="Run a recovery fixture",description="Reference: EXEC-001\n"+LONG):
    return dict(id=id,project_id=project_id,title=title,description=description)
def fixture(tasks=None, plane_title="Recovery readiness", plane_body="<p>Project acceptance requirements</p>", mutate=None):
    rows=[task()] if tasks is None else tasks
    def call(service,path):
        if mutate:
            replacement=mutate(service,path)
            if replacement is not None: return replacement
        if service=="plane":
            if path=="workspaces/fictional/projects/": return envelope([{"id":P}])
            if path==f"workspaces/fictional/projects/{P}/work-items/":
                return envelope([{"id":W,"project":P,"name":plane_title,"description_html":plane_body}])
        elif path=="projects?page=1&per_page=50": return [project(-1),project(1),project(2)]
        elif path.startswith("projects/1/tasks?page=1&"): return [r for r in rows if r["project_id"]==1]
        elif path.startswith("projects/2/tasks?page=1&"): return [r for r in rows if r["project_id"]==2]
        raise AssertionError((service,path))
    return call
def request(**kw):
    return dict(dict(project_id=1,reference="EXEC-002",title="Verify isolated denial",description="Exercise synthetic denial behavior."),**kw)
class Tests(unittest.TestCase):
    def inv(self,**kw):
        return collect(fixture(**kw),"fictional")
    def assert_blocked(self,reason,fn):
        with self.assertRaisesRegex(Blocked,"^"+reason+"$"): fn()
    def test_clean_audit(self):
        x=audit(self.inv())
        self.assertEqual((x["plane_items"],x["vikunja_tasks"],x["matching_title_pairs"]),(1,1,0))
        self.assertFalse(x["atomic"])
    def test_copied_paragraph(self):
        x=audit(self.inv(plane_body="<p><strong>"+LONG+"</strong></p>"))
        self.assertEqual(x["long_paragraph_pairs"],1)
    def test_unicode_title(self):
        x=audit(self.inv(plane_title="ＲＵＮ—A recovery fixture"))
        self.assertEqual(x["matching_title_pairs"],1)
    def test_eligible(self):
        self.assertEqual(proposed_task(self.inv(),request())["status"],"eligible")
    def test_reference_reuse(self):
        r=proposed_task(self.inv(),request(reference="EXEC-001",title="Recovery readiness"))
        self.assertEqual((r["status"],r["task_id"]),("reuse",7))
    def test_global_reference_conflict(self):
        i=self.inv(tasks=[task(),task(8,2,title="Another task")])
        self.assertEqual(audit(i)["conflicting_reference_markers"],1)
        self.assert_blocked("reference_conflict",lambda:proposed_task(i,request(reference="EXEC-001")))
    def test_reference_other_project(self):
        i=self.inv(tasks=[task(project_id=2)])
        self.assert_blocked("reference_owned_by_other_project",lambda:proposed_task(i,request(reference="EXEC-001")))
    def test_cross_service_title(self):
        self.assert_blocked("title_conflict",lambda:proposed_task(self.inv(),request(title="Recovery readiness")))
    def test_cross_project_title(self):
        self.assert_blocked("title_conflict",lambda:proposed_task(self.inv(tasks=[task(project_id=2)]),request(title="Run a recovery fixture")))
    def test_copied_proposal(self):
        self.assert_blocked("description_overlap",lambda:proposed_task(self.inv(plane_body="<p>"+LONG+"</p>"),request(description=LONG)))
    def test_invalid_target(self):
        self.assert_blocked("target_not_verified",lambda:proposed_task(self.inv(),request(project_id=99)))
    def test_embedded_reference(self):
        self.assert_blocked("invalid_request",lambda:proposed_task(self.inv(),request(description="Reference: OTHER-001\ntext")))
    def test_incomplete_plane(self):
        def bad(s,p):
            if s=="plane": return dict(envelope([]),total_count=2,next_page_results=True)
        self.assert_blocked("incomplete_plane_inventory",lambda:collect(fixture(mutate=bad),"fictional"))
    def test_repeated_task_ids(self):
        self.assert_blocked("invalid_or_repeated_vikunja_id",lambda:self.inv(tasks=[task(),task()]))
    def test_bad_scope(self):
        def bad(s,p):
            if s=="vikunja" and p.startswith("projects/1/tasks?"): return [task(project_id=2)]
        self.assert_blocked("project_scope_mismatch",lambda:collect(fixture(mutate=bad),"fictional"))
    def test_unsafe_workspace(self):
        self.assert_blocked("invalid_workspace",lambda:collect(fixture(),"../other"))
    def test_no_private_text_in_audit(self):
        self.assertNotIn(LONG,str(audit(self.inv())))
    def test_full_page_requires_next_page(self):
        def bad(s,p):
            if s=="vikunja" and p.startswith("projects/1/tasks?"):
                return [task(id=x) for x in range(1,51)]
        self.assert_blocked("invalid_or_repeated_vikunja_id",lambda:collect(fixture(mutate=bad),"fictional"))
    def test_invalid_envelope(self):
        def bad(s,p):
            if s=="plane": return envelope([None])
        self.assert_blocked("invalid_inventory_shape",lambda:collect(fixture(mutate=bad),"fictional"))
    def native_inventory(self, tasks=None, sources=None):
        sources=sources or [(None,None)]
        def change(service,path):
            if service=="plane" and path.endswith("/work-items/"):
                rows=[{"id":"22222222-2222-4222-8222-"+f"{i+1:012d}","project":P,"name":"Planning milestone "+str(i),"description_html":"<p>Unique planning requirement "+str(i)+"</p>","external_source":source,"external_id":ref} for i,(source,ref) in enumerate(sources)]
                return envelope(rows)
        return collect_with_references(fixture(tasks=tasks,mutate=change),"fictional",strict=False)
    def test_native_clean(self):
        a=native_audit(self.native_inventory())
        self.assertEqual({k:a[k] for k in NATIVE_COUNTERS},{k:0 for k in NATIVE_COUNTERS})
    def test_native_external_duplicates_casefold(self):
        a=native_audit(self.native_inventory(sources=[("foreign","EXEC-001"),("other","exec-001")]))
        self.assertEqual(a["plane_external_reference_conflicts"],1)
        self.assertEqual(a["cross_service_reference_conflicts"],1)
        self.assertNotIn("EXEC-001",str(a))
    def test_native_reserved_and_disguised_markers(self):
        a=native_audit(self.native_inventory(tasks=[task(description="  rEfErEnCe : plane-test-001\nReference: PLANE-TEST-001\nA distinct task")]))
        self.assertEqual(a["reserved_vikunja_reference_markers"],2)
        self.assertEqual(a["malformed_vikunja_reference_markers"],2)
    def test_native_invalid_owned_identity(self):
        a=native_audit(self.native_inventory(sources=[("goreecloud-work-ownership",None),("goreecloud-work-ownership","wrong")]))
        self.assertEqual(a["invalid_plane_owned_references"],2)
    def test_native_legacy_marker_whitespace_collision(self):
        a=native_audit(self.native_inventory(tasks=[task(description="Reference:   EXEC-001  \nBody")],sources=[("foreign","exec-001")]))
        self.assertEqual(a["cross_service_reference_conflicts"],1)
        self.assertEqual(a["malformed_vikunja_reference_markers"],1)
    def test_native_blank_reference(self):
        a=native_audit(self.native_inventory(tasks=[task(description="Reference:  \nBody")]))
        self.assertEqual(a["malformed_vikunja_reference_markers"],1)
    def test_native_missing_external_fields_refused(self):
        self.assert_blocked("missing_plane_external_metadata",lambda:collect_with_references(fixture(),"fictional",strict=False))
    def test_plain_html(self):
        text,paragraphs=plane_text("<p>alpha &amp; <strong>beta</strong></p><p>gamma</p>")
        self.assertEqual(text,"alpha & beta gamma")
        self.assertEqual(paragraphs,["alpha & beta","gamma"])
if __name__=="__main__":
    unittest.main()
