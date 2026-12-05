import test from 'node:test';
import assert from 'node:assert/strict';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createCliLibraryStatusFixtureAdapter,WIRE,DIGEST,CONTRACT} from './cli-library-status.mjs';
const id='cli-library.status';
const clock=()=> '2026-12-05T00:00:00.000Z';
const allowed=()=>true;
function harness(options={},meshPermit=allowed) {
  const adapter=createCliLibraryStatusFixtureAdapter({transport:()=>WIRE,permit:allowed,privacyPermit:allowed,securityPermit:allowed,clock,...options});
  return createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'cli-library',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},adapters:{[id]:adapter},meshPermit,timeoutMs:200});
}
const read=h=>h.read({actor:'fixture.reader',capabilityId:id,operation:'status.read'});
test('fixed catalog operation and minimized projection',async()=>{
  const r=await read(harness({transport:({profile,operation})=>{assert.equal(profile,CONTRACT.profile);assert.equal(operation,'cli_catalog_status');return WIRE;}}));
  assert.equal(r.ok,true);
  assert.deepEqual(r.data,{state:'ok',observed_at:clock()});
  assert.equal(JSON.stringify(r).includes(DIGEST),false);
});
test('all four policy gates deny before owner transport',async()=>{
  let calls=0;const transport=()=>{calls++;return WIRE;};
  for(const key of ['permit','privacyPermit','securityPermit']){
    for(const deny of [()=>false,()=>1,()=>{throw Error('private');}]){
      assert.equal((await read(harness({transport,[key]:deny}))).error.code,'denied');
    }
  }
  assert.equal((await read(harness({transport},()=>false))).error.code,'denied');
  assert.equal(await createCliLibraryStatusFixtureAdapter({transport}).authorize('fixture.reader',{},undefined),false);
  assert.equal(calls,0);
});
test('wrong digest, duplicate keys, unexpected fields, raw content and oversized input refused',async()=>{
  for(const raw of [WIRE.replace(DIGEST,'0'.repeat(64)),WIRE.replace('"id":4','"id":4,"id":4'),WIRE.replace('"isError":false','"isError":false,"private":"secret"'),WIRE+'\n','x'.repeat(65537),null]){
    const r=await read(harness({transport:()=>raw}));
    assert.equal(r.ok,false);assert.equal(JSON.stringify(r).includes('secret'),false);
  }
});
test('security revocation before release prevents result and subsequent read',async()=>{
  let permitted=true,calls=0;
  const h=harness({securityPermit:()=>permitted,transport:()=>{calls++;permitted=false;return WIRE;}});
  assert.equal((await read(h)).error.code,'denied');
  assert.equal((await read(h)).error.code,'denied');
  assert.equal(calls,1);
});
test('accessor-backed registration and aborted context refuse without transport',async()=>{
  let calls=0;
  assert.throws(()=>createCliLibraryStatusFixtureAdapter({get transport(){calls++;return ()=>WIRE;}}));
  const a=createCliLibraryStatusFixtureAdapter({transport:()=>{calls++;return WIRE;}});
  const c=new AbortController();c.abort();
  assert.equal(await a.authorize('fixture.reader',{}, {signal:c.signal}),false);
  await assert.rejects(a.readStatus({signal:c.signal}));
  assert.equal(calls,0);
});

