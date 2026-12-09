import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash,generateKeyPairSync,randomBytes,sign} from 'node:crypto';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createSyntheticMcpToolBridge} from '../synthetic/mcp-tool-bridge.mjs';
import {createContextReceiptVerifier,createAuthenticatedContextSourceFixtureAdapter,CONTEXT_SOURCE_CONTRACT} from './context-source.mjs';

const id=CONTEXT_SOURCE_CONTRACT.capability;
const epoch=Date.parse('2026-12-06T17:00:00.000Z');
const clean=JSON.stringify({state:'verified-local-snapshot',root_records:6,discovery_records:2,records_verified:8,permissions_granted:false,provider_transmission_authorized:false,repository_instruction_review_complete:false})+'\n';
function fixture() {
  const {privateKey,publicKey}=generateKeyPairSync('ed25519');
  const der=publicKey.export({format:'der',type:'spki'});
  let now=epoch;
  const config={publicKeyDer:der.toString('base64url'),keySha256:createHash('sha256').update(der).digest('hex'),now:()=>now};
  const payload=(extra={})=>({schema_version:1,domain:'goreecloud.synthetic.context-receipt.v1',capability:id,ucli_ref:CONTEXT_SOURCE_CONTRACT.ucliRef,ai_ref:CONTEXT_SOURCE_CONTRACT.aiRef,receipt_id:randomBytes(16).toString('hex'),completed_at:new Date(epoch).toISOString(),receipt:clean,...extra});
  const signed=(p=payload(),key=privateKey)=>{const text=typeof p==='string'?p:JSON.stringify(p);return JSON.stringify({payload:text,signature:sign(null,Buffer.from(text),key).toString('base64url')})+'\n';};
  return {config,payload,signed,setNow:x=>{now=x;}};
}
const read=h=>h.read({actor:'fixture.reader',capabilityId:id});
function harness(f,options={},meshPermit=()=>true) {
  return createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},
    adapters:{[id]:createAuthenticatedContextSourceFixtureAdapter({transport:()=>f.signed(),permit:()=>true,privacyPermit:()=>true,securityPermit:()=>true,...options},f.config)},meshPermit,timeoutMs:100});
}
test('valid signature preserves acquisition time and returns only minimized projection',()=>{
  const f=fixture(),v=createContextReceiptVerifier(f.config);
  f.setNow(epoch+500);
  assert.deepEqual(v.project(f.signed()),{state:'ok',observed_at:new Date(epoch).toISOString()});
});
test('pin mismatch, wrong key type and accessor configuration fail closed',()=>{
  const f=fixture();
  assert.throws(()=>createContextReceiptVerifier({...f.config,keySha256:'0'.repeat(64)}));
  const der=generateKeyPairSync('x25519').publicKey.export({format:'der',type:'spki'});
  assert.throws(()=>createContextReceiptVerifier({publicKeyDer:der.toString('base64url'),keySha256:createHash('sha256').update(der).digest('hex')}));
  let called=false;
  assert.throws(()=>createContextReceiptVerifier({get publicKeyDer(){called=true;return f.config.publicKeyDer;}}));assert.equal(called,false);
});
test('wrong signer, tampered payload, bad signature, unsigned and duplicate envelopes rejected',()=>{
  const f=fixture(),v=createContextReceiptVerifier(f.config),raw=f.signed(),env=JSON.parse(raw);
  const foreign=fixture();
  const bad=[foreign.signed(),JSON.stringify({...env,payload:env.payload.replace('verified-local-snapshot','tampered')})+'\n',
    JSON.stringify({...env,signature:'A'.repeat(86)})+'\n',clean,raw.replace('"signature":','"extra":0,"signature":'),raw.replace('"signature":','"signature":"x","signature":'),raw+'\n','x'.repeat(2049)];
  // Tamper with the real nested encoded payload independently of JSON escaping.
  bad.push(JSON.stringify({...env,payload:env.payload.replace('verified-local-snapshot','other')})+'\n');
  for(const x of bad)assert.throws(()=>v.project(x),/context status unavailable/);
  assert.equal(v.project(raw).state,'ok');
});
test('signed wrong scope, source revisions, extra fields and contradictory summary rejected',()=>{
  const f=fixture(),v=createContextReceiptVerifier(f.config);
  for(const extra of [{schema_version:2},{domain:'other'},{capability:'fixture.other'},{ucli_ref:'0'.repeat(40)},{ai_ref:'0'.repeat(40)},{receipt_id:'bad'},{receipt:clean.replace('permissions_granted":false','permissions_granted":true')},{private:'fictional path'}])
    assert.throws(()=>v.project(f.signed(f.payload(extra))));
  const p=f.payload(),dup=JSON.stringify(p).replace('"schema_version":1','"schema_version":1,"schema_version":1');
  assert.throws(()=>v.project(f.signed(dup)));
});
test('future, expired and clock rollback refused; fresh recovery',()=>{
  const f=fixture(),v=createContextReceiptVerifier(f.config);
  assert.throws(()=>v.project(f.signed(f.payload({completed_at:new Date(epoch+1).toISOString()}))));
  f.setNow(epoch+60000);assert.throws(()=>v.project(f.signed()));
  const fresh=()=>f.signed(f.payload({completed_at:new Date(epoch+60000).toISOString()}));
  assert.equal(v.project(fresh()).state,'ok');
  f.setNow(epoch+59999);assert.throws(()=>v.project(fresh()));
  f.setNow(epoch+60000);assert.equal(v.project(fresh()).state,'ok');
});
test('single-use replay, bounded capacity and expired-ID pruning',()=>{
  const f=fixture(),v=createContextReceiptVerifier(f.config),raw=f.signed();
  assert.equal(v.project(raw).state,'ok');assert.throws(()=>v.project(raw));
  for(let i=1;i<256;i++)assert.equal(v.project(f.signed()).state,'ok');
  assert.throws(()=>v.project(f.signed()));
  f.setNow(epoch+60000);assert.throws(()=>v.project(raw));
  assert.equal(v.project(f.signed(f.payload({completed_at:new Date(epoch+60000).toISOString()}))).state,'ok');
});
test('independent grants, replay and no caller arguments through bridge',async()=>{
  const f=fixture();let calls=0,allowed=false,raw=f.signed();
  const h=harness(f,{permit:()=>allowed,transport:()=>{calls++;return raw;}});
  assert.equal((await read(h)).error.code,'denied');assert.equal(calls,0);
  allowed=true;
  const bridge=createSyntheticMcpToolBridge(h,{resolveActor:()=> 'fixture.reader'}),name=bridge.listTools()[0].name;
  for(const args of [{publicKeyDer:'x'},{keySha256:'x'},{signature:'x'},{receipt:'x'},{command:'x'}])assert.equal((await bridge.callTool(name,args,{})).isError,true);
  assert.equal(calls,0);
  assert.deepEqual(JSON.parse((await bridge.callTool(name,{},{})).content[0].text),{evidence_status:'prototype',environment:'synthetic-local-only',state:'ok',observed_at:new Date(epoch).toISOString()});
  assert.equal((await read(h)).error.code,'unavailable');raw=f.signed();assert.equal((await read(h)).ok,true);
  allowed=false;assert.equal((await read(h)).error.code,'denied');assert.equal(calls,3);
  for(const field of ['privacyPermit','securityPermit'])assert.equal((await read(harness(f,{[field]:()=>false}))).error.code,'denied');
  assert.equal((await read(harness(f,{},()=>false))).error.code,'denied');
});
test('late transport receipt not consumed and unsigned fallback absent',async()=>{
  const f=fixture(),raw=f.signed();let release,late=true;
  const pending=new Promise(r=>release=r);
  const h=harness(f,{transport:()=>late?pending:raw});
  assert.equal((await read(h)).error.code,'timed_out');
  release(raw);await new Promise(r=>setImmediate(r));late=false;
  assert.equal((await read(h)).ok,true);assert.equal((await read(h)).error.code,'unavailable');
  assert.equal((await read(harness(f,{transport:()=>clean}))).error.code,'unavailable');
});
