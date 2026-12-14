#!/usr/bin/env python3
"""Disposable native Plane API/DB integration fixture. No production credentials or data."""
import os, sys, secrets, threading, time
from pathlib import Path
from unittest.mock import patch
from contextlib import ExitStack
from functools import wraps
from concurrent.futures import ThreadPoolExecutor
os.environ.setdefault("DJANGO_SETTINGS_MODULE","plane.settings.test")
assert os.environ.get("POSTGRES_DB")=="plane_write_fixture"
assert os.environ.get("POSTGRES_HOST")=="127.0.0.1"
assert os.environ.get("REDIS_URL")=="redis://127.0.0.1:6379/0"
import django
django.setup()
from django.conf import settings
from django.core.management import call_command
from django.db import connection, connections, DatabaseError, IntegrityError, transaction
from plane.db.models import User, Workspace, WorkspaceMember, Project, ProjectMember, State, Issue, APIToken
from rest_framework.test import APIClient
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from django.utils import timezone
from plane.api.views.issue import IssueListCreateAPIEndpoint, IssueDetailAPIEndpoint
from plane.api.serializers.issue import IssueSerializer
assert settings.DATABASES["default"]["NAME"]=="plane_write_fixture"
assert settings.DATABASES["default"]["HOST"]=="127.0.0.1"
SOURCE="goreecloud-work-ownership"
LOCK_TIMEOUT_MS=1000
STATEMENT_TIMEOUT_MS=2500
BOUNDED_FAILURES={"55P03","57014"}
def expect(v, message):
    if not v: raise AssertionError(message)
def code(r, expected, label):
    print(label, r.status_code, flush=True)
    expect(r.status_code in expected, label+" unexpected status")
    return r
def actor(label):
    u=User.objects.create(email=label+"@example.invalid",username=label,is_active=True)
    t=APIToken.objects.create(user=u,label="fixture",token=secrets.token_hex(24))
    return u,t.token
def workspace(u,slug):
    w=Workspace.objects.create(name=slug,owner=u,slug=slug)
    WorkspaceMember.objects.create(workspace=w,member=u,role=20)
    return w
def project(w,u,key):
    p=Project.objects.create(name=key,identifier=key,workspace=w,created_by=u)
    ProjectMember.objects.create(project=p,member=u,role=20,is_active=True)
    State.objects.create(name="Todo",workspace=w,project=p,group="backlog",default=True)
    return p
def client(token=None):
    c=APIClient()
    if token: c.credentials(HTTP_X_API_KEY=token)
    return c
def url(w,p):
    return f"/api/v1/workspaces/{w.slug}/projects/{p.id}/work-items/"
def payload(ref,title="Fixture issue",source=SOURCE):
    return {"name":title,"description_html":"<p>Synthetic fixture</p>","external_source":source,"external_id":ref}
def reject_sql(fn,label):
    try:
        with transaction.atomic(): fn()
    except IntegrityError:
        print(label,"denied",flush=True)
    else: raise AssertionError(label+" unexpectedly succeeded")
def reserved(source):
    return isinstance(source, str) and source.strip().lower() == SOURCE


def admit_fixture_actor(request, slug, project_id):
    """Test-only admission using the native authenticated token and locked grant."""
    try:
        token = APIToken.objects.select_for_update().get(
            token=request.auth, user_id=request.user.pk, is_active=True)
        User.objects.select_for_update().get(pk=token.user_id, is_active=True)
        project = Project.objects.get(pk=project_id, workspace__slug=slug)
        if token.workspace_id is not None and token.workspace_id != project.workspace_id:
            raise PermissionDenied("Reserved reference not admitted")
        WorkspaceMember.objects.select_for_update().get(
            workspace_id=project.workspace_id, member_id=token.user_id,
            is_active=True, role__in=(15, 20), deleted_at__isnull=True)
        ProjectMember.objects.select_for_update().get(
            project_id=project.id, member_id=token.user_id,
            is_active=True, role__in=(15, 20), deleted_at__isnull=True)
    except (APIToken.DoesNotExist, User.DoesNotExist, Project.DoesNotExist,
            WorkspaceMember.DoesNotExist, ProjectMember.DoesNotExist):
        raise PermissionDenied("Reserved reference not admitted") from None
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT active FROM public.gc_fixture_actor_grants "
            "WHERE token_id=%s AND workspace_id=%s AND project_id=%s FOR UPDATE",
            [token.id, project.workspace_id, project.id])
        grant = cursor.fetchone()
    if grant != (True,) or (token.expired_at is not None and token.expired_at <= timezone.now()):
        raise PermissionDenied("Reserved reference not admitted")


