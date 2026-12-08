# SPDX-License-Identifier: Apache-2.0
import json
import os
from pathlib import Path
import tempfile
import unittest
import subprocess
from unittest import mock
from work_ownership_registration import (
    Blocked, Pending, register, registration_lock, valid_request, live_client, MAX_RESPONSE,
)

P="11111111-1111-4111-8111-111111111111"
W="22222222-2222-4222-8222-222222222222"
LONG="Fictional evidence: "+("reviewed isolated recovery and source validation "*5).strip()
def envelope(rows):
    return dict(results=rows,total_count=len(rows),next_page_results=False,prev_page_results=False)
def task(id=7,project=1,title="Existing task",ref="EXEC-001",desc="Previously observed work",priority=0):
    return dict(id=id,project_id=project,title=title,description="Reference: "+ref+"\n"+desc,priority=priority,done=False)
def request(**kwargs):
    return dict(dict(project_id=1,reference="EXEC-002",title="Run denial fixtures",description="Exercise an isolated refusal case."),**kwargs)
class Fake:
    def __init__(self):
        self.tasks=[task()]
        self.plane=[dict(id=W,project=P,name="Release readiness",description_html="<p>Project acceptance requirements</p>",external_id=None,external_source=None)]
        self.writes=0
        self.collections=0
        self.fail_write=False
        self.fail_readback=False
        self.fail_plane=False
        self.change_second=False
        self.conflict_after=False
        self.archive_destination=False
    def call(self,service,method,path,body=None):
        if method=="put":
            self.writes+=1
            self.tasks.append(dict(id=8,project_id=1,done=False,**body))
            if self.conflict_after: self.tasks.append(task(9,2,ref="EXEC-002"))
            if self.fail_write: raise Blocked("write_result_uncertain")
            return {"id":8}
        if service=="plane":
            if self.fail_plane: raise Blocked("service_read_failed")
            if path=="workspaces/goreecloud/projects/":
                self.collections+=1
                if self.change_second and self.collections==2:
                    self.plane[0]["description_html"]="<p>Changed scope</p>"
                return envelope([dict(id=P)])
            if path==f"workspaces/goreecloud/projects/{P}/work-items/": return envelope(self.plane)
        elif path=="projects?page=1&per_page=50": return [dict(id=1,is_archived=False),dict(id=2,is_archived=False)]
        elif path.startswith("projects/1/tasks?"): return [r.copy() for r in self.tasks if r["project_id"]==1]
        elif path.startswith("projects/2/tasks?"): return [r.copy() for r in self.tasks if r["project_id"]==2]
        elif path=="projects/1": return dict(id=1,is_archived=self.archive_destination)
        elif path.startswith("tasks/"):
            id=int(path.split("/")[-1])
            row=next(r.copy() for r in self.tasks if r["id"]==id)
            if self.fail_readback and id==8: row["priority"]=5
            return row
        raise AssertionError((service,method,path))
