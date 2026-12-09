import test from 'node:test';
import assert from 'node:assert/strict';
import {generateKeyPairSync,createHash,sign,randomBytes} from 'node:crypto';
import {mkdtempSync,mkdirSync,chmodSync,rmSync,renameSync,copyFileSync,readFileSync,existsSync,constants} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {spawn} from 'node:child_process';
import {DatabaseSync} from 'node:sqlite';
import {initializeReplayLedger,initializeReplayAnchor,openAnchoredReplayLedger,verifyPinnedReplayRecovery} from './context-replay-ledger.mjs';
import {createAnchoredContextReceiptVerifier as create,createAnchoredAuthenticatedContextSourceFixtureAdapter,CONTEXT_SOURCE_CONTRACT} from './context-source.mjs';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
const epoch=Date.parse('2026-12-06T17:00:00.000Z'),id=CONTEXT_SOURCE_CONTRACT.capability;
const clean=JSON.stringify({state:'verified-local-snapshot',root_records:6,discovery_records:2,records_verified:8,permissions_granted:false,provider_transmission_authorized:false,repository_instruction_review_complete:false})+'\n';
const reject=fn=>assert.throws(fn,/context (status|replay state) unavailable/);
function fixture(t){
 const root=mkdtempSync(join(tmpdir(),'mesh-anchor-'));chmodSync(root,0o700);t.after(()=>rmSync(root,{recursive:true,force:true}));
 const directory=join(root,'ledger'),anchorDirectory=join(root,'anchor');for(const p of [directory,anchorDirectory])mkdirSync(p,{mode:0o700});
 const {privateKey,publicKey}=generateKeyPairSync('ed25519'),der=publicKey.export({type:'spki',format:'der'}),keySha256=createHash('sha256').update(der).digest('hex');
 const ledgerGeneration=initializeReplayLedger(directory,keySha256);
 const anchorGeneration=initializeReplayAnchor(directory,ledgerGeneration,keySha256,anchorDirectory);
 const config={publicKeyDer:der.toString('base64url'),keySha256,ledgerDirectory:directory,ledgerGeneration,anchorDirectory,anchorGeneration,now:()=>epoch};
 const signed=()=>{const payload=JSON.stringify({schema_version:1,domain:'goreecloud.synthetic.context-receipt.v1',capability:id,ucli_ref:CONTEXT_SOURCE_CONTRACT.ucliRef,ai_ref:CONTEXT_SOURCE_CONTRACT.aiRef,receipt_id:randomBytes(16).toString('hex'),completed_at:new Date(epoch).toISOString(),receipt:clean});return JSON.stringify({payload,signature:sign(null,Buffer.from(payload),privateKey).toString('base64url')})+'\n';};
 return {root,directory,anchorDirectory,path:join(directory,'context-replay.sqlite3'),anchorPath:join(anchorDirectory,'context-anchor.sqlite3'),config,signed};
}
function snapshot(f,label){
 // Test only: worker is quiescent, every SQLite handle closed, no journal.
 const dir=join(f.root,label);mkdirSync(dir,{mode:0o700});
 for(const s of ['-journal','-wal','-shm'])assert.equal(existsSync(f.path+s),false);
 const p=join(dir,'context-replay.sqlite3');copyFileSync(f.path,p,constants.COPYFILE_EXCL);chmodSync(p,0o600);
 return {dir,p};
}
test('older valid ledger refused; only exact anchored backup recovers with anchor unchanged',t=>{
 const f=fixture(t),old=snapshot(f,'old'),raw=f.signed(),v=create(f.config);
 assert.equal(v.project(raw).state,'ok');
 const latest=snapshot(f,'latest'),anchor=readFileSync(f.anchorPath);
 reject(()=>create({...f.config,ledgerDirectory:old.dir}));
 assert.ok(create({...f.config,ledgerDirectory:latest.dir}));
 // Preserve displaced evidence; never overwrite either snapshot.
 renameSync(f.path,join(f.root,'displaced-current.sqlite3'));copyFileSync(old.p,f.path,constants.COPYFILE_EXCL);
 reject(()=>v.project(f.signed()));reject(()=>create(f.config));
 renameSync(f.path,join(f.root,'refused-stale.sqlite3'));copyFileSync(latest.p,f.path,constants.COPYFILE_EXCL);
 assert.deepEqual(readFileSync(f.anchorPath),anchor);
 const restored=create(f.config);reject(()=>restored.project(raw));assert.equal(restored.project(f.signed()).state,'ok');
});
test('anchor missing, wrong generation, same directory, rollback, unsafe permissions refuse',t=>{
 const f=fixture(t),v=create(f.config);
 const old=join(f.root,'old-anchor');copyFileSync(f.anchorPath,old);
 v.project(f.signed());
 reject(()=>create({...f.config,anchorGeneration:'0'.repeat(32)}));reject(()=>create({...f.config,anchorDirectory:f.directory}));
 chmodSync(f.anchorPath,0o644);reject(()=>v.project(f.signed()));chmodSync(f.anchorPath,0o600);
 renameSync(f.anchorPath,join(f.root,'current-anchor'));reject(()=>create(f.config));assert.equal(existsSync(f.anchorPath),false);
 copyFileSync(old,f.anchorPath,constants.COPYFILE_EXCL);reject(()=>create(f.config));
 renameSync(f.anchorPath,join(f.root,'refused-anchor'));renameSync(join(f.root,'current-anchor'),f.anchorPath);
 assert.equal(create(f.config).project(f.signed()).state,'ok');
});
test('post-anchor commit failure leaves ledger quarantined, not silently repaired',t=>{
 const f=fixture(t),v=create(f.config),before=readFileSync(f.anchorPath);
 // An actual SQLite read lock allows BEGIN IMMEDIATE and writes but blocks
 // the outer ledger COMMIT. The separate checkpoint can commit first.
 const reader=new DatabaseSync(f.path);reader.exec('BEGIN');reader.prepare('SELECT * FROM state').all();
 try{reject(()=>v.project(f.signed()));}finally{reader.exec('ROLLBACK');reader.close();}
 assert.notDeepEqual(readFileSync(f.anchorPath),before);
 const db=new DatabaseSync(f.path);assert.equal(db.prepare('SELECT COUNT(*) AS n FROM consumed').get().n,0);db.close();
 reject(()=>create(f.config));reject(()=>v.project(f.signed()));
});
test('anchor bootstrapping only pristine and explicit, no replacement',t=>{
 const f=fixture(t),v=create(f.config),other=join(f.root,'other');mkdirSync(other,{mode:0o700});
 reject(()=>initializeReplayAnchor(f.directory,f.config.ledgerGeneration,f.config.keySha256,f.anchorDirectory));
 reject(()=>initializeReplayAnchor(f.directory,f.config.ledgerGeneration,f.config.keySha256,f.directory));
 v.project(f.signed());
 reject(()=>initializeReplayAnchor(f.directory,f.config.ledgerGeneration,f.config.keySha256,other));
 assert.equal(existsSync(join(other,'context-anchor.sqlite3')),false);
});
function child(f,raw) {
 const code="import {createAnchoredContextReceiptVerifier as create} from "+JSON.stringify(new URL('./context-source.mjs',import.meta.url).href)+";let s='';for await(const c of process.stdin)s+=c;const {config,raw,now}=JSON.parse(s);try{create({...config,now:()=>now}).project(raw);console.log('accepted')}catch{console.log('refused')}";
 return new Promise((resolve,reject)=>{
  const p=spawn(process.execPath,['--input-type=module','-e',code],{stdio:['pipe','pipe','ignore'],env:{PATH:'/usr/bin:/bin',LANG:'C.UTF-8'}});
  let out='';const timer=setTimeout(()=>{p.kill('SIGKILL');reject(Error('child timeout'));},5000);
  p.stdout.on('data',c=>out+=c);p.on('error',e=>{clearTimeout(timer);reject(e);});
  p.on('close',code=>{clearTimeout(timer);if(code!==0)reject(Error('child failed'));else resolve(out.trim());});
  p.stdin.end(JSON.stringify({config:{...f.config,now:undefined},raw,now:epoch}));
 });
}
test('six separate processes, one anchored acceptance and persistent replay refusal',async t=>{
 const f=fixture(t),raw=f.signed(),results=await Promise.all(Array.from({length:6},()=>child(f,raw)));
 assert.equal(results.filter(x=>x==='accepted').length,1);assert.equal(results.filter(x=>x==='refused').length,5);
 assert.equal(await child(f,raw),'refused');assert.equal(await child(f,f.signed()),'accepted');
});
test('anchored adapter retains grant boundary and no downgrade',async t=>{
 const f=fixture(t);let allowed=false,calls=0,raw=f.signed();
 const a=createAnchoredAuthenticatedContextSourceFixtureAdapter({permit:()=>allowed,privacyPermit:()=>true,securityPermit:()=>true,transport:()=>{calls++;return raw;}},f.config);
 const h=createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},adapters:{[id]:a},meshPermit:()=>true,timeoutMs:150});
 const read=()=>h.read({actor:'fixture.reader',capabilityId:id});
 assert.equal((await read()).error.code,'denied');assert.equal(calls,0);allowed=true;assert.equal((await read()).ok,true);
 assert.equal((await read()).error.code,'unavailable');raw=f.signed();
 renameSync(f.anchorPath,join(f.root,'missing-anchor'));assert.equal((await read()).error.code,'unavailable');
 reject(()=>create({...f.config,anchorDirectory:undefined}));
});