def guarded_fixture_route(original):
    @wraps(original)
    def wrapped(self, request, slug, project_id, *args, **kwargs):
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT set_config('lock_timeout', %s, true), "
                                   "set_config('statement_timeout', %s, true)",
                                   [str(LOCK_TIMEOUT_MS),str(STATEMENT_TIMEOUT_MS)])
                source = request.data.get("external_source")
                pk = kwargs.get("pk")
                # The protected identity is immutable in the companion fixture DDL.
                existing = (Issue.objects.filter(pk=pk, project_id=project_id, workspace__slug=slug)
                            .values_list("external_source", flat=True).first()) if pk else None
                if reserved(source) or reserved(existing):
                    admit_fixture_actor(request, slug, project_id)
                    # Retention policy is not qualified. Never allow a reserved
                    # reference to be deleted through this test-only boundary.
                    if request.method == "DELETE":
                        raise PermissionDenied("Reserved deletion not admitted")
                return original(self, request, slug, project_id, *args, **kwargs)
        except DatabaseError as exc:
            # Only classify known PostgreSQL cancellation states, after the
            # atomic scope has unwound. Never retry or expose SQL/credentials.
            if getattr(exc.__cause__, "sqlstate", None) not in BOUNDED_FAILURES:
                raise
            return Response({"error":"Work-item operation unavailable; reconcile before retry"},
                            status=503)
    return wrapped


