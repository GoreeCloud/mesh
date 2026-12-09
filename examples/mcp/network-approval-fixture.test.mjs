import test from 'node:test';
import assert from 'node:assert/strict';
import {createNetworkApprovalFixture} from './network-approval-fixture.mjs';
const p={actor:'fixture-owner',tenant:'fixture-family',operation:'netbird.empty-group-preflight',target:'fixture-instance',payload_sha256:'a'.repeat(64),baseline_sha256:'b'.repeat(64)};
function setup(overrides={}){
 let n=0,allowed=true,approved=true,baseline=p.baseline_sha256,confirmations=0;
 const gate=createNetworkApprovalFixture({authorize:()=>allowed,approve:()=>{confirmations++;return approved;},currentFingerprint:()=>baseline,ttlMs:100,capacity:2,clock:()=>n,...overrides});
 return {gate,time:v=>n=v,allow:v=>allowed=v,approve:v=>approved=v,baseline:v=>baseline=v,confirmations:()=>confirmations};
}
test('trusted approval required; ticket is one-time and no execution is exposed',()=>{
 const s=setup();s.approve(false);assert.equal(s.gate.issue(p),null);
 s.approve(true);const a=s.gate.issue(p);assert.match(a.ticket,/^[a-f0-9]{64}$/);assert.equal(a.execution_available,false);assert.deepEqual(s.gate.claim(a.ticket,p),{admitted:true,execution_available:false,mode:'synthetic-admission-only'});assert.equal(s.gate.claim(a.ticket,p).admitted,false);assert.equal(s.confirmations(),2);assert.equal(s.gate.apply,undefined);
});
test('actor tenant target operation payload and baseline are bound; mismatch consumes ticket',()=>{
 for(const patch of [{actor:'other'},{tenant:'other'},{target:'other'},{operation:'adguard.test-rewrite-preflight'},{payload_sha256:'c'.repeat(64)},{baseline_sha256:'c'.repeat(64)}]){
  const s=setup(),a=s.gate.issue(p);assert.equal(s.gate.claim(a.ticket,{...p,...patch}).admitted,false);assert.equal(s.gate.claim(a.ticket,p).admitted,false);
 }
});
test('expiry, revoked permission, owner state drift and explicit revocation deny',()=>{
 for(const f of [s=>s.time(100),s=>s.allow(false),s=>s.baseline('c'.repeat(64))]){
  const s=setup(),a=s.gate.issue(p);f(s);assert.equal(s.gate.claim(a.ticket,p).admitted,false);
 }
 const s=setup(),a=s.gate.issue(p);assert.equal(s.gate.revoke(a.ticket),true);assert.equal(s.gate.claim(a.ticket,p).admitted,false);
});
test('no caller approval fields, accessors, unsupported operation or asynchronous decisions',()=>{
 let reads=0;const s=setup();assert.equal(s.gate.issue({...p,approved:true}),null);assert.equal(s.gate.issue({...p,get actor(){reads++;return p.actor;}}),null);assert.equal(reads,0);assert.equal(s.gate.issue({...p,operation:'netbird.apply'}),null);assert.equal(setup({authorize:async()=>true}).gate.issue(p),null);assert.equal(setup({approve:()=>1}).gate.issue(p),null);
});
test('bounded outstanding grants, expiry pruning, rollback of clock fails closed',()=>{
 const s=setup();assert.ok(s.gate.issue(p));assert.ok(s.gate.issue(p));assert.equal(s.gate.issue(p),null);s.time(100);assert.ok(s.gate.issue(p));s.time(99);assert.equal(s.gate.issue(p),null);
});
test('state changes during trusted approval are refused',()=>{
 let baseline=p.baseline_sha256;
 const s=setup({currentFingerprint:()=>baseline,approve:()=>{baseline='c'.repeat(64);return true;}});assert.equal(s.gate.issue(p),null);
});