import {createModernCliLibraryStatusFixtureAdapter,MODERN_CONTRACT,MODERN_STATUS_REQUEST,MODERN_DISCOVER_REQUEST,MODERN_WIRE,MODERN_DISCOVER_WIRE} from './cli-library-status.mjs';
import {createSyntheticMcpToolBridge} from '../synthetic/mcp-tool-bridge.mjs';
import {createSyntheticStatelessMcpDispatcher,SYNTHETIC_MCP_VERSION} from '../synthetic/mcp-stateless-fixture.mjs';
const modernMeta=()=>({'io.modelcontextprotocol/protocolVersion':SYNTHETIC_MCP_VERSION,'io.modelcontextprotocol/clientCapabilities':{}});
const request=(method,params={})=>({jsonrpc:'2.0',id:1,method,params:{_meta:modernMeta(),...params}});
const name='mesh__cli-library_status__status_read';
const caller={authenticated:true,actor:'fixture.reader'};
function modernHarness(options={},meshPermit=allowed,limits={}) {
 const adapter=createModernCliLibraryStatusFixtureAdapter({transport:()=>MODERN_WIRE,permit:allowed,privacyPermit:allowed,securityPermit:allowed,clock,...options});
 return createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'cli-library',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},adapters:{[id]:adapter},meshPermit,timeoutMs:200,...limits});
}
function dispatcher(h,auth=c=>c.authenticated===true){
 return createSyntheticStatelessMcpDispatcher(createSyntheticMcpToolBridge(h,{resolveActor:c=>c.actor}),{isAuthenticated:auth});
}
const call=(server,context=caller,args={})=>server.dispatch(request('tools/call',{name,arguments:args}),context);
test('modern owner request is fixed and status projection traverses existing Mesh dispatcher',async()=>{
 let calls=0;
 const h=modernHarness({transport:({profile,operation,request:wire})=>{
   calls++;assert.equal(profile,MODERN_CONTRACT.profile);assert.equal(operation,'cli_catalog_status');
   assert.equal(wire,MODERN_STATUS_REQUEST);return MODERN_WIRE;
 }});
 const server=dispatcher(h);
 assert.deepEqual((await server.dispatch(request('server/discover'),caller)).result.supportedVersions,[SYNTHETIC_MCP_VERSION]);
 const listed=(await server.dispatch(request('tools/list'),caller)).result.tools;
 assert.equal(listed.length,1);assert.equal(listed[0].name,name);
 assert.equal(calls,0);
 const r=await call(server);
 assert.equal(r.result.isError,false);
 assert.deepEqual(JSON.parse(r.result.content[0].text),{evidence_status:'prototype',environment:'synthetic-local-only',state:'ok',observed_at:clock()});
 assert.equal(JSON.stringify(r).includes(DIGEST),false);assert.equal(calls,1);
 assert.equal(JSON.parse(MODERN_DISCOVER_REQUEST).method,'server/discover');
 assert.deepEqual(JSON.parse(MODERN_DISCOVER_WIRE).result.supportedVersions,[SYNTHETIC_MCP_VERSION]);
});
test('anonymous, forged model actor, wrong version and legacy initialization do not reach transport',async()=>{
 let calls=0;const server=dispatcher(modernHarness({transport:()=>{calls++;return MODERN_WIRE;}}));
 for(const method of ['server/discover','tools/list','tools/call']){
  const p=method==='tools/call'?{name,arguments:{}}:{};
  assert.ok((await server.dispatch(request(method,p),{...caller,authenticated:false})).error);
 }
 assert.ok((await call(server,caller,{actor:'fixture.reader'})).error);
 assert.ok((await server.dispatch(request('tools/list',{_meta:{...modernMeta(),'io.modelcontextprotocol/protocolVersion':'2025-11-25'}}),caller)).error);
 assert.ok((await server.dispatch(request('initialize'),caller)).error);
 assert.equal(calls,0);
});
test('modern profile refuses legacy fallback, wrong identity/digest, duplicate and extra fields',async()=>{
 for(const wire of [WIRE,MODERN_WIRE.replace(DIGEST,'0'.repeat(64)),MODERN_WIRE.replace('"id":4','"id":4,"id":4'),MODERN_WIRE.replace('"resultType":"complete"','"resultType":"partial"'),MODERN_WIRE.replace('goreecloud-cli-library-preview','forged-server'),MODERN_WIRE.replace('"isError":false','"isError":false,"private":"secret"'),'x'.repeat(65537)]){
  const r=await call(dispatcher(modernHarness({transport:()=>wire})));
  assert.equal(r.result.isError,true);assert.equal(JSON.stringify(r).includes('secret'),false);
 }
});
test('all independent modern policy denials precede owner call; revocation withholds result',async()=>{
 let calls=0;const transport=()=>{calls++;return MODERN_WIRE;};
 for(const k of ['permit','privacyPermit','securityPermit']){
  assert.equal((await call(dispatcher(modernHarness({transport,[k]:()=>false})))).result.isError,true);
 }
 assert.equal((await call(dispatcher(modernHarness({transport},()=>false)))).result.isError,true);
 assert.equal(calls,0);
 for(const k of ['permit','privacyPermit','securityPermit']){
  let allow=true;
  const server=dispatcher(modernHarness({[k]:()=>allow,transport:()=>{allow=false;return MODERN_WIRE;}}));
  assert.equal((await call(server)).result.isError,true);
 }
 let allow=true;
 const server=dispatcher(modernHarness({transport:()=>{allow=false;return MODERN_WIRE;}}),()=>allow);
 const r=await call(server);assert.ok(r.error||r.result.isError);
});
test('noncooperative modern owner retains bounded capacity after timeout',async()=>{
 let settle,calls=0;
 const h=modernHarness({transport:()=>{calls++;return new Promise(r=>{settle=r;});}},allowed,{timeoutMs:30,maxConcurrentReads:1});
 assert.equal((await read(h)).error.code,'timed_out');
 assert.equal((await read(h)).error.code,'unavailable');
 assert.equal(calls,1);settle(MODERN_WIRE);
 await new Promise(r=>setImmediate(r));
 assert.equal((await read(h)).error.code,'timed_out');assert.equal(calls,2);settle(MODERN_WIRE);
});