def actor_admission_fixture(owner, key, w, p, q):
    # Separate synthetic fixture only: no provider patch or production grant.
    with connection.cursor() as cur:
        cur.execute("CREATE TABLE public.gc_fixture_actor_grants ("
                    "token_id uuid NOT NULL REFERENCES public.api_tokens(id), "
                    "workspace_id uuid NOT NULL REFERENCES public.workspaces(id), "
                    "project_id uuid NOT NULL REFERENCES public.projects(id), "
                    "active boolean NOT NULL, PRIMARY KEY(token_id,workspace_id,project_id))")
        owner_token = APIToken.objects.get(token=key)
        cur.execute("INSERT INTO public.gc_fixture_actor_grants VALUES (%s,%s,%s,true)",
                    [owner_token.id,w.id,p.id])
    member, memberkey = actor("fixturemember")
    WorkspaceMember.objects.create(workspace=w,member=member,role=15)
    ProjectMember.objects.create(project=p,member=member,role=15,is_active=True)
    other_owner_token = APIToken.objects.create(user=owner,label="ungranted",token=secrets.token_hex(24))
    base, second = url(w,p), url(w,q)
    granted, ungranted, ordinary = client(key), client(other_owner_token.token), client(memberkey)
    with ExitStack() as stack:
        for cls, method in ((IssueListCreateAPIEndpoint,"post"),
                            (IssueDetailAPIEndpoint,"patch"),
                            (IssueDetailAPIEndpoint,"delete")):
            stack.enter_context(patch.object(cls,method,guarded_fixture_route(getattr(cls,method))))
        created=code(granted.post(base,payload("PLANE-GRANTED"),format="json"),{201},"granted token create")
        detail=base+str(created.data["id"])+"/"
        for api,label in ((ordinary,"ordinary member"),(ungranted,"ungranted same actor")):
            code(api.post(base,payload("PLANE-UNGRANTED"),format="json"),{403},label+" create denial")
            denied=code(api.post(base,payload("PLANE-GRANTED"),format="json"),{403},label+" duplicate denial")
            expect("id" not in denied.data,"duplicate identity disclosed")
            code(api.patch(detail,{"name":"Forbidden edit"},format="json"),{403},label+" patch denial")
        code(granted.post(second,payload("PLANE-SCOPE"),format="json"),{403},"cross-project grant denial")
        for alias in (SOURCE.upper(), " "+SOURCE+" ", "\t"+SOURCE+"\n", "\u00a0"+SOURCE+"\u2003"):
            code(ordinary.post(base,payload("PLANE-ALIAS",source=alias),format="json"),{403},"namespace alias denial")
        ordinary_item=code(ordinary.post(base,payload("PLANE-ALIAS-BASE",source="ordinary-source"),format="json"),{201},"ordinary alias control")
        for alias in (SOURCE.upper(), " "+SOURCE+" ", "\t"+SOURCE+"\n", "\u00a0"+SOURCE+"\u2003"):
            reject_sql(lambda: Issue.objects.filter(pk=ordinary_item.data["id"]).update(external_source=alias),
                       "direct SQL alias adoption")
        expect(Issue.objects.get(pk=ordinary_item.data["id"]).external_source=="ordinary-source",
               "ordinary source changed")
        code(ordinary.post(base,payload("PLANE-FORGE",title="Forged identity")|{"created_by":str(owner.id)},format="json"),{403},"forged actor denial")
        code(ordinary.post(base,payload("PLANE-ORDINARY",source="ordinary-source"),format="json"),{201},"ordinary write preserved")
        code(granted.patch(detail,{"name":"Allowed edit"},format="json"),{200},"granted patch")
        for api,label in ((granted,"granted"),(ordinary,"ordinary member"),(ungranted,"ungranted token")):
            code(api.delete(detail),{403},label+" reserved DELETE denial")
        expect(Issue.objects.filter(pk=created.data["id"]).exists(),"reserved record deleted")
        code(granted.get(detail),{200},"reserved record readback after denied deletions")
        ordinary_delete=code(granted.post(base,payload("PLANE-DELETE-CONTROL",source="ordinary-source"),
                                           format="json"),{201},"ordinary delete control create")
        code(granted.delete(base+str(ordinary_delete.data["id"])+"/"),{204},"ordinary delete preserved")
        expect(not Issue.objects.filter(pk=ordinary_delete.data["id"]).exists(),"ordinary delete failed")
        code(granted.put(base,payload("PLANE-PUT"),format="json"),{405},"unexposed PUT route")
        deprecated=base.replace("/work-items/","/issues/")
        code(ordinary.post(deprecated,payload("PLANE-OLDROUTE"),format="json"),{403},"deprecated POST denial")
        code(ordinary.patch(deprecated+str(created.data["id"])+"/",{"name":"Denied"},format="json"),{403},"deprecated PATCH denial")
        code(granted.delete(deprecated+str(created.data["id"])+"/"),{403},"deprecated reserved DELETE denial")

        # A held grant row must cause a bounded failure, not a retry, a
        # duplicate, or an admission based on an earlier observation.
        def timeout_writer():
            try:
                started=time.monotonic()
                response=client(key).post(base,payload("PLANE-LOCK-TIMEOUT"),format="json")
                return response.status_code,response.data,time.monotonic()-started
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute("SELECT active FROM public.gc_fixture_actor_grants "
                                "WHERE token_id=%s AND project_id=%s FOR UPDATE",[owner_token.id,p.id])
                    expect(cur.fetchone()==(True,),"grant not active")
                    future=pool.submit(timeout_writer)
                    result,data,elapsed=future.result(timeout=8)
                    expect(result==503 and elapsed<5,"unbounded or incorrect lock response")
                    expect(data=={"error":"Work-item operation unavailable; reconcile before retry"},
                           "unsafe cancellation response")
                    expect(not Issue.objects.filter(external_id="PLANE-LOCK-TIMEOUT").exists(),
                           "lock timeout persisted a row")
        print("held grant lock timeout 503",round(elapsed,3),flush=True)

        # Inject a real PostgreSQL statement cancellation after the native
        # serializer creates a row. The enclosing transaction must roll back
        # that write; do not simulate success or retry the request.
        native_save=IssueSerializer.save
        calls=[]
        def cancelled_save(serializer,*args,**kwargs):
            item=native_save(serializer,*args,**kwargs)
            if serializer.validated_data.get("external_id")=="PLANE-STATEMENT-TIMEOUT":
                calls.append(item.pk)
                with connection.cursor() as cur:
                    cur.execute("SELECT pg_sleep(4)")
            return item
        with patch.object(IssueSerializer,"save",cancelled_save):
            started=time.monotonic()
            code(granted.post(base,payload("PLANE-STATEMENT-TIMEOUT"),format="json"),
                 {503},"statement timeout after native save")
            elapsed=time.monotonic()-started
        expect(len(calls)==1 and elapsed<6,"statement cancellation or retry incorrect")
        expect(not Issue.objects.filter(pk=calls[0]).exists(),"cancelled write persisted")
        expect(not Issue.objects.filter(external_id="PLANE-STATEMENT-TIMEOUT").exists(),
               "cancelled reference persisted")
        code(granted.get(base+str(calls[0])+"/"),{404},"independent cancelled UUID readback")
        with connection.cursor() as cur:
            cur.execute("SHOW lock_timeout")
            expect(cur.fetchone()[0]=="0","lock timeout leaked")
            cur.execute("SHOW statement_timeout")
            expect(cur.fetchone()[0]=="0","statement timeout leaked")
        print("statement cancellation rolled back exactly one attempt",round(elapsed,3),flush=True)
        code(granted.post(base,payload("PLANE-AFTER-TIMEOUT"),format="json"),{201},
             "independent subsequent admission")
        # Hold the revocation transaction open until PostgreSQL proves that
        # the already authenticated writer is waiting on its row lock.
        started=threading.Event()
        writer_pid=[]
        def concurrent_writer():
            try:
                with connection.cursor() as cur:
                    cur.execute("SELECT pg_backend_pid()")
                    writer_pid.append(cur.fetchone()[0])
                started.set()
                return client(key).post(base,payload("PLANE-REVOKE-RACE"),format="json").status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute("SELECT pg_backend_pid()")
                    holder=cur.fetchone()[0]
                    cur.execute("UPDATE public.gc_fixture_actor_grants SET active=false WHERE token_id=%s AND project_id=%s",
                                [owner_token.id,p.id])
                    future=pool.submit(concurrent_writer)
                    expect(started.wait(5),"writer did not start")
                    deadline=time.monotonic()+8
                    blocked=False
                    while time.monotonic()<deadline and not future.done():
                        cur.execute("SELECT %s=ANY(pg_blocking_pids(%s))",[holder,writer_pid[0]])
                        if cur.fetchone()[0]:
                            blocked=True
                            break
                        time.sleep(.05)
                    expect(blocked,"writer did not block on revocation")
            expect(future.result(timeout=15)==403,"in-flight revoked writer not denied")
        print("concurrent revocation blocked then denied 403",flush=True)
        code(granted.post(base,payload("PLANE-REVOKED"),format="json"),{403},"revoked grant denial")
        code(granted.patch(detail,{"name":"Revoked edit"},format="json"),{403},"revoked grant patch denial")
        with connection.cursor() as cur:
            cur.execute("SELECT count(*) FROM public.issues WHERE external_id IN "
                        "('PLANE-UNGRANTED','PLANE-SCOPE','PLANE-ALIAS','PLANE-FORGE','PLANE-PUT','PLANE-OLDROUTE','PLANE-REVOKED','PLANE-REVOKE-RACE','PLANE-LOCK-TIMEOUT','PLANE-STATEMENT-TIMEOUT')")
            expect(cur.fetchone()[0]==0,"denied reserved row persisted")
        expect(Issue.objects.get(pk=created.data["id"]).name=="Allowed edit","denied update persisted")
        with connection.cursor() as cur:
            cur.execute("UPDATE public.gc_fixture_actor_grants SET active=true WHERE token_id=%s AND project_id=%s",
                        [owner_token.id,p.id])
        code(granted.post(base,payload("PLANE-REGRANTED"),format="json"),{201},"explicit regrant positive control")
    print("ACTOR_BOUND_FIXTURE_PASSED",flush=True)


