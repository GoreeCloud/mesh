import test from 'node:test';
import assert from 'node:assert/strict';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createSyntheticMcpToolBridge} from '../synthetic/mcp-tool-bridge.mjs';
import {createHeadlessWikiFixtureAdapter,projectHeadlessWikiReceipt,HEADLESS_WIKI_CONTRACT} from './headless-wiki.mjs';
const id=HEADLESS_WIKI_CONTRACT.capability;
const clean={schema_version:1,ok:true,status:'complete',files_expected:1,files_verified:1,changed:0,missing:0,unexpected:0,links_checked:1,links_missing:0,links_invalid:0,links_skipped:0,inventories_verified:2,inventories_changed:0,snapshot_atomic:false};
const body=x=>JSON.stringify(x,null,2)+'\n';
const now='2026-12-06T15:00:00.000Z';
function harness(options={},meshPermit=()=>true) {
 return createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},
 adapters:{[id]:createHeadlessWikiFixtureAdapter({transport:()=>body(clean),permit:()=>true,privacyPermit:()=>true,securityPermit:()=>true,clock:()=>now,...options})},meshPermit,timeoutMs:150});
}
const read=h=>h.read({actor:'fixture.reader',capabilityId:id});
test('complete clean and drift receipt projection',async()=>{
 assert.deepEqual((await read(harness())).data,{state:'ok',observed_at:now});
 assert.deepEqual((await read(harness({transport:()=>body({...clean,ok:false,files_verified:0,changed:1,links_checked:0})}))).data,{state:'degraded',observed_at:now});
});
test('closed receipt schema and contradiction refusal',async()=>{
 for(const raw of [body({...clean,status:'refused'}),body({...clean,ok:false}),body({...clean,snapshot_atomic:true}),body({...clean,files_verified:0}),body({...clean,inventories_verified:3}),body({...clean,private:'secret'}),body(clean).replace('"ok": true','"ok": true, "ok": true'),body(clean)+'\n',null,'x'.repeat(2049)]){
  assert.throws(()=>projectHeadlessWikiReceipt(raw));
  const out=await read(harness({transport:()=>raw}));assert.equal(out.ok,false);assert.equal(JSON.stringify(out).includes('secret'),false);
 }
});
test('independent deny-first grants',async()=>{
 let calls=0;const transport=()=>{calls++;return body(clean);};
 for(const field of ['permit','privacyPermit','securityPermit'])for(const deny of [()=>false,()=>1,()=>{throw Error('private');}])
  assert.equal((await read(harness({transport,[field]:deny}))).error.code,'denied');
 assert.equal((await read(harness({transport},()=>false))).error.code,'denied');assert.equal(calls,0);
});
test('bridge denies config, paths and commands; projection minimized',async()=>{
 let calls=0;const h=harness({transport:args=>{calls++;assert.deepEqual(Object.keys(args).sort(),['signal','tool']);assert.equal(args.tool,id);return body(clean);}});
 const bridge=createSyntheticMcpToolBridge(h,{resolveActor:()=> 'fixture.reader'});const name=bridge.listTools()[0].name;
 for(const args of [{config:'private'},{root:'private'},{manifest:'private'},{command:'private'}])assert.equal((await bridge.callTool(name,args,{})).isError,true);
 assert.equal(calls,0);const x=await bridge.callTool(name,{},{});assert.equal(JSON.parse(x.content[0].text).state,'ok');assert.equal(JSON.stringify(x).includes('files_verified'),false);
});
test('outage, recovery, revocation and accessor rejection',async()=>{
 let allowed=true,available=false,calls=0;
 const h=harness({permit:()=>allowed,transport:()=>{calls++;if(!available)throw Error('private');return body(clean);}});
 assert.equal((await read(h)).error.code,'unavailable');available=true;assert.equal((await read(h)).ok,true);
 allowed=false;assert.equal((await read(h)).error.code,'denied');assert.equal(calls,2);
 assert.throws(()=>createHeadlessWikiFixtureAdapter({get transport(){throw Error('accessor');}}));
});
test('late permit does not start transport after deadline',async()=>{
 let release,calls=0;const hold=new Promise(r=>release=r);
 const h=harness({permit:()=>hold,transport:()=>{calls++;return body(clean);}});
 assert.equal((await read(h)).error.code,'timed_out');release(true);await new Promise(r=>setImmediate(r));assert.equal(calls,0);
});
