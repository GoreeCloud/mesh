// Opt-in actual pinned UCLI source smoke, fixed synthetic document only.
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdtempSync,writeFileSync,readFileSync,rmSync,realpathSync,readdirSync,renameSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {tmpdir} from 'node:os';
import {join,isAbsolute} from 'node:path';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createDocumentorMetadataFixtureAdapter,DOCUMENTOR_METADATA_CONTRACT} from './documentor-metadata.mjs';
import {parseIdentityDecision,fixturePolicyRequest} from './documentor-identity-policy.mjs';
import {parseChoicesDecision,PRIVACY_POLICY_SOURCE} from './documentor-privacy-policy.mjs';
import {parseSecurityDecision} from './documentor-security-policy.mjs';
assert.ok(process.argv.length>=3&&process.argv.length<=6);
const security=process.argv[5];
if(security) assert.ok(isAbsolute(security));
const privacy=process.argv[4];
if(privacy) assert.ok(isAbsolute(privacy));
const identity=process.argv[3];
if(identity) assert.ok(isAbsolute(identity));
assert.ok(isAbsolute(process.argv[2]));
const source=realpathSync(process.argv[2]);
const git=(...args)=>spawnSync('/usr/bin/git',['-C',source,...args],{encoding:'utf8',timeout:3000,maxBuffer:4096});
const rev=git('rev-parse','HEAD'), clean=git('status','--porcelain','--untracked-files=all');
assert.equal(rev.status,0);assert.equal(rev.stdout.trim(),DOCUMENTOR_METADATA_CONTRACT.sourceRef);
assert.equal(clean.status,0);assert.equal(clean.stdout,'');
const root=mkdtempSync(join(tmpdir(),'mesh-documentor-metadata-'));
const doc=join(root,'synthetic.md');
const privacyRoot=privacy?mkdtempSync(join(tmpdir(),'mesh-documentor-choices-')):null;
const statePath=privacyRoot?join(privacyRoot,'choices.json'):null;
const valid='# Synthetic document\n\n| Document control | Value |\n| --- | --- |\n| Internal document revision | rev.1 |\n| Last edited | 2020-01-01T00:00:00Z |\n\n## Body\nSynthetic content.\n';
try {
  let permitted=false,calls=0,policyState='revoked',securityState='allow',holdBeforeDisclosure=false;
  const permit=()=>{
    if(!identity) return permitted;
    const r=spawnSync(identity,['evaluate'],{cwd:root,env:{HOME:root,PATH:'/usr/bin:/bin',LANG:'C.UTF-8'},encoding:'utf8',timeout:1000,maxBuffer:256,input:JSON.stringify(fixturePolicyRequest(policyState))+'\n'});
    return !r.error&&r.status===0&&!r.stderr&&parseIdentityDecision(r.stdout);
  };
  const purpose=PRIVACY_POLICY_SOURCE.purpose;
  const choice=(...args)=>spawnSync(privacy,[...args,'--state',statePath],{cwd:privacyRoot,env:{HOME:privacyRoot,PATH:'/usr/bin:/bin',LANG:'C.UTF-8'},encoding:'utf8',timeout:1000,maxBuffer:2048});
  const changeChoice=(...args)=>{const r=choice(...args);assert.ok(!r.error&&r.status===0&&!r.stderr);};
  const privacyPermit=()=>{
    if(!privacy) return true;
    const r=choice('check','--purpose',purpose);
    return !r.error&&r.status===0&&!r.stderr&&parseChoicesDecision(r.stdout);
  };
  const securityPermit=()=>{
    if(!security) return true;
    const r=spawnSync(security,[securityState],{cwd:root,env:{HOME:root,PATH:'/usr/bin:/bin',LANG:'C.UTF-8'},encoding:'utf8',timeout:1000,maxBuffer:256});
    return !r.error&&r.status===0&&!r.stderr&&parseSecurityDecision(r.stdout);
  };
  const id=DOCUMENTOR_METADATA_CONTRACT.capability;
  const adapter=createDocumentorMetadataFixtureAdapter({permit,privacyPermit,securityPermit,transport:({tool})=>{
    calls++;
    assert.equal(tool,DOCUMENTOR_METADATA_CONTRACT.tool);
    const digest=createHash('sha256').update(readFileSync(doc)).digest('hex');
    const messages=[
      {jsonrpc:'2.0',id:1,method:'initialize',params:{protocolVersion:'2025-11-25',capabilities:{},clientInfo:{name:'mesh-qualification',version:'0.0.1'}}},
      {jsonrpc:'2.0',method:'notifications/initialized'},
      {jsonrpc:'2.0',id:2,method:'tools/call',params:{name:tool,arguments:{path:'synthetic.md',expected:digest}}},
    ];
    const r=spawnSync('/usr/bin/python3',['-I','-B','-c','import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_module("ucli",run_name="__main__")',source,'documentor','--root',root,'mcp','--metadata-tools','--allow-path','synthetic.md'],
      {cwd:root,env:{HOME:root,PATH:'/usr/bin:/bin',LANG:'C.UTF-8'},encoding:'utf8',timeout:5000,maxBuffer:8192,input:messages.map(x=>JSON.stringify(x)).join('\n')+'\n'});
    if(r.error||r.status!==0||r.stderr)throw Error('unavailable');
    const rows=r.stdout.trimEnd().split('\n').map(JSON.parse);
    assert.equal(rows.length,2);assert.equal(rows[1].id,2);
    assert.equal(rows[1].result.isError,undefined);
    const result=rows[1].result;
    assert.deepEqual(JSON.parse(result.content[0].text),result.structuredContent);
    if(security){
      if(holdBeforeDisclosure) securityState='hold';
      if(!securityPermit()) throw Error('unavailable');
    }
    return JSON.stringify(result.structuredContent);
  }});
  const harness=createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'documentor',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},adapters:{[id]:adapter},meshPermit:()=>true,timeoutMs:1000});
  const read=()=>harness.read({actor:'fixture.reader',capabilityId:id,operation:'status.read'});
  writeFileSync(doc,valid,{mode:0o600});
  assert.equal((await read()).error.code,'denied');assert.equal(calls,0);
  permitted=true;policyState='allow';
  if(privacy){
    assert.equal((await read()).error.code,'denied');assert.equal(calls,0);
    changeChoice('grant','--purpose','demo-local-metrics','--notice-version','1','--acknowledge');
    assert.equal((await read()).error.code,'denied');assert.equal(calls,0);
    changeChoice('grant','--purpose',purpose,'--notice-version',PRIVACY_POLICY_SOURCE.noticeVersion,'--acknowledge');
  }
  assert.equal((await read()).data.state,'ok');
  assert.equal(readFileSync(doc,'utf8'),valid);
  const invalid=valid.replace('rev.1','unassigned');
  writeFileSync(doc,invalid);
  assert.equal((await read()).data.state,'degraded');
  assert.equal(readFileSync(doc,'utf8'),invalid);
  writeFileSync(doc,valid);assert.equal((await read()).data.state,'ok');
  permitted=false;policyState='revoked';assert.equal((await read()).error.code,'denied');assert.equal(calls,3);
  if(identity){
    for(const state of ['inactive','denied']){
      policyState=state;assert.equal((await read()).error.code,'denied');assert.equal(calls,3);
    }
    policyState='allow';assert.equal((await read()).data.state,'ok');assert.equal(calls,4);
    console.log('PASS actual offline Identity policy evaluator: explicit allow, deny precedence, inactive subject, grant withdrawal and re-admission; Mesh/security permits remain synthetic');
  }
  if(privacy){
    permitted=true;policyState='allow';const before=calls;
    changeChoice('withdraw','--purpose',purpose);
    assert.equal((await read()).error.code,'denied');assert.equal(calls,before);
    changeChoice('grant','--purpose',purpose,'--notice-version',PRIVACY_POLICY_SOURCE.noticeVersion,'--acknowledge');
    const granted=readFileSync(statePath);
    assert.equal((await read()).data.state,'ok');assert.equal(calls,before+1);
    assert.deepEqual(readFileSync(statePath),granted);
    renameSync(statePath,statePath+'.temporarily-unavailable');
    assert.equal((await read()).error.code,'denied');assert.equal(calls,before+1);
    renameSync(statePath+'.temporarily-unavailable',statePath);
    assert.equal((await read()).data.state,'ok');assert.equal(calls,before+2);
    assert.deepEqual(readFileSync(statePath),granted);
    changeChoice('withdraw','--purpose',purpose);
    assert.equal((await read()).error.code,'denied');assert.equal(calls,before+2);
    console.log('PASS actual native Choices: default denial, unrelated purpose denial, grant, withdrawal, regrant, unavailable state denial and recovery; no real consent');
  }
  if(security){
    permitted=true;policyState='allow';
    if(privacy) changeChoice('grant','--purpose',purpose,'--notice-version',PRIVACY_POLICY_SOURCE.noticeVersion,'--acknowledge');
    const before=calls;
    for(const scenario of ['hold','stale','wrong-binding','unavailable']){
      securityState=scenario;assert.equal((await read()).error.code,'denied');assert.equal(calls,before);
    }
    securityState='allow';assert.equal((await read()).data.state,'ok');assert.equal(calls,before+1);
    holdBeforeDisclosure=true;
    const withheld=await read();assert.equal(withheld.ok,false);assert.equal(withheld.data,undefined);assert.equal(calls,before+2);
    holdBeforeDisclosure=false;
    assert.equal((await read()).error.code,'denied');assert.equal(calls,before+2);
    securityState='allow';assert.equal((await read()).data.state,'ok');assert.equal(calls,before+3);
    if(privacy) changeChoice('withdraw','--purpose',purpose);
    assert.equal(readFileSync(doc,'utf8'),valid);
    console.log('PASS actual Wardveil gate: hold, stale evidence, binding mismatch, unavailable source, disclosure recheck and recovery; security evidence remains fictional');
  }
  assert.deepEqual(readdirSync(root),['synthetic.md']);
  console.log('PASS pinned Documentor metadata MCP status, invalid metadata, recovery and revocation; synthetic file unchanged by checks');
} finally {rmSync(root,{recursive:true,force:true});if(privacyRoot)rmSync(privacyRoot,{recursive:true,force:true});}
