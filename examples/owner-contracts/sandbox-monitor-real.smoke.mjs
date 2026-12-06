// Candidate-only smoke. Verify the exact reviewed Git blobs before invoking.
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdtempSync,rmSync,readFileSync,readdirSync,lstatSync,realpathSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {tmpdir} from 'node:os';
import {join,isAbsolute} from 'node:path';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createSandboxMonitorFixtureAdapter,SANDBOX_MONITOR_CONTRACT} from './sandbox-monitor.mjs';
assert.equal(process.argv.length,3);
assert.ok(isAbsolute(process.argv[2]));
const source=realpathSync(process.argv[2]);
const expected={
  "__init__.py": "609226bc51ab28bf3ad1671dbc764972fa7695b6",
  "__main__.py": "13be635566e79adccc98892cc67a44e636908b35",
  "cli.py": "0e1cf2f73905a36b0a16e4ee7ec4a7bafe874506",
  "credential.py": "d52c4a539e53d5f3deaa00f82efe82f3f0dc20fc",
  "files.py": "d40ca78bb7ae819c60012f92a7cd4a7edca2b151",
  "headless.py": "b8ac73b39e765d477b5b6317a868d9824c802add",
  "manifest.py": "6af3cd6aa0004132b4a894444fac5a6d8170e551",
  "modules.py": "dd5ccf340f10bb38d823f1c37ea4c25967f2c54a",
  "registry.py": "55fc659a3af3217f80d0da815a283e3bfafea472",
  "sandbox.py": "306d02f821091b8aa44d2277d7b424bf87e3c6cf",
  "sandbox_export.py": "6c1030a7a0c28c118353e5813be94fee2dde3a06",
  "sandbox_lifecycle.py": "8eb865f7d17fe55e105496b1fc3f7d57e225e1a7",
  "sandbox_wheel.py": "02c8c8ddc865c4ad94b7024a60a45e3d85176fc1",
  "sandbox_workspace.py": "cd37a70af6af457b7a2c77071d38eeb09d2bfc55",
  "system.py": "173228113ddc5b878f96226b3bc6bab0b7b03dbd",
  "text.py": "0c0c5b864da4dc8b462409898ca5a7dd84e009b7",
  "wiki.py": "c8cc45ba6e607c8a13d109471d8c678ea5553f13"
};
const pkg=join(source,'ucli');assert.ok(lstatSync(pkg).isDirectory());
assert.deepEqual(readdirSync(pkg).sort(),Object.keys(expected).sort());
for(const [name,sha] of Object.entries(expected)){
  const file=join(pkg,name),s=lstatSync(file);assert.ok(s.isFile()&&s.size<=65536);
  const bytes=readFileSync(file);
  assert.equal(createHash('sha1').update('blob '+bytes.length+'\0').update(bytes).digest('hex'),sha);
}
const dir=mkdtempSync(join(tmpdir(),'mesh-sandbox-monitor-'));
try{
  let granted=false,available=true,calls=0;
  const id=SANDBOX_MONITOR_CONTRACT.capability;
  const adapter=createSandboxMonitorFixtureAdapter({permit:()=>granted,privacyPermit:()=>true,securityPermit:()=>true,transport:()=>{
    calls++;if(!available)throw Error('unavailable');
    // Fixed synthetic manager response; actual UCLI CLI and parser, no host
    // observation or execution of arbitrary commands. Patch only test seam.
    const code='import sys;sys.path.insert(0,sys.argv[1]);from unittest.mock import patch;from ucli import sandbox,sandbox_lifecycle;from ucli.cli import main;from contextlib import ExitStack;stack=ExitStack();stack.enter_context(patch.object(sandbox,"_backend_ready",return_value=True));stack.enter_context(patch.object(sandbox,"_manager_env",return_value={}));stack.enter_context(patch.object(sandbox_lifecycle,"observe",return_value=sandbox_lifecycle.summarize("[]")));sys.exit(main(["sandbox","monitor"]))';
    const r=spawnSync('/usr/bin/python3',['-I','-B','-S','-c',code,source],
      {cwd:dir,env:{HOME:dir,PATH:'/usr/bin:/bin',LANG:'C.UTF-8'},encoding:'utf8',timeout:5000,maxBuffer:2048});
    if(r.error||r.status!==0||r.stderr)throw Error('unavailable');
    return r.stdout;
  }});
  const h=createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},adapters:{[id]:adapter},meshPermit:()=>true,timeoutMs:1000});
  const read=()=>h.read({actor:'fixture.reader',capabilityId:id});
  assert.equal((await read()).error.code,'denied');assert.equal(calls,0);
  granted=true;assert.equal((await read()).data.state,'ok');
  available=false;assert.equal((await read()).error.code,'unavailable');
  available=true;assert.equal((await read()).data.state,'ok');
  granted=false;assert.equal((await read()).error.code,'denied');assert.equal(calls,3);
  console.log('PASS exact reviewed UCLI candidate synthetic lifecycle receipt, denial, outage and recovery; no live manager access');
}finally{rmSync(dir,{recursive:true,force:true});}
