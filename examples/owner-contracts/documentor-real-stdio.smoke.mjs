// Opt-in owner-local smoke. Never point at an unverified executable.
// Only a new disposable synthetic root and fixed read-only format call.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, realpathSync, statSync, readdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, isAbsolute } from 'node:path';
import { createSyntheticHarness, CONTRACT_VERSION } from '../synthetic/harness.mjs';
import { createDocumentorFormatsFixtureAdapter } from './documentor-formats.mjs';

const executable=process.argv[2];
assert.equal(process.argv.length,3);
assert.ok(executable && isAbsolute(executable));
const file=realpathSync(executable);
const info=statSync(file);
assert.ok(info.isFile() && info.uid===process.getuid() && (info.mode&0o022)===0);
const root=mkdtempSync(join(tmpdir(),'mesh-documentor-'));
const messages=[
  {jsonrpc:'2.0',id:1,method:'initialize',params:{protocolVersion:'2025-11-25',capabilities:{},clientInfo:{name:'mesh-qualification',version:'0.0.1'}}},
  {jsonrpc:'2.0',method:'notifications/initialized'},
  {jsonrpc:'2.0',id:2,method:'tools/call',params:{name:'document_formats',arguments:{}}},
];
const id='documentor.formats';
let calls=0,permitted=false,meshAllowed=false,privacyAllowed=false,securityAllowed=false;
try {
  const adapter=createDocumentorFormatsFixtureAdapter({
    permit:()=>permitted,
    privacyPermit:()=>privacyAllowed,
    securityPermit:()=>securityAllowed,
    transport:({tool,signal})=>{
      assert.equal(tool,'document_formats');
      assert.equal(signal.aborted,false);
      calls++;
      // The opt-in smoke is synchronous and bounded; not a production worker.
      const r=spawnSync(file,['--root',root,'mcp','--allow-path','synthetic.md'],{
        cwd:root,env:{HOME:root,PATH:'/usr/bin:/bin',LANG:'C.UTF-8'},
        input:messages.map(m=>JSON.stringify(m)).join('\n')+'\n',
        encoding:'utf8',timeout:5000,maxBuffer:8192,killSignal:'SIGKILL',
      });
      if(r.error || r.status!==0 || r.stderr) throw Error('unavailable');
      return r.stdout;
    },
  });
  const harness=createSyntheticHarness({
    manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[
      {id,owner:'documentor',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},
    adapters:{[id]:adapter},meshPermit:()=>meshAllowed,timeoutMs:1000,
  });
  const read=()=>harness.read({actor:'fixture.reader',capabilityId:id,operation:'status.read'});
  assert.equal((await read()).error.code,'denied');
  meshAllowed=true;
  assert.equal((await read()).error.code,'denied');
  assert.equal(calls,0);
  permitted=true;
  assert.equal((await read()).error.code,'denied');
  assert.equal(calls,0);
  privacyAllowed=true;
  assert.equal((await read()).error.code,'denied');
  assert.equal(calls,0);
  securityAllowed=true;
  assert.equal((await read()).ok,true);
  assert.equal(calls,1);
  securityAllowed=false;
  assert.equal((await read()).error.code,'denied');
  assert.equal(calls,1);
  assert.deepEqual(readdirSync(root),[]);
  console.log('PASS verified owner-local Documentor stdio formats observation, deny-before-call and revocation, synthetic workspace unchanged');
} finally {rmSync(root,{recursive:true,force:true});}