import {createCliLibraryIdentityFixtureReader} from '../identity-contracts/identity-verified-reader.mjs';
const fictionalBearer='a'.repeat(24)+'.'+'b'.repeat(24)+'.'+'c'.repeat(24);
const fixedScope={tenantId:'synthetic-family',resource:'cli-library.status',action:'read'};
test('fixed Identity reader admits only explicit trusted decision and fixed CLI scope',async()=>{
 let reads=0,checks=0;
 const h=modernHarness({transport:()=>{reads++;return MODERN_WIRE;},permit:actor=>actor==='fixture.cli-library-identity-verified'});
 const reader=createCliLibraryIdentityFixtureReader({harness:h,verifyBearer:(bearer,scope)=>{
   checks++;assert.equal(bearer,fictionalBearer);assert.deepEqual(scope,fixedScope);assert.equal(Object.isFrozen(scope),true);return true;
 },timeoutMs:200,maxConcurrent:1});
 for(const extra of [{actor:'fixture.reader'},{tenantId:'other'},{resource:'other'},{action:'write'}]){
   assert.equal((await reader.read({bearer:fictionalBearer,...extra})).error.code,'denied');
 }
 assert.equal(checks,0);assert.equal(reads,0);
 assert.deepEqual((await reader.read({bearer:fictionalBearer})).data,{state:'ok',observed_at:clock()});
 assert.equal(checks,1);assert.equal(reads,1);
});
test('Identity denials and canceled admission never reach CLI owner',async()=>{
 let reads=0;const h=modernHarness({transport:()=>{reads++;return MODERN_WIRE;}});
 for(const verifyBearer of [()=>false,()=>1,()=>{throw Error('private');},async()=>false]){
   const r=createCliLibraryIdentityFixtureReader({harness:h,verifyBearer,timeoutMs:100,maxConcurrent:1});
   assert.deepEqual(await r.read({bearer:fictionalBearer}),{ok:false,error:{code:'denied'}});
 }
 const r=createCliLibraryIdentityFixtureReader({harness:h,verifyBearer:()=>true,timeoutMs:100,maxConcurrent:1});
 const controller=new AbortController();controller.abort();
 assert.equal((await r.read({bearer:fictionalBearer},{signal:controller.signal})).error.code,'denied');
 assert.equal(reads,0);
});
test('trusted host visibility gate hides CLI library from denied principals and blocks direct call',async()=>{
 let reads=0;
 const h=modernHarness({transport:()=>{reads++;return MODERN_WIRE;}});
 let enabled=true;
 const server=createSyntheticStatelessMcpDispatcher(createSyntheticMcpToolBridge(h,{resolveActor:c=>c.actor}),{
   isAuthenticated:c=>c.authenticated===true,
   isToolAuthorized:(c,tool)=>enabled&&c.actor==='fixture.reader'&&tool===name,
 });
 const stranger={authenticated:true,actor:'fixture.stranger'};
 assert.deepEqual((await server.dispatch(request('tools/list'),stranger)).result.tools,[]);
 assert.ok((await call(server,stranger)).error);
 assert.equal(reads,0);
 assert.equal((await server.dispatch(request('tools/list'),caller)).result.tools.length,1);
 assert.equal((await call(server)).result.isError,false);assert.equal(reads,1);
 enabled=false;
 assert.deepEqual((await server.dispatch(request('tools/list'),caller)).result.tools,[]);
 assert.ok((await call(server)).error);assert.equal(reads,1);
});
test('permission-aware discovery fails closed on malformed decisions and rechecks revocation',async()=>{
 const h=modernHarness();
 for(const check of [()=>false,()=>1,()=>{throw Error('private');},async()=>true]){
  const server=createSyntheticStatelessMcpDispatcher(createSyntheticMcpToolBridge(h,{resolveActor:c=>c.actor}),{isAuthenticated:()=>true,isToolAuthorized:check});
  assert.deepEqual((await server.dispatch(request('tools/list'),caller)).result.tools,[]);
  assert.ok((await call(server)).error);
 }
 let checks=0;
 const s=createSyntheticStatelessMcpDispatcher(createSyntheticMcpToolBridge(h,{resolveActor:c=>c.actor}),{isAuthenticated:()=>true,isToolAuthorized:()=>++checks===1});
 assert.ok((await s.dispatch(request('tools/list'),caller)).error);
});

