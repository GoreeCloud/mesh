import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,rmSync,lstatSync,chmodSync,symlinkSync,writeFileSync,readFileSync,readdirSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {DatabaseSync} from 'node:sqlite';
import {openNetworkAudit,createAuditedNetworkApproval,restoreNetworkAudit} from './network-approval-audit.mjs';
const p={actor:'private-actor',tenant:'private-tenant',operation:'netbird.empty-group-preflight',target:'private-target',payload_sha256:'a'.repeat(64),baseline_sha256:'b'.repeat(64)};
const options=()=>({authorize:()=>true,approve:()=>true,currentFingerprint:()=>p.baseline_sha256,ttlMs:100,capacity:2,clock:()=>0});
const name='network-approval-audit.sqlite';
function fixture(t){const dir=mkdtempSync(join(tmpdir(),'gc-audit-test-'));t.after(()=>rmSync(dir,{recursive:true,force:true}));return dir;}
test('durable minimal event journal and restart invalidation',t=>{
 const dir=fixture(t),audit=openNetworkAudit(dir),g=createAuditedNetworkApproval({gateOptions:options(),audit});
 const a=g.issue(p);assert.ok(a);assert.equal(g.claim(a.ticket,p).admitted,true);assert.equal(g.claim(a.ticket,p).admitted,false);
 const b=g.issue(p);assert.ok(b);audit.close();
 assert.equal(lstatSync(join(dir,name)).mode&0o777,0o600);
 const reopened=openNetworkAudit(dir),next=createAuditedNetworkApproval({gateOptions:options(),audit:reopened});
 assert.equal(next.claim(b.ticket,p).admitted,false);assert.equal(reopened.count(),5);reopened.close();
 const db=new DatabaseSync(join(dir,name),{readOnly:true});
 const rows=db.prepare('SELECT * FROM audit ORDER BY sequence').all();db.close();
 assert.deepEqual(rows.map(x=>x.event),['issued','claimed','claim_denied','issued','claim_denied']);
 assert.equal(rows[0].correlation,rows[1].correlation);assert.equal(rows[3].correlation,rows[4].correlation);
 for(const v of [a.ticket,b.ticket,p.actor,p.tenant,p.target,p.payload_sha256,p.baseline_sha256])assert.ok(!JSON.stringify(rows).includes(v));
});
test('audit capacity and storage failure fail closed',t=>{
 const dir=fixture(t),audit=openNetworkAudit(dir,{capacity:1}),g=createAuditedNetworkApproval({gateOptions:options(),audit});
 const a=g.issue(p);assert.ok(a);assert.equal(g.claim(a.ticket,p).admitted,false);assert.equal(g.issue(p),null);assert.equal(audit.count(),1);audit.close();
 assert.equal(g.issue(p),null);assert.equal(g.claim(a.ticket,p).admitted,false);
});
test('unsafe directory/file permissions and symlinks denied',t=>{
 const dir=fixture(t),path=join(dir,name);chmodSync(dir,0o755);assert.throws(()=>openNetworkAudit(dir));chmodSync(dir,0o700);
 writeFileSync(path,'',{mode:0o644});assert.throws(()=>openNetworkAudit(dir));rmSync(path);
 const other=join(dir,'other');writeFileSync(other,'',{mode:0o600});symlinkSync(other,path);assert.throws(()=>openNetworkAudit(dir));
});

test('private snapshot export and exact isolated recovery without approval replay',t=>{
 const dir=fixture(t),archive=fixture(t),dest=fixture(t),audit=openNetworkAudit(dir),gate=createAuditedNetworkApproval({gateOptions:options(),audit});
 const a=gate.issue(p);assert.ok(a);const manifest=audit.exportArchive(archive);assert.equal(manifest.records,1);assert.match(manifest.sha256,/^[a-f0-9]{64}$/);
 assert.equal(lstatSync(join(archive,'network-approval-audit.v1.json')).mode&0o777,0o600);
 assert.throws(()=>audit.exportArchive(archive));assert.equal(audit.count(),1);
 const restored=restoreNetworkAudit(archive,dest,manifest.sha256);assert.equal(restored.records,1);assert.equal(restored.approvals_restored,false);
 const recovered=openNetworkAudit(dest),next=createAuditedNetworkApproval({gateOptions:options(),audit:recovered});
 assert.equal(next.claim(a.ticket,p).admitted,false);assert.equal(recovered.count(),2);assert.equal(audit.count(),1);
 recovered.close();audit.close();
 assert.throws(()=>restoreNetworkAudit(archive,dest,manifest.sha256));
});
test('tampered archive and unsafe destination denied before database creation',t=>{
 const dir=fixture(t),archive=fixture(t),dest=fixture(t),audit=openNetworkAudit(dir);
 audit.append('issue_denied','unknown',null);const m=audit.exportArchive(archive);audit.close();
 const path=join(archive,'network-approval-audit.v1.json');const original=readFileSync(path);
 writeFileSync(path,Buffer.concat([original,Buffer.from(' ')]));assert.throws(()=>restoreNetworkAudit(archive,dest,m.sha256));assert.deepEqual(readdirSync(dest),[]);
 writeFileSync(path,original);chmodSync(path,0o644);assert.throws(()=>restoreNetworkAudit(archive,dest,m.sha256));chmodSync(path,0o600);
 chmodSync(dest,0o755);assert.throws(()=>restoreNetworkAudit(archive,dest,m.sha256));chmodSync(dest,0o700);
 assert.equal(restoreNetworkAudit(archive,dest,m.sha256).restored,true);
});
test('snapshot at capacity can be recovered with full retention, not silently rotated',t=>{
 const dir=fixture(t),archive=fixture(t),dest=fixture(t),audit=openNetworkAudit(dir,{capacity:2});
 audit.append('issue_denied','unknown',null);audit.append('revoke_denied','unknown',null);
 const m=audit.exportArchive(archive);assert.equal(m.records,2);assert.throws(()=>audit.append('issue_denied','unknown',null));audit.close();
 assert.equal(restoreNetworkAudit(archive,dest,m.sha256).records,2);
 const restored=openNetworkAudit(dest,{capacity:2});assert.equal(restored.count(),2);assert.throws(()=>restored.append('issue_denied','unknown',null));restored.close();
});