class Tests(unittest.TestCase):
    def setUp(self):
        self.dir=tempfile.TemporaryDirectory()
        self.root=Path(self.dir.name)
        self.pending=Pending(self.root)
        self.fake=Fake()
    def tearDown(self):
        self.dir.cleanup()
    def run_reg(self,req=None,apply=False,priority=0):
        with registration_lock(self.root):
            return register(self.fake.call,req or request(),priority,apply,self.pending)
    def refused(self,reason,fn):
        with self.assertRaisesRegex(Blocked,"^"+reason+"$"): fn()
    def test_existing_no_description_legacy_title(self):
        result=self.run_reg(request(reference="EXEC-001",description="",title="Release readiness"),True)
        self.assertEqual((result["status"],result["id"],self.fake.writes),("existing",7,0))
    def test_dry_run(self):
        self.assertEqual(self.run_reg()["status"],"would_create")
        self.assertEqual(self.fake.writes,0)
        self.assertFalse(self.pending.present())
    def test_create_and_reuse(self):
        r=self.run_reg(apply=True,priority=3)
        self.assertEqual((r["status"],r["id"],self.fake.writes),("created",8,1))
        self.assertFalse(self.pending.present())
        self.assertEqual(self.run_reg(apply=True)["status"],"existing")
        self.assertEqual(self.fake.writes,1)
    def test_missing_body(self):
        self.refused("description_required",lambda:self.run_reg(request(description=""),True))
        self.assertEqual(self.fake.writes,0)
    def test_cross_service_title(self):
        self.refused("title_conflict",lambda:self.run_reg(request(title="ＲＥＬＥＡＳＥ—readiness"),True))
        self.assertEqual(self.fake.writes,0)
    def test_cross_project_reference(self):
        self.fake.tasks=[task(project=2)]
        self.refused("reference_owned_by_other_project",lambda:self.run_reg(request(reference="EXEC-001"),True))
    def test_duplicate_reference(self):
        self.fake.tasks.append(task(9,2))
        self.refused("reference_conflict",lambda:self.run_reg(request(reference="EXEC-001"),True))
    def test_cross_project_title(self):
        self.fake.tasks.append(task(9,2,title="Run denial fixtures",ref="OTHER-001"))
        self.refused("title_conflict",lambda:self.run_reg(apply=True))
    def test_short_task_body_copy(self):
        self.refused("description_overlap",lambda:self.run_reg(request(description="Previously observed work"),True))
    def test_plane_paragraph_copy(self):
        self.fake.plane[0]["description_html"]="<p>"+LONG+"</p>"
        self.refused("description_overlap",lambda:self.run_reg(request(description=LONG),True))
    def test_unavailable_plane(self):
        self.fake.fail_plane=True
        self.refused("service_read_failed",lambda:self.run_reg(apply=True))
        self.assertEqual(self.fake.writes,0)
    def test_changed_inventory(self):
        self.fake.change_second=True
        self.refused("inventory_changed",lambda:self.run_reg(apply=True))
        self.assertEqual(self.fake.writes,0)
    def test_archived_destination(self):
        self.fake.archive_destination=True
        self.refused("target_not_verified",lambda:self.run_reg(apply=True))
        self.assertEqual(self.fake.writes,0)
    def test_ambiguous_write_fences_later_creation(self):
        self.fake.fail_write=True
        self.refused("write_result_uncertain",lambda:self.run_reg(apply=True))
        self.assertTrue(self.pending.present())
        self.assertEqual(self.run_reg(apply=True)["pending_review"],True)
        self.refused("pending_write_requires_review",lambda:self.run_reg(request(reference="EXEC-003",title="Another action"),True))
        self.assertEqual(self.fake.writes,1)
    def test_readback_mismatch_preserves_fence(self):
        self.fake.fail_readback=True
        self.refused("created_task_readback_mismatch",lambda:self.run_reg(apply=True))
        self.assertTrue(self.pending.present())
    def test_postwrite_conflict_preserves_fence(self):
        self.fake.conflict_after=True
        self.refused("reference_conflict",lambda:self.run_reg(apply=True))
        self.assertTrue(self.pending.present())
        self.assertEqual(self.fake.writes,1)
    def test_same_host_lock(self):
        with registration_lock(self.root):
            self.refused("registration_busy",lambda:self.run_reg(apply=True))
        self.assertEqual(self.fake.writes,0)
    def test_unsafe_lock_symlink(self):
        (self.root/"task-registration.lock").symlink_to(self.root/"other")
        with self.assertRaises(OSError): self.run_reg()
    def test_pending_symlink_refused(self):
        self.pending.path.symlink_to(self.root/"other")
        self.refused("insecure_pending_record",lambda:self.run_reg())
    def test_marker_contains_no_raw_description(self):
        self.pending.begin(request(description="fictional sensitive detail"),0)
        self.assertNotIn("fictional sensitive detail",self.pending.path.read_text())
        self.assertEqual(self.pending.path.stat().st_mode & 0o777,0o600)
        self.assertEqual(set(json.loads(self.pending.path.read_text())),{"version","project_id","reference","request_sha256"})
    def test_reserved_plane_namespace(self):
        self.refused("reference_namespace_reserved",lambda:valid_request(1,"PLANE-FIXTURE-001","Action","Body",0))
        self.refused("reference_namespace_reserved",lambda:self.run_reg(request(reference="PLANE-FIXTURE-001"),True))
        self.assertEqual(self.fake.writes,0)
    def test_legacy_plane_external_identity(self):
        self.fake.plane[0].update(external_source="other",external_id="exec-002")
        self.refused("reference_owned_by_plane",lambda:self.run_reg(apply=True))
        self.assertEqual(self.fake.writes,0)
    def test_existing_task_conflicting_plane_identity(self):
        self.fake.plane[0].update(external_source="other",external_id="EXEC-001")
        self.refused("reference_owned_by_plane",lambda:self.run_reg(request(reference="EXEC-001")))
    def test_changed_external_metadata_before_write(self):
        original=self.fake.call
        def call(service,method,path,body=None):
            if service=="plane" and path=="workspaces/goreecloud/projects/" and self.fake.collections==1:
                self.fake.plane[0].update(external_source="other",external_id="unrelated")
            return original(service,method,path,body)
        self.fake.call=call
        self.refused("inventory_changed",lambda:self.run_reg(apply=True))
        self.assertEqual(self.fake.writes,0)
    def test_postwrite_plane_reference_conflict_fences(self):
        original=self.fake.call
        def call(service,method,path,body=None):
            result=original(service,method,path,body)
            if method=="put": self.fake.plane[0].update(external_source="other",external_id="EXEC-002")
            return result
        self.fake.call=call
        self.refused("reference_owned_by_plane",lambda:self.run_reg(apply=True))
        self.assertTrue(self.pending.present())
        self.assertEqual(self.fake.writes,1)
    def test_case_variant_legacy_reference_refused(self):
        self.fake.tasks[0]["description"]="Reference: exec-002\nOld work"
        self.refused("malformed_reference_marker",lambda:self.run_reg(apply=True))
        self.assertEqual(self.fake.writes,0)
    def test_repeated_reference_marker_refused(self):
        self.fake.tasks[0]["description"]+="\nReference: EXEC-001"
        self.refused("malformed_reference_marker",lambda:self.run_reg(request(reference="EXEC-001"),True))
    def test_disguised_embedded_reference(self):
        self.refused("invalid_request",lambda:valid_request(1,"EXEC-002","Action","  rEfErEnCe: OTHER-001",0))
    def test_missing_plane_metadata_refused(self):
        del self.fake.plane[0]["external_id"]
        self.refused("missing_plane_external_metadata",lambda:self.run_reg(apply=True))
        self.assertEqual(self.fake.writes,0)
    def test_noncanonical_legacy_reference_refused(self):
        self.fake.tasks[0]["description"]="  rEfErEnCe : EXEC-002  \nOld work"
        self.refused("malformed_reference_marker",lambda:self.run_reg(apply=True))
        self.assertEqual(self.fake.writes,0)
    def test_validation(self):
        self.refused("invalid_request",lambda:valid_request(1,"EXEC-002","Action","Reference: OTHER-001",0))
        self.refused("invalid_request",lambda:valid_request(True,"EXEC-002","Action","A",0))
        self.refused("invalid_request",lambda:valid_request(1,"EXEC-002","Action\x85","A",0))
