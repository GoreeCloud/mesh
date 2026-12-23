import test from 'node:test';
import assert from 'node:assert/strict';
import {createSyntheticHarness, CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createSyntheticMcpToolBridge} from '../synthetic/mcp-tool-bridge.mjs';
import {createZipAuditFixtureAdapter, projectZipAuditReceipt, ZIP_AUDIT_CONTRACT} from './zip-audit.mjs';

const id = ZIP_AUDIT_CONTRACT.capability;
const now = '2026-12-07T19:00:00.000Z';
const receipt = overrides => JSON.stringify({
  schema_version:1, kind:'ucli-zip-metadata-audit', payload_verified:false,
  extraction_authorized:false, ok:true, member_count:1, file_count:1,
  directory_count:0, declared_bytes:9, declared_compressed_bytes:9, findings:[],
  ...overrides,
}, null, 2) + '\n';
function fixture(options={}, meshPermit=()=>true) {
  return createSyntheticHarness({
    manifest:{schema_version:CONTRACT_VERSION, environment:'synthetic-local-only',
      capabilities:[{id, owner:'ucli', version:'0.0.1-fixture', operation:'status.read',
        sensitivity:'synthetic', evidence_status:'prototype'}]},
    adapters:{[id]:createZipAuditFixtureAdapter({transport:()=>receipt(), permit:()=>true,
      privacyPermit:()=>true, securityPermit:()=>true, clock:()=>now, ...options})},
    meshPermit, timeoutMs:150,
  });
}
const read = h => h.read({actor:'fixture.reader', capabilityId:id, operation:'status.read'});

test('passes only status and time for success, findings and entry-limit refusal', async () => {
  const overflow = {ok:false, member_count:2049, file_count:null, directory_count:null,
    declared_bytes:null, declared_compressed_bytes:null, findings:['member-limit']};
  for (const [input, expected] of [[{}, 'ok'], [{ok:false, findings:['unsafe-path']}, 'degraded'], [overflow, 'degraded']]) {
    const raw = receipt(input);
    assert.equal(projectZipAuditReceipt(raw), expected);
    assert.deepEqual((await read(fixture({transport:()=>raw}))).data, {state:expected, observed_at:now});
  }
});

test('four independent permission gates deny before transport', async () => {
  let calls=0;
  const transport=()=>{calls++;return receipt();};
  for (const key of ['permit','privacyPermit','securityPermit']) {
    for (const deny of [()=>false, ()=>1, ()=>{throw Error('private');}]) {
      assert.equal((await read(fixture({transport,[key]:deny}))).error.code, 'denied');
    }
  }
  assert.equal((await read(fixture({transport},()=>false))).error.code, 'denied');
  assert.equal(calls,0);
});

test('malformed, contradictory or extra metadata fails closed without leaking', async () => {
  for (const input of [receipt({private:'sensitive'}), receipt({schema_version:2}),
    receipt({payload_verified:true}), receipt({extraction_authorized:true}),
    receipt({ok:false}), receipt({ok:false,findings:['private']}), receipt({directory_count:1}),
    receipt({declared_bytes:134217729}), receipt({member_count:2049}),
    receipt({ok:false,findings:['unsafe-path','unsafe-path']}),
    receipt().replace('"ok": true', '"ok": true, "ok": true'), receipt()+'\n', 'x'.repeat(2049)]) {
    assert.throws(()=>projectZipAuditReceipt(input), /fixture unavailable/);
    const result = await read(fixture({transport:()=>input}));
    assert.equal(result.error.code, 'unavailable');
    assert.doesNotMatch(JSON.stringify(result), /sensitive|declared_bytes/);
  }
});

test('MCP bridge rejects caller path, upload, URL and operation; no unauthorized transport', async () => {
  let calls=0;
  const h=fixture({transport:p=>{calls++;assert.deepEqual(Object.keys(p).sort(), ['signal','tool']);return receipt();}});
  const bridge=createSyntheticMcpToolBridge(h,{resolveActor:()=> 'fixture.reader'});
  const tool=bridge.listTools()[0].name;
  for (const input of [{path:'private'}, {url:'private'}, {archive:'private'}, {extract:true}]) {
    assert.equal((await bridge.callTool(tool,input,{})).isError,true);
  }
  assert.equal(calls,0);
  const res=await bridge.callTool(tool,{},{});
  assert.deepEqual(JSON.parse(res.content[0].text), {environment:'synthetic-local-only', evidence_status:'prototype', state:'ok', observed_at:now});
  assert.equal(calls,1);
});

test('transient outage recovers and later revocation stops transport', async () => {
  let available=false, allow=true, calls=0;
  const h=fixture({permit:()=>allow, transport:()=>{calls++;if(!available)throw Error('private');return receipt();}});
  assert.equal((await read(h)).error.code, 'unavailable');
  available=true;
  assert.equal((await read(h)).ok,true);
  allow=false;
  assert.equal((await read(h)).error.code, 'denied');
  assert.equal(calls,2);
});

test('a grant withdrawn during the fixed read suppresses the projection', async () => {
  let granted=true, calls=0;
  const h=fixture({permit:()=>granted, transport:()=>{calls++;granted=false;return receipt();}});
  const result=await read(h);
  assert.equal(result.error.code,'denied');
  assert.equal(result.data,undefined);
  assert.equal(calls,1);
});
