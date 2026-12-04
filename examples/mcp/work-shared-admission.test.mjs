import test from 'node:test';
import assert from 'node:assert/strict';
import {setTimeout as delay} from 'node:timers/promises';
import {createSharedWorkFixture} from './work-shared-admission.mjs';
const token=['a'.repeat(24),'b'.repeat(24),'c'.repeat(24)].join('.');
const tool='plane.projects-page-summary.v1', resource='plane.projects-page-summary';
const deny={ok:false,error:{code:'denied'}};
async function eventually(f){for(let i=0;i<200;i++){if(f())return;await delay(2);}assert.ok(f(),'source did not start');}
const decision=(scope,changes={})=>({allowed:true,actor:'fixture.reader-a',tenantId:scope.tenantId,resource:scope.resource,action:'read',expiresAtMs:Date.now()+1000,...changes});
const page=JSON.stringify({results:[{private:'synthetic-not-for-client'}],count:1,total_count:1,next_page_results:false});
function fixture(overrides={}){
 return createSharedWorkFixture({verifyBearer:(_b,s)=>decision(s),sourceAuthorize:()=>true,sourceRead:async()=>page,timeoutMs:500,maxConcurrent:1,...overrides});
}
test('verified actor and resource bound independently; source projects counts only',async()=>{
 let seen;
 const f=fixture({sourceRead:async r=>{seen=r;return page}});
 const r=await f.call({bearer:token,tool});
 assert.deepEqual(seen,{actor:'fixture.reader-a',tenantId:'synthetic-family',capabilityId:resource,operation:'summary.read'});
 assert.equal(r.ok,true);assert.equal(r.data.returned,1);assert.equal(r.data.evidence,'synthetic-only');assert.doesNotMatch(JSON.stringify(r),/synthetic-not-for-client|owner-local/);
});
test('deny mismatched grant, expired or boolean verdict and wrong operation',async()=>{
 let calls=0;
 for(const patch of [{resource:'vikunja.projects-summary'},{tenantId:'other-family'},{action:'write'},{actor:'local-os-owner'},{expiresAtMs:Date.now()-1},{allowed:false}]){
  const f=fixture({verifyBearer:(_b,s)=>decision(s,patch),sourceRead:()=>{calls++;return page}});
  assert.deepEqual(await f.call({bearer:token,tool}),deny);
 }
 const f=fixture({verifyBearer:()=>true,sourceRead:()=>{calls++;return page}});
 assert.deepEqual(await f.call({bearer:token,tool}),deny);assert.equal(calls,0);
});
test('reject actor claims, malformed bearer and unknown tools before verification',async()=>{
 let calls=0;const f=fixture({verifyBearer:()=>{calls++;return false}});
 for(const x of [{bearer:token,tool,actor:'admin'},{bearer:token,tool:'plane.delete.v1'},{bearer:'invalid',tool},{bearer:token,tool:'constructor'}])assert.deepEqual(await f.call(x),deny);
 const forged={bearer:token};Object.defineProperty(forged,'tool',{get(){throw Error('getter must not run')},enumerable:true});assert.deepEqual(await f.call(forged),deny);
 assert.equal(calls,0);
});
test('independent source permission denied or revoked while read is pending',async()=>{
 let calls=0;const refused=fixture({sourceAuthorize:()=>false,sourceRead:()=>{calls++;return page}});
 assert.deepEqual(await refused.call({bearer:token,tool}),deny);assert.equal(calls,0);
 let allow=true;let release;const f=fixture({sourceAuthorize:()=>allow,sourceRead:()=>{calls++;return new Promise(resolve=>release=resolve)}});
 const p=f.call({bearer:token,tool});await eventually(()=>release);allow=false;release(page);assert.deepEqual(await p,deny);assert.equal(calls,1);
});
test('expiry rechecked before disclosure and source failures sanitized',async()=>{
 let release;const f=fixture({verifyBearer:(_b,s)=>decision(s,{expiresAtMs:Date.now()+25}),sourceRead:()=>new Promise(resolve=>release=resolve)});
 const p=f.call({bearer:token,tool});await eventually(()=>release);await delay(30);release(page);assert.deepEqual(await p,deny);
 assert.deepEqual(await fixture({sourceRead:()=>{throw Error('private-error')}}).call({bearer:token,tool}),deny);
 assert.deepEqual(await fixture({sourceRead:()=>'{invalid'}).call({bearer:token,tool}),deny);
});
test('trusted disconnect aborts source and denies response',async()=>{
 let release,observed;const c=new AbortController();const f=fixture({sourceRead:(_r,{signal})=>{observed=signal;return new Promise(resolve=>release=resolve)}});
 const p=f.call({bearer:token,tool},{signal:c.signal});await eventually(()=>release);c.abort();assert.deepEqual(await p,deny);assert.equal(observed.aborted,true);release(page);await delay(1);
});

test('shared work admission retains eight pending source leases after disconnect',async()=>{
 const pending=[],controllers=[];let count=0;
 const f=()=>fixture({sourceRead:()=>{count++;return new Promise(resolve=>pending.push(resolve))}});
 const calls=Array.from({length:8},()=>{const c=new AbortController();controllers.push(c);return f().call({bearer:token,tool},{signal:c.signal});});
 await eventually(()=>count===8);controllers.forEach(c=>c.abort());assert.deepEqual(await Promise.all(calls),Array(8).fill(deny));
 assert.deepEqual(await f().call({bearer:token,tool}),deny);assert.equal(count,8);
 pending.forEach(resolve=>resolve(page));await delay(5);assert.equal((await fixture().call({bearer:token,tool})).ok,true);
});

test('all three exact resources require distinct scoped verification and source permission',async()=>{
 const names=['plane.projects-page-summary.v1','vikunja.projects-summary.v1','vikunja.projects-v2-summary.v1'];const data=[page,JSON.stringify([{id:1},{id:-1}]),JSON.stringify({items:[{id:1},{id:-1}],page:1,per_page:20,total:1,total_pages:1})];const seen=[];
 const f=fixture({verifyBearer:(_b,s)=>{seen.push(s.resource);return decision(s)},sourceAuthorize:r=>names.includes(r.capabilityId+'.v1'),sourceRead:r=>data[names.indexOf(r.capabilityId+'.v1')]});
 for(const n of names){const r=await f.call({bearer:token,tool:n});assert.equal(r.ok,true);assert.equal(r.data.operation,n.slice(0,-3));}
 assert.deepEqual(seen,names.map(n=>n.slice(0,-3)));
 const denied=fixture({verifyBearer:(_b,s)=>decision(s,{resource:names[0].slice(0,-3)})});assert.deepEqual(await denied.call({bearer:token,tool:names[1]}),deny);
});