class LiveClientRetryTests(unittest.TestCase):
    def test_get_process_failure_retries_once(self):
        fail=subprocess.CompletedProcess([],1,b"",b"fictional failure")
        ok=subprocess.CompletedProcess([],0,b'{"id":7}',b"")
        with mock.patch("work_ownership_registration.subprocess.run",side_effect=[fail,ok]) as run, mock.patch("work_ownership_registration.time.sleep") as sleep:
            self.assertEqual(live_client("synthetic")("vikunja","get","tasks/7"),{"id":7})
            self.assertEqual(run.call_count,2)
            self.assertEqual(run.call_args_list[0].args,run.call_args_list[1].args)
            sleep.assert_called_once_with(0.25)
    def test_get_timeout_retries_once(self):
        timeout=subprocess.TimeoutExpired(["synthetic"],25)
        ok=subprocess.CompletedProcess([],0,b'{"id":7}',b"")
        with mock.patch("work_ownership_registration.subprocess.run",side_effect=[timeout,ok]) as run, mock.patch("work_ownership_registration.time.sleep"):
            self.assertEqual(live_client("synthetic")("vikunja","get","tasks/7"),{"id":7})
            self.assertEqual(run.call_count,2)
    def test_get_exhaustion_refuses(self):
        fail=subprocess.CompletedProcess([],1,b"",b"")
        with mock.patch("work_ownership_registration.subprocess.run",return_value=fail) as run, mock.patch("work_ownership_registration.time.sleep"):
            with self.assertRaisesRegex(Blocked,"^service_read_failed$"):
                live_client("synthetic")("plane","get","workspaces/goreecloud/projects/")
            self.assertEqual(run.call_count,2)
    def test_put_never_retries(self):
        for result in [subprocess.CompletedProcess([],1,b"",b""),subprocess.TimeoutExpired(["synthetic"],25)]:
            with self.subTest(result=type(result).__name__), mock.patch("work_ownership_registration.subprocess.run",side_effect=[result]) as run, mock.patch("work_ownership_registration.time.sleep") as sleep:
                with self.assertRaisesRegex(Blocked,"^write_result_uncertain$"):
                    live_client("synthetic")("vikunja","put","projects/1/tasks",{"title":"fixture"})
                run.assert_called_once()
                sleep.assert_not_called()
    def test_bad_json_and_oversize_never_retry(self):
        for body, reason in [(b'not JSON',"invalid_service_json"),(b"x"*(MAX_RESPONSE+1),"service_read_failed")]:
            with self.subTest(reason=reason), mock.patch("work_ownership_registration.subprocess.run",return_value=subprocess.CompletedProcess([],0,body,b"")) as run, mock.patch("work_ownership_registration.time.sleep") as sleep:
                with self.assertRaisesRegex(Blocked,"^"+reason+"$"):
                    live_client("synthetic")("vikunja","get","tasks/7")
                run.assert_called_once()
                sleep.assert_not_called()
    def test_ambiguous_provider_json_never_retried(self):
        for body in (b'{"id":7,"id":8}', b'{"nested":{"id":7,"\\u0069d":8}}',
                     b'{"id":NaN}', b'{"id":Infinity}', b'{"id":-Infinity}', b'{"id":1e999}',
                     b'{"id":"\xff"}', b'['*2000+b'0'+b']'*2000):
            for method, path, payload in (("get","tasks/7",None),
                                          ("put","projects/1/tasks",{"title":"fixture"})):
                with self.subTest(method=method,body=body[:24]), mock.patch("work_ownership_registration.subprocess.run",return_value=subprocess.CompletedProcess([],0,body,b"")) as run, mock.patch("work_ownership_registration.time.sleep") as sleep:
                    with self.assertRaisesRegex(Blocked,"^invalid_service_json$"):
                        live_client("synthetic")("vikunja",method,path,payload)
                    run.assert_called_once()
                    sleep.assert_not_called()
    def test_noncanonical_write_routes_refused_before_spawn(self):
        for path in ("projects/0/tasks", "projects/01/tasks", "projects/../tasks",
                     "projects/1/other/tasks", "projects/1/tasks?x=1",
                     "projects/1/tasks/", "projects/12345678901234567890/tasks"):
            with self.subTest(path=path), mock.patch("work_ownership_registration.subprocess.run") as run:
                with self.assertRaisesRegex(Blocked,"^invalid_write_route$"):
                    live_client("synthetic")("vikunja","put",path,{"title":"fixture"})
                run.assert_not_called()

    def test_unpaired_surrogate_response_refused(self):
        for body in (br'{"id":"\ud800"}', br'{"\udfff":1}'):
            with mock.patch("work_ownership_registration.subprocess.run",return_value=subprocess.CompletedProcess([],0,body,b"")) as run:
                with self.assertRaisesRegex(Blocked,"^invalid_service_json$"):
                    live_client("synthetic")("vikunja","get","tasks/7")
                run.assert_called_once()

    def test_original_deadline_blocks_retry(self):
        fail=subprocess.CompletedProcess([],1,b"",b"")
        with mock.patch("work_ownership_registration.time.monotonic",side_effect=[0,0.1,0.9]), mock.patch("work_ownership_registration.subprocess.run",return_value=fail) as run, mock.patch("work_ownership_registration.time.sleep") as sleep:
            with self.assertRaisesRegex(Blocked,"^registration_budget_exhausted$"):
                live_client("synthetic",budget=1)("vikunja","get","tasks/7")
            run.assert_called_once()
            sleep.assert_not_called()

if __name__=="__main__":
    unittest.main()
