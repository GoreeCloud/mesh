// Opt-in synthetic smoke against exact reviewed UCLI development source.
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {mkdtempSync,mkdirSync,writeFileSync,rmSync,readFileSync,realpathSync} from 'node:fs';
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
const tree=spawnSync('git',['-C',source,'rev-parse','HEAD:ucli'],{encoding:'utf8',timeout:2000,maxBuffer:1024});
assert.equal(tree.status,0);assert.equal(tree.stdout.trim(),'08240f23e46f485c72c5c0662ec10ae70e90b8de');
const files=spawnSync('git',['-C',source,'ls-tree','-r','HEAD:ucli'],{encoding:'utf8',timeout:2000,maxBuffer:8192});
assert.equal(files.status,0);
for(const line of files.stdout.trim().split('\n')) assert.match(line,/^100644 blob [0-9a-f]{40}\t[a-z_]+\.py$/);

const dir=mkdtempSync(join(tmpdir(),'mesh-incident-'));
const inFlight=new Set();
try {
  // Execute only committed blobs, not ignored or modified checkout files.
  const stage=join(dir,'source');
  mkdirSync(stage,{mode:0o700});
  const archive=spawnSync('git',['-C',source,'archive','HEAD','ucli'],{timeout:3000,maxBuffer:4*1024*1024});
  assert.equal(archive.status,0);assert.ok(Buffer.isBuffer(archive.stdout));
  const unpack=spawnSync('/usr/bin/tar',['-x','-C',stage],{input:archive.stdout,timeout:3000,maxBuffer:1024});
  assert.equal(unpack.status,0);
  const path=join(dir,'fixture.json');
  const valid=JSON.stringify({schema_version:1,reference:'EXAMPLE-01',tool:'example',version:'1',host:'synthetic',context:'fixture only',events:[{at:'2026-12-06T12:00:00Z',kind:'observed',command:'example --check',expected:'exit 0',actual:'exit 1',exit_code:1,impact:'fixture',risk:'read-only'}]});
  const invalid=JSON.stringify({...JSON.parse(valid),events:[]});
  writeFileSync(path,valid,{mode:0o600});
  let granted=false,available=true,calls=0,delayed=false,cancelled=0;
  const id=INCIDENT_CONTRACT.capability;
  // This fixed local fixture transport never accepts caller-selected arguments.
  // Keep the promise unsettled until close (not merely abort/error), so the
  // harness retains capacity and the staged directory outlives every child.
  const transport=({signal})=>{
    calls++;
    if(!available || signal?.aborted)throw Error('unavailable');
    const delay=delayed;
    const task=new Promise((resolve,reject)=>{
      const program=(delay?'import time;time.sleep(3);':'')+
        'import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_module("ucli",run_name="__main__")';
      const child=spawn('/usr/bin/python3',['-I','-B','-c',program,stage,'incident','validate',path],
        {cwd:dir,env:{HOME:dir,PATH:'/usr/bin:/bin',LANG:'C.UTF-8'},stdio:['ignore','pipe','pipe']});
      let failed=false,bytes=0,aborted=false;
      const chunks=[];
      const stop=()=>{failed=true;child.kill('SIGKILL');};
      const abort=()=>{aborted=true;stop();};
      const timer=setTimeout(stop,5000);
      child.on('error',()=>{failed=true;});
      child.stdout.on('data',chunk=>{
        bytes+=chunk.length;
        if(bytes>512){stop();return;}
        chunks.push(chunk);
      });
      child.stderr.on('data',()=>stop());
      child.once('close',(code,exitSignal)=>{
        clearTimeout(timer);
        signal?.removeEventListener('abort',abort);
        if(aborted && exitSignal==='SIGKILL')cancelled++;
        if(failed || signal?.aborted || ![0,1].includes(code)){
          reject(Error('unavailable'));return;
        }
        try {
          const raw=Buffer.concat(chunks).toString('utf8');
          if((projectIncidentReceipt(raw)==='ok')!==(code===0))throw Error('unavailable');
          resolve(raw);
        } catch {reject(Error('unavailable'));}
      });
      signal?.addEventListener('abort',abort,{once:true});
      if(signal?.aborted)abort();
    });
    inFlight.add(task);
    void task.then(()=>inFlight.delete(task),()=>inFlight.delete(task));
    return task;
  };
  const adapter=createIncidentFixtureAdapter({permit:()=>granted,privacyPermit:()=>true,securityPermit:()=>true,transport});
  const harness=createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},adapters:{[id]:adapter},meshPermit:()=>true,timeoutMs:1000});
  const read=()=>harness.read({actor:'fixture.reader',capabilityId:id});
  const bridge=createSyntheticMcpToolBridge(harness,{resolveActor:()=> 'fixture.reader'});
  const tool=bridge.listTools()[0].name;
  assert.equal((await read()).error.code,'denied');assert.equal(calls,0);
  granted=true;
  assert.equal(bridge.listTools().length,1);
  for(const input of [{path:'untrusted'},{source:'fixture'},{destination:'fixture'},{apply:true},{operation:'retain'}])
    assert.equal((await bridge.callTool(tool,input,{})).isError,true);
  assert.equal((await harness.read({actor:'fixture.reader',capabilityId:'ucli.incident.retain',operation:'status.read'})).ok,false);
  assert.equal((await harness.read({actor:'fixture.reader',capabilityId:id,operation:'retain'})).ok,false);
  assert.equal(calls,0);
  assert.equal((await read()).data.state,'ok');
  const open=JSON.parse(valid);
  const at=open.events[0].at;
  const resolved=mode=>JSON.stringify({...open,events:[...open.events,
    {at,kind:'diagnosis',detail:'fixture',confidence:mode==='fix'?'confirmed':'hypothesis',evidence:'fixture'},
    {at,kind:'remediation',detail:'fixture',mode,rollback:'fixture'},
    {at,kind:'validation',original_operation:'pass',regression:'pass',evidence:'fixture'},
    {at,kind:'resolution',status:mode==='fix'?'fixed-and-verified':'workaround-validated',detail:'fixture',prevention:'fixture',follow_up:'fixture'}]});
  const blocked=JSON.stringify({...open,events:[...open.events,{at,kind:'resolution',status:'blocked',detail:'fixture',prevention:'fixture',follow_up:'fixture'}]});
  for(const record of [blocked,resolved('fix'),resolved('workaround')]){
    writeFileSync(path,record);
    const response=await read();
    assert.equal(response.data.state,'ok');
    assert.deepEqual(Object.keys(response.data).sort(),['observed_at','state']);
    assert.equal(readFileSync(path,'utf8'),record);
  }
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
  granted=false;assert.equal((await read()).error.code,'denied');assert.equal(calls,7);
  // A real delayed child must not block the harness timer or return a late result.
  granted=true;delayed=true;
  const timed=await read();
  assert.equal(timed.error.code,'timed_out');
  await Promise.allSettled([...inFlight]);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(inFlight.size,0);
  assert.equal(cancelled,1);
  assert.equal(readFileSync(path,'utf8'),valid);
  delayed=false;
  assert.equal((await read()).data.state,'ok');
  assert.equal(calls,9);
  console.log('PASS exact pinned UCLI incident validator, invalid input, outage, recovery, denial, actual child cancellation and no private fields');
} finally {
  await Promise.allSettled([...inFlight]);
  rmSync(dir,{recursive:true,force:true});
}