function anchorCopy(f,label) {
 const dir=join(f.root,label);mkdirSync(dir,{mode:0o700});
 const path=join(dir,'context-anchor.sqlite3');
 for(const s of ['-journal','-wal','-shm'])assert.equal(existsSync(f.anchorPath+s),false);
 copyFileSync(f.anchorPath,path,constants.COPYFILE_EXCL);chmodSync(path,0o600);return {dir,path};
}
function observedPin(f) {
 // Fixture controller stands in for separately trusted custody. Never use
 // a restored candidate as the source of the expected pin.
 const db=new DatabaseSync(f.anchorPath,{readOnly:true});
 try{return db.prepare('SELECT sequence,digest FROM checkpoint').get();}finally{db.close();}
}
function verifyPinned(f,ledgerDir,anchorDir,pin) {
 return verifyPinnedReplayRecovery(ledgerDir,f.config.ledgerGeneration,f.config.keySha256,anchorDir,f.config.anchorGeneration,pin.sequence,pin.digest);
}
test('externally retained current pin refuses coordinated rollback of both valid stores',t=>{
 const f=fixture(t),stale=snapshot(f,'stale-ledger'),staleAnchor=anchorCopy(f,'stale-anchor'),v=create(f.config),raw=f.signed();
 assert.equal(v.project(raw).state,'ok');
 // Retain current pin BEFORE any simulated rollback or restoration.
 const pin=Object.freeze(observedPin(f)),latest=snapshot(f,'latest-ledger'),latestAnchor=anchorCopy(f,'latest-anchor');
 // The ordinary local checkpoint accepts this mutually consistent stale pair.
 assert.ok(create({...f.config,ledgerDirectory:stale.dir,anchorDirectory:staleAnchor.dir}));
 reject(()=>verifyPinned(f,stale.dir,staleAnchor.dir,pin));
 const ledgerBytes=readFileSync(latest.p),anchorBytes=readFileSync(latestAnchor.path);
 assert.equal(verifyPinned(f,latest.dir,latestAnchor.dir,pin),true);
 assert.deepEqual(readFileSync(latest.p),ledgerBytes);assert.deepEqual(readFileSync(latestAnchor.path),anchorBytes);
 // Refuse crossed pairs and incorrect independent pin components.
 reject(()=>verifyPinned(f,latest.dir,staleAnchor.dir,pin));
 reject(()=>verifyPinned(f,stale.dir,latestAnchor.dir,pin));
 reject(()=>verifyPinned(f,latest.dir,latestAnchor.dir,{...pin,sequence:pin.sequence-1}));
 reject(()=>verifyPinned(f,latest.dir,latestAnchor.dir,{...pin,digest:'0'.repeat(64)}));
 const recovered=create({...f.config,ledgerDirectory:latest.dir,anchorDirectory:latestAnchor.dir});
 reject(()=>recovered.project(raw));
});
test('pinned recovery refuses sidecars and absent or unsafe pins without mutation',t=>{
 const f=fixture(t),v=create(f.config);v.project(f.signed());
 const pin=observedPin(f),ledger=snapshot(f,'ledger-candidate'),anchor=anchorCopy(f,'anchor-candidate');
 reject(()=>verifyPinned(f,ledger.dir,anchor.dir,{sequence:undefined,digest:pin.digest}));
 reject(()=>verifyPinned(f,ledger.dir,anchor.dir,{sequence:pin.sequence,digest:undefined}));
 const bytes=readFileSync(ledger.p),ab=readFileSync(anchor.path);
 const journal=ledger.p+'-journal';copyFileSync(ledger.p,journal,constants.COPYFILE_EXCL);chmodSync(journal,0o600);
 reject(()=>verifyPinned(f,ledger.dir,anchor.dir,pin));
 assert.equal(existsSync(journal),true);assert.deepEqual(readFileSync(ledger.p),bytes);assert.deepEqual(readFileSync(anchor.path),ab);
});
