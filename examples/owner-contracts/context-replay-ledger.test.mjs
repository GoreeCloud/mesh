import test from 'node:test';
import assert from 'node:assert/strict';
import {generateKeyPairSync,createHash,sign,randomBytes} from 'node:crypto';
import {mkdtempSync,chmodSync,rmSync,writeFileSync,renameSync,existsSync,readFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {spawn} from 'node:child_process';
import {DatabaseSync} from 'node:sqlite';
import {initializeReplayLedger,openReplayLedger} from './context-replay-ledger.mjs';
import {createDurableContextReceiptVerifier,createDurableAuthenticatedContextSourceFixtureAdapter,CONTEXT_SOURCE_CONTRACT} from './context-source.mjs';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';

const epoch=Date.parse('2026-12-06T17:00:00.000Z'),id=CONTEXT_SOURCE_CONTRACT.capability;
const clean=JSON.stringify({state:'verified-local-snapshot',root_records:6,discovery_records:2,records_verified:8,permissions_granted:false,provider_transmission_authorized:false,repository_instruction_review_complete:false})+'\n';
function fixture(t){
 const directory=mkdtempSync(join(tmpdir(),'mesh-context-replay-'));chmodSync(directory,0o700);t.after(()=>rmSync(directory,{recursive:true,force:true}));
 const {privateKey,publicKey}=generateKeyPairSync('ed25519'),der=publicKey.export({type:'spki',format:'der'}),keySha256=createHash('sha256').update(der).digest('hex');
 const generation=initializeReplayLedger(directory,keySha256);
 let now=epoch;
 const config={publicKeyDer:der.toString('base64url'),keySha256,ledgerDirectory:directory,ledgerGeneration:generation,now:()=>now};
 const signed=(completed=epoch,receiptId=randomBytes(16).toString('hex'))=>{
  const payload=JSON.stringify({schema_version:1,domain:'goreecloud.synthetic.context-receipt.v1',capability:id,ucli_ref:CONTEXT_SOURCE_CONTRACT.ucliRef,ai_ref:CONTEXT_SOURCE_CONTRACT.aiRef,receipt_id:receiptId,completed_at:new Date(completed).toISOString(),receipt:clean});
  return JSON.stringify({payload,signature:sign(null,Buffer.from(payload),privateKey).toString('base64url')})+'\n';
 };
 return {directory,path:join(directory,'context-replay.sqlite3'),config,signed,setNow:n=>{now=n;}};
}
const reject=(fn)=>assert.throws(fn,/context (status|replay state) unavailable/);
function child(f,raw){
 // stdin only; never place a receipt/key in command arguments.
 const code="import {createDurableContextReceiptVerifier as create} from "+JSON.stringify(new URL('./context-source.mjs',import.meta.url).href)+";let s='';for await(const c of process.stdin)s+=c;const {config,raw,now}=JSON.parse(s);try{create({...config,now:()=>now}).project(raw);console.log('accepted')}catch{console.log('refused')}";
 return new Promise((resolve,reject)=>{
  const p=spawn(process.execPath,['--input-type=module','-e',code],{stdio:['pipe','pipe','pipe'],env:{PATH:'/usr/bin:/bin',LANG:'C.UTF-8'}});
  let out='',err='';const timer=setTimeout(()=>{p.kill('SIGKILL');reject(Error('child timeout'));},5000);
  p.stdout.on('data',c=>out+=c);p.stderr.on('data',c=>err+=c);
  p.on('error',e=>{clearTimeout(timer);reject(e);});
  p.on('close',code=>{clearTimeout(timer);if(code!==0)reject(Error('child failed'));else resolve(out.trim());});
  p.stdin.end(JSON.stringify({config:{...f.config,now:undefined},raw,now:epoch}));
 });
}
test('restart and distinct process replay refused; fresh receipt accepted',async t=>{
 const f=fixture(t),raw=f.signed();
 assert.equal(await child(f,raw),'accepted');
 assert.equal(await child(f,raw),'refused');
 assert.equal(createDurableContextReceiptVerifier(f.config).project(f.signed()).state,'ok');
});
test('concurrent processes consume at most once, then recover',async t=>{
 const f=fixture(t),raw=f.signed(),results=await Promise.all(Array.from({length:6},()=>child(f,raw)));
 assert.equal(results.filter(x=>x==='accepted').length,1);
 assert.equal(results.filter(x=>x==='refused').length,5);
 assert.equal(await child(f,raw),'refused');
 assert.equal(await child(f,f.signed()),'accepted');
});
test('expiry pruning, persistent clock rollback, bounded capacity',t=>{
 const f=fixture(t),v=createDurableContextReceiptVerifier(f.config),old=f.signed();
 v.project(old);for(let i=1;i<256;i++)v.project(f.signed());
 reject(()=>v.project(f.signed()));
 f.setNow(epoch+60000);reject(()=>v.project(old));
 const recovered=createDurableContextReceiptVerifier(f.config);
 assert.equal(recovered.project(f.signed(epoch+60000)).state,'ok');
 f.setNow(epoch+59999);reject(()=>createDurableContextReceiptVerifier(f.config).project(f.signed(epoch+59999)));
 f.setNow(epoch+60000);assert.equal(createDurableContextReceiptVerifier(f.config).project(f.signed(epoch+60000)).state,'ok');
});
test('wrong generation/key, permissions, missing file never recreated',t=>{
 const f=fixture(t);
 reject(()=>createDurableContextReceiptVerifier({...f.config,ledgerGeneration:'0'.repeat(32)}));
 reject(()=>openReplayLedger(f.directory,f.config.ledgerGeneration,'0'.repeat(64)));
 reject(()=>initializeReplayLedger(f.directory,f.config.keySha256));
 chmodSync(f.path,0o644);reject(()=>createDurableContextReceiptVerifier(f.config));chmodSync(f.path,0o600);
 const v=createDurableContextReceiptVerifier(f.config);
 renameSync(f.path,f.path+'.saved');reject(()=>v.project(f.signed()));reject(()=>createDurableContextReceiptVerifier(f.config));assert.equal(existsSync(f.path),false);
 renameSync(f.path+'.saved',f.path);assert.equal(v.project(f.signed()).state,'ok');
});
test('database corruption and schema alteration refuse; no automatic reset',t=>{
 const f=fixture(t),v=createDurableContextReceiptVerifier(f.config);
 const db=new DatabaseSync(f.path);db.exec('CREATE TABLE unexpected (x TEXT)');db.close();
 reject(()=>v.project(f.signed()));reject(()=>createDurableContextReceiptVerifier(f.config));
 const bad=Buffer.from('fictional corrupt database');writeFileSync(f.path,bad);
 reject(()=>createDurableContextReceiptVerifier(f.config));assert.deepEqual(readFileSync(f.path),bad);
});
test('writer contention refuses then recovers without consuming failed attempt',t=>{
 const f=fixture(t),v=createDurableContextReceiptVerifier(f.config),raw=f.signed();
 const lock=new DatabaseSync(f.path);lock.exec('BEGIN IMMEDIATE');
 try{reject(()=>v.project(raw));}finally{lock.exec('ROLLBACK');lock.close();}
 assert.equal(v.project(raw).state,'ok');reject(()=>v.project(raw));
});
test('durable authenticated adapter still denies before transport and has no unsigned fallback',async t=>{
 const f=fixture(t);let allowed=false,calls=0,raw=f.signed();
 const a=createDurableAuthenticatedContextSourceFixtureAdapter({permit:()=>allowed,privacyPermit:()=>true,securityPermit:()=>true,transport:()=>{calls++;return raw;}},f.config);
 const h=createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},adapters:{[id]:a},meshPermit:()=>true,timeoutMs:150});
 const read=()=>h.read({actor:'fixture.reader',capabilityId:id});
 assert.equal((await read()).error.code,'denied');assert.equal(calls,0);allowed=true;
 assert.equal((await read()).data.state,'ok');assert.equal((await read()).error.code,'unavailable');
 raw=clean;assert.equal((await read()).error.code,'unavailable');
 raw=f.signed();assert.equal((await read()).ok,true);
});