def main():
    # Explicit optional speed-up for retry only; full migrated-schema mode is the default.
    if os.environ.get("GC_FIXTURE_MODEL_SYNC") == "1":
        from django.apps import apps
        from django.test.utils import override_settings
        modules={app.label:None for app in apps.get_app_configs()}
        with override_settings(MIGRATION_MODULES=modules):
            call_command("migrate",run_syncdb=True,interactive=False,verbosity=0)
        print("model-sync schema (not historical migration replay)",flush=True)
    else:
        call_command("migrate",interactive=False,verbosity=0)
    print("native migrations complete",flush=True)
    with connection.cursor() as c:
        c.execute("SELECT current_database(),count(*) FROM public.issues")
        expect(c.fetchone()==("plane_write_fixture",0),"not fresh")
        c.execute("CREATE TABLE public.gc_synthetic_fixture_marker(marker text PRIMARY KEY)")
        c.execute("INSERT INTO public.gc_synthetic_fixture_marker VALUES ('fresh-plane-synthetic-v1')")
        c.execute(Path("/tmp/fixture-migration.sql").read_text())
    print("fixture DDL applied to native schema",flush=True)
    with patch("celery.app.task.Task.delay"):
        owner,key=actor("fixtureowner"); outsider,otherkey=actor("fixtureoutsider")
        w=workspace(owner,"fixture-workspace"); w2=workspace(owner,"fixture-other")
        p=project(w,owner,"ONE"); q=project(w,owner,"TWO"); p2=project(w2,owner,"THREE")
        base=url(w,p); second=url(w,q); other=url(w2,p2); c=client(key)
        created=code(c.post(base,payload("PLANE-NATIVE"),format="json"),{201},"native create")
        iid=created.data["id"]
        expect(created.data["external_source"]==SOURCE and created.data["external_id"]=="PLANE-NATIVE","create reference missing")
        detail=base+str(iid)+"/"
        for r in (c.get(detail),c.get(base,{"external_source":SOURCE,"external_id":"PLANE-NATIVE"})):
            code(r,{200},"native independent readback")
            expect(str(r.data["id"])==str(iid) and r.data["external_id"]=="PLANE-NATIVE" and r.data["external_source"]==SOURCE,"readback mismatch")
        code(c.post(base,payload("PLANE-NATIVE"),format="json"),{409},"same-project duplicate")
        code(c.post(second,payload("PLANE-NATIVE"),format="json"),{400,409},"cross-project duplicate")
        code(c.post(other,payload("PLANE-NATIVE"),format="json"),{201},"independent workspace")
        code(client(otherkey).post(base,payload("PLANE-FOREIGN"),format="json"),{401,403,404},"foreign actor create")
        code(client(otherkey).get(detail),{401,403,404},"foreign actor read")
        code(client().post(base,payload("PLANE-NOAUTH"),format="json"),{401,403},"anonymous create")
        code(c.patch(detail,{"name":"Fixture updated"},format="json"),{200},"ordinary owned update")
        code(c.patch(detail,{"external_source":"other-source"},format="json"),{400,409},"owned source immutable")
        code(c.patch(detail,{"external_id":"PLANE-CHANGED"},format="json"),{400,409},"owned ref immutable")
        unowned=code(c.post(base,payload("PLANE-OTHER","Other issue","other-source"),format="json"),{201},"ordinary foreign source")
        code(c.patch(base+str(unowned.data["id"])+"/",{"external_source":SOURCE},format="json"),{400,409},"source-only adoption denied")
        code(c.post(base,payload("plane-lower"),format="json"),{400,409},"invalid reference denied")
        reject_sql(lambda: Issue.objects.filter(pk=iid).update(project=q),"project move")
        reject_sql(lambda: Issue.objects.filter(pk=iid).update(external_id=None),"reference clear")
        reject_sql(lambda: Issue.objects.filter(pk=iid)._raw_delete("default"),"hard deletion")
        with connection.cursor() as cur:
            cur.execute("UPDATE public.issues SET archived_at=current_date, deleted_at=now() WHERE id=%s",[iid])
        code(c.post(base,payload("PLANE-NATIVE"),format="json"),{400,409},"tombstone reuse denied")
        # Both native requests pass the API exists check before either save, using
        # the real serializer save/model transaction after the test-only barrier.
        barrier=threading.Barrier(2,timeout=10)
        original=IssueSerializer.save
        def synchronized(serializer,*args,**kwargs):
            if serializer.validated_data.get("external_id")=="PLANE-RACE":
                barrier.wait()
            return original(serializer,*args,**kwargs)
        def submit(route):
            try:
                return client(key).post(route,payload("PLANE-RACE"),format="json").status_code
            finally: connections.close_all()
        with patch.object(IssueSerializer,"save",synchronized),ThreadPoolExecutor(max_workers=2) as pool:
            a=pool.submit(submit,base); b=pool.submit(submit,second)
            statuses=sorted([a.result(timeout=20),b.result(timeout=20)])
        print("native concurrent POST",statuses,flush=True)
        expect(statuses in ([201,400],[201,409]),"race statuses")
        with connection.cursor() as cur:
            cur.execute("SELECT count(*) FROM public.issues WHERE workspace_id=%s AND external_source=%s AND external_id='PLANE-RACE'",[w.id,SOURCE])
            expect(cur.fetchone()[0]==1,"race duplicate")
        actor_admission_fixture(owner,key,w,p,q)
        print("NATIVE_PLANE_FIXTURE_PASSED",flush=True)
if __name__=="__main__":
    main()
