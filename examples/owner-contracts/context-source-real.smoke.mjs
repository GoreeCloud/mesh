// Owner-local synthetic qualification only; pins are unmerged candidate revisions.
// Never use this fixture with an enrolled helper or real context.
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {createHash,generateKeyPairSync,randomBytes,sign} from 'node:crypto';
import {mkdtempSync,rmSync,realpathSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,isAbsolute} from 'node:path';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createContextSourceFixtureAdapter,createAuthenticatedContextSourceFixtureAdapter,CONTEXT_SOURCE_CONTRACT} from './context-source.mjs';

assert.equal(process.argv.length,4);
const sources=process.argv.slice(2).map(p=>{assert.ok(isAbsolute(p));return realpathSync(p);});
for(const [index,ref] of [CONTEXT_SOURCE_CONTRACT.ucliRef,CONTEXT_SOURCE_CONTRACT.aiRef].entries()){
  const revision=spawnSync('git',['-C',sources[index],'rev-parse','HEAD'],{encoding:'utf8',timeout:2000,maxBuffer:1024});
  assert.equal(revision.status,0);assert.equal(revision.stdout.trim(),ref);
  const clean=spawnSync('git',['-C',sources[index],'status','--porcelain','--untracked-files=all'],{encoding:'utf8',timeout:3000,maxBuffer:4096});
  assert.equal(clean.status,0);assert.equal(clean.stdout,'');
}
const home=mkdtempSync(join(tmpdir(),'mesh-context-source-'));
const worker=`import hashlib,json,sys
sys.path[:0]=[sys.argv[1],sys.argv[1]+'/tests',sys.argv[2]+'/server']
from test_context_source import ContextSourceTests
from ucli import context_source as ucli
from app import instruction_context as ai
assert ucli.RECORDS==ai.RECORDS
fixture=ContextSourceTests()
fixture.setUp()
try:
 fixture.mode.write_text(sys.argv[3])
 raw=fixture.manifest.read_bytes()
 try:
  acquired=fixture.acquire()
  admitted=ai.admit_local_context(dict(acquired),raw,hashlib.sha256(raw).hexdigest())
  assert sys.argv[3]=='clean' and len(fixture.calls())==9
  print(json.dumps(admitted.summary(),separators=(',',':')))
 except ucli.AcquisitionRefused:
  assert sys.argv[3] in ('drift','outage') and len(fixture.calls())==2
  print('{"state":"refused"}')
  sys.exit(1)
finally:
 fixture.doCleanups()
`;
try {
  const run=(mode,expected)=>{
    const r=spawnSync('/usr/bin/python3',['-I','-B','-c',worker,...sources,mode],{cwd:home,env:{HOME:home,PATH:'/usr/bin:/bin',LANG:'C.UTF-8',TMPDIR:home},encoding:'utf8',timeout:20000,maxBuffer:1024});
    assert.equal(r.error,undefined);assert.equal(r.status,expected);assert.equal(r.stderr,'');return r.stdout;
  };
  // Produce the receipts separately. The status transport never starts the worker.
  const success=run('clean',0),drift=run('drift',1),outage=run('outage',1),recovered=run('clean',0);
  let raw=success,allowed=false,calls=0;
  const id=CONTEXT_SOURCE_CONTRACT.capability;
  const adapter=createContextSourceFixtureAdapter({permit:()=>allowed,privacyPermit:()=>true,securityPermit:()=>true,transport:()=>{calls++;return raw;}});
  const h=createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},adapters:{[id]:adapter},meshPermit:()=>true,timeoutMs:1000});
  const read=()=>h.read({actor:'fixture.reader',capabilityId:id});
  assert.equal((await read()).error.code,'denied');assert.equal(calls,0);allowed=true;
  assert.equal((await read()).data.state,'ok');
  raw=drift;assert.equal((await read()).error.code,'unavailable');
  raw=outage;assert.equal((await read()).error.code,'unavailable');
  raw=recovered;assert.equal((await read()).data.state,'ok');
  allowed=false;assert.equal((await read()).error.code,'denied');assert.equal(calls,4);
  // Separate ephemeral synthetic signer; no real credential or attestation.
  const {privateKey,publicKey}=generateKeyPairSync('ed25519');
  const der=publicKey.export({format:'der',type:'spki'});
  const config={publicKeyDer:der.toString('base64url'),keySha256:createHash('sha256').update(der).digest('hex')};
  const completedReceipt=run('clean',0),completedAt=new Date().toISOString();
  const payload=JSON.stringify({schema_version:1,domain:'goreecloud.synthetic.context-receipt.v1',capability:id,ucli_ref:CONTEXT_SOURCE_CONTRACT.ucliRef,ai_ref:CONTEXT_SOURCE_CONTRACT.aiRef,receipt_id:randomBytes(16).toString('hex'),completed_at:completedAt,receipt:completedReceipt});
  const signed=JSON.stringify({payload,signature:sign(null,Buffer.from(payload),privateKey).toString('base64url')})+'\n';
  const authenticated=createAuthenticatedContextSourceFixtureAdapter({permit:()=>true,privacyPermit:()=>true,securityPermit:()=>true,transport:()=>signed},config);
  const h2=createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},adapters:{[id]:authenticated},meshPermit:()=>true,timeoutMs:1000});
  const read2=()=>h2.read({actor:'fixture.reader',capabilityId:id});
  assert.deepEqual((await read2()).data,{state:'ok',observed_at:completedAt});
  assert.equal((await read2()).error.code,'unavailable');
  console.log('PASS exact synthetic UCLI-to-AI context receipt -> Mesh status: clean, drift, outage, recovery, denial, authenticated receipt and replay refusal');
} finally {rmSync(home,{recursive:true,force:true});}
