// Opt-in actual pinned UCLI source smoke, fixed synthetic document only.
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdtempSync,writeFileSync,readFileSync,rmSync,realpathSync,readdirSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {tmpdir} from 'node:os';
import {join,isAbsolute} from 'node:path';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createDocumentorMetadataFixtureAdapter,DOCUMENTOR_METADATA_CONTRACT} from './documentor-metadata.mjs';
import {parseIdentityDecision,fixturePolicyRequest} from './documentor-identity-policy.mjs';
assert.ok(process.argv.length===3||process.argv.length===4);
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
const valid='# Synthetic document\n\n| Document control | Value |\n| --- | --- |\n| Internal document revision | rev.1 |\n| Last edited | 2020-01-01T00:00:00Z |\n\n## Body\nSynthetic content.\n';
try {
  let permitted=false,calls=0,policyState='revoked';
  const permit=()=>{
    if(!identity) return permitted;
    const r=spawnSync(identity,['evaluate'],{cwd:root,env:{HOME:root,PATH:'/usr/bin:/bin',LANG:'C.UTF-8'},encoding:'utf8',timeout:1000,maxBuffer:256,input:JSON.stringify(fixturePolicyRequest(policyState))+'\n'});
    return !r.error&&r.status===0&&!r.stderr&&parseIdentityDecision(r.stdout);
  };
  const id=DOCUMENTOR_METADATA_CONTRACT.capability;
  const adapter=createDocumentorMetadataFixtureAdapter({permit,privacyPermit:()=>true,securityPermit:()=>true,transport:({tool})=>{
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
    return JSON.stringify(result.structuredContent);
  }});
  const harness=createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'documentor',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},adapters:{[id]:adapter},meshPermit:()=>true,timeoutMs:1000});
  const read=()=>harness.read({actor:'fixture.reader',capabilityId:id,operation:'status.read'});
  writeFileSync(doc,valid,{mode:0o600});
  assert.equal((await read()).error.code,'denied');assert.equal(calls,0);
  permitted=true;policyState='allow';assert.equal((await read()).data.state,'ok');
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
    console.log('PASS actual offline Identity policy evaluator: explicit allow, deny precedence, inactive subject, grant withdrawal and re-admission; other permits remain synthetic');
  }
  assert.deepEqual(readdirSync(root),['synthetic.md']);
  console.log('PASS pinned Documentor metadata MCP status, invalid metadata, recovery and revocation; synthetic file unchanged by checks');
} finally {rmSync(root,{recursive:true,force:true});}
