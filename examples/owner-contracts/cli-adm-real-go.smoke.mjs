// Only a disposable queue and fixed read-only calls to a reviewed executable.
// Not a production transport or OS sandbox. Run on an isolated host/runner.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, realpathSync, statSync, mkdirSync, readFileSync, readdirSync, renameSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, isAbsolute } from 'node:path';
import { createSyntheticHarness, CONTRACT_VERSION } from '../synthetic/harness.mjs';
import { createCliAdmStatusFixtureAdapter } from './cli-adm-status.mjs';
assert.equal(process.argv.length,3);
assert.ok(isAbsolute(process.argv[2]));
const file=realpathSync(process.argv[2]),info=statSync(file);
assert.ok(info.isFile() && info.uid===process.getuid() && (info.mode&0o022)===0);
const root=mkdtempSync(join(tmpdir(),'mesh-cli-adm-'));
const state=join(root,'queue'),downloads=join(root,'downloads');
const id='cli-adm.status';
let calls=0,meshAllowed=false,ownerAllowed=false,privacyAllowed=false,securityAllowed=false;
function run(args,input='') {
 const r=spawnSync(file,args,{cwd:root,env:{HOME:root,PATH:'/usr/bin:/bin',LANG:'C.UTF-8',TMPDIR:root},input,encoding:'utf8',timeout:3000,maxBuffer:8192,killSignal:'SIGKILL'});
 if(r.error || r.status!==0 || r.stderr) throw Error('CLI-ADM fixture unavailable');
 return r.stdout;
}
try {
 assert.equal(run(['version']).trim(),'0.6.3-dev');
 mkdirSync(downloads,{mode:0o700});
 for(const name of ['approved','excluded']) run(['queue','--state',state,'add','--out',join(downloads,name),'https://example.invalid/'+name]);
 const before=readFileSync(join(state,'queue.json'));
 const adapter=createCliAdmStatusFixtureAdapter({
  permit:()=>ownerAllowed,privacyPermit:()=>privacyAllowed,securityPermit:()=>securityAllowed,
  transport:({profile,signal})=>{
   assert.equal(signal.aborted,false);calls++;
   const args=[profile==='api'?'api':'mcp','--state',state,'--root',downloads,'--allow-id','1'];
   let req={jsonrpc:'2.0',id:1,method:'adm/list',params:{}};
   if(profile==='modern-mcp'){
    args.push('--modern-readonly');
    req={jsonrpc:'2.0',id:1,method:'tools/call',params:{_meta:{'io.modelcontextprotocol/protocolVersion':'2026-07-28','io.modelcontextprotocol/clientCapabilities':{}},name:'adm_list',arguments:{}}};
   } else assert.equal(profile,'api');
   return run(args,JSON.stringify(req)+'\n');
  },
 });
 const harness=createSyntheticHarness({
  manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[
   {id,owner:'cli-adm',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},
  adapters:{[id]:adapter},meshPermit:()=>meshAllowed,timeoutMs:1000,
 });
 const read=()=>harness.read({actor:'fixture.reader',capabilityId:id,operation:'status.read'});
 for(const enable of [()=>{meshAllowed=true;},()=>{ownerAllowed=true;},()=>{privacyAllowed=true;},()=>{securityAllowed=true;}]){
  assert.equal((await read()).error.code,'denied');assert.equal(calls,0);enable();
 }
 const first=await read();assert.equal(first.ok,true);assert.deepEqual(Object.keys(first.data).sort(),['observed_at','state']);assert.equal(calls,2);
 securityAllowed=false;assert.equal((await read()).error.code,'denied');assert.equal(calls,2);
 securityAllowed=true;
 // Source outage with this fixture's own directory only; no other state touched.
 renameSync(state,state+'.offline');
 try {assert.equal((await read()).ok,false);} finally {renameSync(state+'.offline',state);}
 const recovered=await read();assert.equal(recovered.ok,true);
 assert.deepEqual(readFileSync(join(state,'queue.json')),before);
 assert.deepEqual(readdirSync(downloads),[]);
 console.log('PASS actual pinned CLI-ADM: API + modern MCP, four-gate denial, revocation, outage/recovery, minimal projection, unchanged queue');
} finally {rmSync(root,{recursive:true,force:true});}
