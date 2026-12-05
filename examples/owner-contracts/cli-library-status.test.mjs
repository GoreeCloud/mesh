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
