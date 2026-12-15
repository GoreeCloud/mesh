import assert from 'node:assert/strict';
import test from 'node:test';
import { createContainersSessionFixture, CONTAINERS_SOURCE } from './containers-native-session.mjs';

const body='{"scope":"native-receipt-bound-development-preview","readOnly":true,"expected":3,"running":3,"stopped":0,"bindingsObserved":true,"atomicSnapshot":false,"identityIntegrationVerified":false,"deploymentAuthorized":false}\n';
const bind=(host='laptop',resource='session-a')=>({session:'login-fixture',host,resource,kind:'native-session',request:'req-a',expiresAt:Date.now()+60_000});
const reply=b=>({host:b.host,resource:b.resource,request:b.request,sourceRef:CONTAINERS_SOURCE,body});
const route=(host,resource,read=reply)=>({host,resource,sourceRef:CONTAINERS_SOURCE,read});
const options=(routes,overrides={})=>({routes,identity:()=>true,mesh:()=>true,privacy:()=>true,security:()=>true,owner:()=>true,...overrides});
const refused=p=>assert.rejects(p,/^Error: Containers session observation unavailable$/);

test('distinct exact host/resource routing; no fallback or inventory',async()=>{
 const calls=[];
 const a=createContainersSessionFixture(options([
  route('laptop','session-a',b=>{calls.push('laptop-a');return reply(b);}),
  route('vps','session-a',b=>{calls.push('vps-a');return reply(b);}),
  route('laptop','session-b',b=>{calls.push('laptop-b');return reply(b);}),
 ]));
 for(const [host,resource] of [['laptop','session-a'],['vps','session-a'],['laptop','session-b']]){
  const r=await a.read(bind(host,resource));assert.equal(r.host,host);assert.equal(r.resource,resource);
  assert.deepEqual(r.report,{scope:'native-receipt-bound-development-preview',expected:3,running:3,stopped:0});
 }
 await refused(a.read(bind('vps','session-b')));
 await refused(a.read({...bind(),kind:'host-inventory'}));
 assert.deepEqual(calls,['laptop-a','vps-a','laptop-b']);
});
test('all five gates required before read and rechecked before disclosure',async()=>{
 for(const k of ['identity','mesh','privacy','security','owner']){
  let reads=0,calls=0;
  const routes=[route('laptop','session-a',b=>{reads++;return reply(b);})];
  for(const gate of [()=>false,()=>{throw Error('private');},()=>1]){
   await refused(createContainersSessionFixture(options(routes,{[k]:gate})).read(bind()));
   assert.equal(reads,0);
  }
  await refused(createContainersSessionFixture(options(routes,{[k]:()=>++calls===1})).read(bind()));
  assert.equal(reads,1);assert.equal(calls,2);
 }
});
test('reject invalid source, correlation and unsafe data',async()=>{
 for(const mutate of [
  r=>({...r,host:'vps'}),r=>({...r,resource:'other'}),r=>({...r,request:'other'}),
  r=>({...r,sourceRef:'unknown'}),r=>({...r,body:body.replace('"running":3','"running":2')}),
  r=>({...r,body:body.replace('"expected":3','"expected":3,"expected":3')}),
  r=>({...r,body:body.replace('"deploymentAuthorized":false','"deploymentAuthorized":true')}),
  r=>({...r,body:body.replace('"identityIntegrationVerified":false','"identityIntegrationVerified":true')}),
  r=>({...r,body:body+'\n'}),r=>({...r,body:'x'.repeat(2049)}),r=>({...r,receipt:'private'}),
 ]) await refused(createContainersSessionFixture(options([route('laptop','session-a',b=>mutate(reply(b)))])).read(bind()));
});
test('configuration and binding refuse duplicate routes, extra fields and accessors',async()=>{
 assert.throws(()=>createContainersSessionFixture(options([route('laptop','session-a'),route('laptop','session-a')])),/unavailable/);
 assert.throws(()=>createContainersSessionFixture(options([{...route('laptop','session-a'),sourceRef:'other'}])),/unavailable/);
 let invoked=0;
 const a=createContainersSessionFixture(options([route('laptop','session-a',b=>{invoked++;return reply(b);})]));
 await refused(a.read({...bind(),host:'laptop\n'}));
 await refused(a.read({...bind(),url:'https://invalid.example'}));
 await refused(a.read({...bind(),expiresAt:Date.now()-1}));
 await refused(a.read({...bind(),get host(){throw Error('getter executed');}}));
 assert.equal(invoked,0);
});
test('cancellation and in-flight admission fail closed',async()=>{
 let finish,started;
 const ready=new Promise(r=>{started=r;});
 const a=createContainersSessionFixture(options([route('laptop','session-a',b=>new Promise(r=>{finish=()=>r(reply(b));started();}))]));
 const abort=new AbortController();
 const pending=a.read(bind(),{signal:abort.signal});await ready;
 await refused(a.read(bind()));
 abort.abort();await refused(a.read(bind()));
 finish();await refused(pending);
 const prior=new AbortController();prior.abort();
 await refused(a.read(bind(),{signal:prior.signal}));
});

test('trusted fixture route registration is snapshotted and callback context is immutable',async()=>{
 const r=route('laptop','session-a');
 const a=createContainersSessionFixture(options([r],{identity:(_b,ctx)=>Object.isFrozen(ctx)}));
 r.host='vps';r.read=()=>{throw Error('changed')};
 assert.equal((await a.read(bind())).report.running,3);
 await refused(a.read(bind('vps')));
});
