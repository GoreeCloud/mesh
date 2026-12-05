// SPDX-License-Identifier: Apache-2.0
import test from 'node:test';
import assert from 'node:assert/strict';
import {reviewReleaseDiscovery as review} from './apk-release-discovery.mjs';
const h=c=>c.repeat(64),s=c=>c.repeat(40);
function f(){
 const p={schema:1,repository:'GoreeCloud/synthetic',branch:'main',sourceCommit:s('a'),channel:'development',artifactName:'app-debug',requiredWorkflows:['.github/workflows/build.yml','.github/workflows/admission.yml']};
 const run=(id,path)=>({id,repository:p.repository,headSha:p.sourceCommit,headBranch:p.branch,path,status:'completed',conclusion:'success',attempt:1});
 const snapshot={schema:1,repository:p.repository,inventoryComplete:true,runsComplete:true,artifacts:[{id:100,name:p.artifactName,sha256:h('b'),sizeBytes:1234,expired:false,runId:1,headSha:p.sourceCommit,headBranch:p.branch}],runs:[run(1,p.requiredWorkflows[0]),run(2,p.requiredWorkflows[1])]};
 return {p,snapshot};
}
function check(change,status,reason){const {p,snapshot}=f();change(p,snapshot);const r=review(JSON.stringify(p),JSON.stringify(snapshot));assert.equal(r.status,status);assert.equal(r.execution,'none');assert.equal(r.writeEnabled,false);if(reason){assert.ok(r.reasons.includes(reason),JSON.stringify(r));assert.equal(r.candidate,null);}return r;}
test('complete exact source and all workflow gates yield download review only',()=>assert.equal(check(()=>{},'download-review-required').candidate.artifactId,100));
for(const ch of ['alpha','beta','development','debug','rc','stable'])test('channel '+ch,()=>check(p=>p.channel=ch,'download-review-required'));
test('build success cannot override source admission failure',()=>check((p,s)=>s.runs[1].conclusion='failure','blocked','required-workflow-not-successful'));
test('pending admission',()=>check((p,s)=>{s.runs[1].status='in_progress';s.runs[1].conclusion=null;},'blocked','required-workflow-not-successful'));
test('failed artifact run',()=>check((p,s)=>s.runs[0].conclusion='failure','blocked','artifact-run-unqualified'));
test('expired artifact',()=>check((p,s)=>s.artifacts[0].expired=true,'blocked','artifact-expired'));
test('missing required workflow',()=>check((p,s)=>s.runs.pop(),'blocked','required-workflow-missing'));
test('unrelated branch artifact',()=>check((p,s)=>s.artifacts[0].headBranch='other','blocked','artifact-not-found'));
test('unrelated commit artifact',()=>check((p,s)=>s.artifacts[0].headSha='f'.repeat(40),'blocked','artifact-not-found'));
test('wrong artifact name',()=>check((p,s)=>s.artifacts[0].name='screenshots','blocked','artifact-not-found'));
test('ambiguous artifact versions',()=>check((p,s)=>s.artifacts.push({...s.artifacts[0],id:101}),'blocked','ambiguous-artifact'));
test('ambiguous retries require independent reconciliation',()=>check((p,s)=>s.runs.push({...s.runs[0],id:3,attempt:2}),'blocked','ambiguous-required-workflow'));
test('incomplete artifact pagination',()=>check((p,s)=>s.inventoryComplete=false,'blocked','artifact-inventory-incomplete'));
test('incomplete run pagination',()=>check((p,s)=>s.runsComplete=false,'blocked','workflow-inventory-incomplete'));
test('unbound artifact run',()=>check((p,s)=>s.artifacts[0].runId=9,'blocked','artifact-run-unqualified'));
test('wrong repository',()=>check((p,s)=>s.repository='Other/synthetic','blocked','invalid-discovery-input'));
test('foreign run repository',()=>check((p,s)=>s.runs[0].repository='Other/synthetic','blocked','invalid-discovery-input'));
test('missing archive digest',()=>check((p,s)=>s.artifacts[0].sha256=null,'blocked','invalid-discovery-input'));
test('oversize artifact',()=>check((p,s)=>s.artifacts[0].sizeBytes=268435457,'blocked','invalid-discovery-input'));
test('duplicate run id',()=>check((p,s)=>s.runs[1].id=1,'blocked','invalid-discovery-input'));
test('duplicate artifact id',()=>check((p,s)=>s.artifacts.push({...s.artifacts[0]}),'blocked','invalid-discovery-input'));
test('caller download command rejected',()=>check((p,s)=>s.command='download','blocked','invalid-discovery-input'));
test('duplicate JSON key rejected',()=>{const {p,snapshot}=f();assert.equal(review(JSON.stringify(p).replace('"schema":1','"schema":1,"schema":1'),JSON.stringify(snapshot)).status,'blocked');});
