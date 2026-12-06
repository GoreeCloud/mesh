// Opt-in synthetic smoke against exact reviewed UCLI development source.
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdtempSync,writeFileSync,rmSync,readFileSync,realpathSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,isAbsolute} from 'node:path';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createSyntheticMcpToolBridge} from '../synthetic/mcp-tool-bridge.mjs';
import {createIncidentFixtureAdapter,INCIDENT_CONTRACT,projectIncidentReceipt} from './incident-validation.mjs';
assert.equal(process.argv.length,3);
assert.ok(isAbsolute(process.argv[2]));
const source=realpathSync(process.argv[2]);
const revision=spawnSync('git',['-C',source,'rev-parse','HEAD'],{encoding:'utf8',timeout:2000,maxBuffer:1024});
assert.equal(revision.status,0);assert.equal(revision.stdout.trim(),INCIDENT_CONTRACT.sourceRef);
const clean=spawnSync('git',['-C',source,'status','--porcelain','--untracked-files=all'],{encoding:'utf8',timeout:3000,maxBuffer:4096});
assert.equal(clean.status,0);assert.equal(clean.stdout,'');
const dir=mkdtempSync(join(tmpdir(),'mesh-incident-'));
try {
  const path=join(dir,'fixture.json');
  const valid=JSON.stringify({schema_version:1,reference:'EXAMPLE-01',tool:'example',version:'1',host:'synthetic',context:'fixture only',events:[{at:'2026-12-06T12:00:00Z',kind:'observed',command:'example --check',expected:'exit 0',actual:'exit 1',exit_code:1,impact:'fixture',risk:'read-only'}]});
  const invalid=JSON.stringify({...JSON.parse(valid),events:[]});
  writeFileSync(path,valid,{mode:0o600});
  let granted=false,available=true,calls=0;
  const id=INCIDENT_CONTRACT.capability;
  const adapter=createIncidentFixtureAdapter({permit:()=>granted,privacyPermit:()=>true,securityPermit:()=>true,transport:()=>{
    calls++;
    if(!available)throw Error('unavailable');
    const r=spawnSync('/usr/bin/python3',['-I','-B','-c','import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_module("ucli",run_name="__main__")',source,'incident','validate',path],
      {cwd:dir,env:{HOME:dir,PATH:'/usr/bin:/bin',LANG:'C.UTF-8'},encoding:'utf8',timeout:5000,maxBuffer:512});
    if(r.error || ![0,1].includes(r.status) || r.stderr)throw Error('unavailable');
    if((projectIncidentReceipt(r.stdout)==='ok')!==(r.status===0))throw Error('unavailable');
    return r.stdout;
  }});
  const harness=createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},adapters:{[id]:adapter},meshPermit:()=>true,timeoutMs:1000});
  const read=()=>harness.read({actor:'fixture.reader',capabilityId:id});
  const bridge=createSyntheticMcpToolBridge(harness,{resolveActor:()=> 'fixture.reader'});
  const tool=bridge.listTools()[0].name;
  assert.equal((await read()).error.code,'denied');assert.equal(calls,0);
  granted=true;
  assert.equal((await bridge.callTool(tool,{path:'untrusted'},{})).isError,true);assert.equal(calls,0);
  assert.equal((await read()).data.state,'ok');
  writeFileSync(path,invalid);
  assert.equal((await read()).data.state,'degraded');
  assert.equal(readFileSync(path,'utf8'),invalid);
  available=false;assert.equal((await read()).error.code,'unavailable');
  available=true;writeFileSync(path,valid);
  const result=await bridge.callTool(tool,{},{});
  assert.equal(JSON.parse(result.content[0].text).state,'ok');
  assert.equal(JSON.stringify(result).includes('recorded_status'),false);
  assert.equal(JSON.stringify(result).includes('events_checked'),false);
  assert.equal(readFileSync(path,'utf8'),valid);
  granted=false;assert.equal((await read()).error.code,'denied');assert.equal(calls,4);
  console.log('PASS exact pinned UCLI incident validator, invalid input, outage, recovery, denial and no private fields');
} finally {rmSync(dir,{recursive:true,force:true});}