import {createCliLibraryVisibilityFixture,STATUS_TOOL,PRIVACY,SECURITY} from './cli-library-status.mjs';
test('composed visibility requires all five explicit fixed-scope decisions before any owner read',async()=>{
 let reads=0;const h=modernHarness({transport:()=>{reads++;return MODERN_WIRE;}});
 const keys=['identityPermit','meshPermit','ownerPermit','privacyPermit','securityPermit'];
 const good=Object.fromEntries(keys.map(k=>[k,()=>true]));
 const build=opts=>createSyntheticStatelessMcpDispatcher(createSyntheticMcpToolBridge(h,{resolveActor:c=>c.actor}),{
  isAuthenticated:c=>c.authenticated===true,isToolAuthorized:createCliLibraryVisibilityFixture(opts),
 });
 for(const key of keys){
  for(const invalid of [undefined,()=>false,()=>1,()=>({allowed:true}),async()=>true,()=>{throw Error('private');}]){
   const opts={...good};if(invalid===undefined)delete opts[key];else opts[key]=invalid;
   const s=build(opts);
   assert.deepEqual((await s.dispatch(request('tools/list'),caller)).result.tools,[]);
   assert.ok((await call(s)).error);
  }
 }
 assert.equal(reads,0);
 assert.equal(createCliLibraryVisibilityFixture(good)(caller,'mesh__other__status_read'),false);
 const server=build({...good,identityPermit:(actor,scope)=>actor===caller.actor&&scope.resource==='cli-library.status'&&scope.action==='read',privacyPermit:(_a,p)=>p===PRIVACY,securityPermit:(_a,s)=>s===SECURITY});
 assert.equal((await server.dispatch(request('tools/list'),caller)).result.tools[0].name,STATUS_TOOL);
 assert.equal((await call(server)).result.isError,false);assert.equal(reads,1);
});
test('withdrawal or security denial after owner read suppresses release and subsequent discovery',async()=>{
 for(const revoked of ['privacyPermit','securityPermit','identityPermit']){
  let allowedNow=true,reads=0;
  const h=modernHarness({transport:()=>{reads++;allowedNow=false;return MODERN_WIRE;}});
  const opts={identityPermit:allowed,meshPermit:allowed,ownerPermit:allowed,privacyPermit:allowed,securityPermit:allowed,[revoked]:()=>allowedNow};
  const server=createSyntheticStatelessMcpDispatcher(createSyntheticMcpToolBridge(h,{resolveActor:c=>c.actor}),{isAuthenticated:c=>c.authenticated===true,isToolAuthorized:createCliLibraryVisibilityFixture(opts)});
  assert.equal((await server.dispatch(request('tools/list'),caller)).result.tools.length,1);
  const response=await call(server);
  assert.ok(response.error);assert.equal(reads,1);
  assert.deepEqual((await server.dispatch(request('tools/list'),caller)).result.tools,[]);
  assert.ok((await call(server)).error);assert.equal(reads,1);
 }
});
test('unrelated privacy purpose or Wardveil health cannot substitute for explicit scoped decisions',async()=>{
 let reads=0;
 const h=modernHarness({transport:()=>{reads++;return MODERN_WIRE;}});
 const opts={identityPermit:allowed,meshPermit:allowed,ownerPermit:allowed,privacyPermit:(_a,p)=>p.purpose==='demo-local-metrics',securityPermit:(_a,s)=>s.operation==='wardveil.health.read'};
 for(const policy of [opts,{...opts,privacyPermit:allowed}]){
  const s=createSyntheticStatelessMcpDispatcher(createSyntheticMcpToolBridge(h,{resolveActor:c=>c.actor}),{isAuthenticated:()=>true,isToolAuthorized:createCliLibraryVisibilityFixture(policy)});
  assert.deepEqual((await s.dispatch(request('tools/list'),caller)).result.tools,[]);
  assert.ok((await call(s)).error);
 }
 assert.equal(reads,0);
 assert.throws(()=>createCliLibraryVisibilityFixture({get privacyPermit(){throw Error('must not evaluate');}}));
});
