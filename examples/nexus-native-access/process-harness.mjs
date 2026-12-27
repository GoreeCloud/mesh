// Parent-only orchestration for disposable issuer and owner child processes.
import {fork,execFile,spawn} from 'node:child_process';
import {promisify} from 'node:util';
import {mkdirSync,copyFileSync,writeFileSync,readFileSync} from 'node:fs';
import {join} from 'node:path';
import {generateKeyPairSync} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
import https from 'node:https';
import {fingerprint} from './read.mjs';

const worker=fileURLToPath(new URL('./process-worker.mjs',import.meta.url));
function message(child,trigger){
  return new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>finish(new Error('child response deadline')),15000);
    const onMessage=value=>finish(null,value);
    const onExit=()=>finish(new Error('child exited before reply'));
    const onError=error=>finish(error);
    function finish(error,value){
      clearTimeout(timer);
      child.off('message',onMessage);child.off('exit',onExit);child.off('error',onError);
      if(error)reject(error);else resolve(value);
    }
    child.once('message',onMessage);child.once('exit',onExit);child.once('error',onError);
    try{trigger?.();}catch(error){finish(error);}
  });
}
function start(role,dir,port,mode,children){
  const child=fork(worker,[role,dir,String(port),mode],{env:{},execArgv:[],stdio:['ignore','ignore','pipe','ipc']});
  children.push(child);
  child.stderr.resume();
  return message(child).then(ready=>{
    assert.equal(ready.type,'ready');assert.equal(ready.role,role);assert.equal(ready.pid,child.pid);
    assert.ok(Number.isInteger(ready.port)&&ready.port>0);
    return {child,port:ready.port};
  });
}
function startPython(dir,children){
  const script=fileURLToPath(new URL('./python_owner.py',import.meta.url));
  const child=spawn('python3',['-I','-B',script,dir,String(process.pid)],{env:{},stdio:['ignore','pipe','pipe']});
  children.push(child);child.stderr.resume();
  return new Promise((resolve,reject)=>{
    let output='';
    const timer=setTimeout(()=>finish(new Error('Python owner readiness deadline')),15000);
    const onExit=()=>finish(new Error('Python owner exited before readiness'));
    const onError=error=>finish(error);
    const onData=chunk=>{
      output+=chunk.toString('utf8');
      if(output.length>1024)return finish(new Error('oversized readiness'));
      if(!output.includes('\n'))return;
      try{
        const ready=JSON.parse(output.trim());
        assert.equal(ready.type,'ready');assert.equal(ready.role,'python-owner');
        assert.ok(Number.isInteger(ready.port)&&ready.port>0);
        finish(null,{child,port:ready.port});
      }catch(error){finish(error);}
    };
    function finish(error,value){
      clearTimeout(timer);
      child.off('exit',onExit);child.off('error',onError);child.stdout.off('data',onData);
      child.stdout.resume();
      if(error)reject(error);else resolve(value);
    }
    child.once('exit',onExit);child.once('error',onError);child.stdout.on('data',onData);
  });
}
async function kill(child,signal='SIGKILL'){
  if(child.exitCode!==null||child.signalCode!==null)return;
  await new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>{child.off('exit',done);reject(new Error('child exit deadline'));},5000);
    function done(){clearTimeout(timer);resolve();}
    child.once('exit',done);
    if(!child.kill(signal)){clearTimeout(timer);child.off('exit',done);reject(new Error('child signal failed'));}
  });
}
const mutate=async(child,type,revision)=>{
  const response=await message(child,()=>child.send({type,revision}));
  assert.deepEqual(response,{type:'committed',revision:revision+1});
};
export async function processConformance(dir,runtime="node"){
  assert.ok(["node","python"].includes(runtime));
  const children=[];
  const issuerDir=join(dir,runtime+'-process-issuer'),ownerDir=join(dir,runtime+'-process-owner'),appDir=join(dir,runtime+'-process-app');
  mkdirSync(issuerDir,{mode:0o700});mkdirSync(ownerDir,{mode:0o700});mkdirSync(appDir,{mode:0o700});
  const copy=(target,names)=>{for(const name of names)copyFileSync(join(dir,name),join(target,name));};
  copy(issuerDir,['ca.pem','issuer.key','issuer.pem','owner-client.pem']);
  copy(ownerDir,['ca.pem','server.key','server.pem','owner-client.key','owner-client.pem','issuer.pem']);
  copy(appDir,['ca.pem','alice.key','alice.pem','other.key','other.pem','bad.key','bad.pem']);
  const python=(port,mode)=>promisify(execFile)('python3',['-I','-B',fileURLToPath(new URL('./conformance.py',import.meta.url)),String(port),appDir,mode],{timeout:30000,maxBuffer:4096});
  const {privateKey,publicKey}=generateKeyPairSync('ed25519');
  writeFileSync(join(issuerDir,'signing-private.pem'),privateKey.export({type:'pkcs8',format:'pem'}),{mode:0o600});
  for(const target of [issuerDir,ownerDir])writeFileSync(join(target,'signing-public.pem'),publicKey.export({type:'spki',format:'pem'}),{mode:0o600});
  writeFileSync(join(issuerDir,'config.json'),JSON.stringify({appFingerprint:fingerprint(readFileSync(join(dir,'alice.pem')))}),{mode:0o600});
  const app=port=>new Promise((resolve,reject)=>{
    const req=https.get({host:'127.0.0.1',port,path:'/nexus/0.3/capabilities/fixture.alpha.status.read',
      key:readFileSync(join(dir,'alice.key')),cert:readFileSync(join(dir,'alice.pem')),ca:readFileSync(join(dir,'ca.pem')),
      minVersion:'TLSv1.3',maxVersion:'TLSv1.3',agent:false,signal:AbortSignal.timeout(5000)},res=>{
        res.resume();res.on('error',reject);res.on('end',()=>resolve(res.statusCode));
    });req.on('error',reject);
  });
  try{
    let issuer=await start('issuer',issuerDir,0,'init',children);
    writeFileSync(join(ownerDir,'config.json'),JSON.stringify({issuerPort:issuer.port}),{mode:0o600});
    const startOwner=mode=>runtime==='python'?startPython(ownerDir,children):start('owner',ownerDir,0,mode,children);
    let owner=await startOwner('init');
    assert.notEqual(issuer.child.pid,owner.child.pid);
    assert.notEqual(issuer.child.pid,process.pid);assert.notEqual(owner.child.pid,process.pid);
    assert.equal(await app(owner.port),404);
    await mutate(issuer.child,'issue',0);
    assert.equal(await app(owner.port),200);
    await python(owner.port,'allowed');
    if(runtime==='python'){
      for(const mode of ['corrupt','replay','wrong-audience','old-sequence','wrong-scope','future-grant']){
        assert.deepEqual(await message(issuer.child,()=>issuer.child.send({type:'fixture-response',mode})),{type:'configured'});
        assert.equal(await app(owner.port),503);
      }
      assert.deepEqual(await message(issuer.child,()=>issuer.child.send({type:'fixture-response',mode:'normal'})),{type:'configured'});
      assert.equal(await app(owner.port),200);
    }
    // Suspend only the child we own; owner must respond without the issuer event loop.
    assert.ok(issuer.child.kill('SIGSTOP'));
    try{const started=performance.now();assert.equal(await app(owner.port),503);assert.ok(performance.now()-started<4000);}
    finally{issuer.child.kill('SIGCONT');}
    assert.equal(await app(owner.port),200);
    await mutate(issuer.child,'revoke',1);
    assert.equal(await app(owner.port),404);
    const issuerPort=issuer.port;
    await kill(issuer.child);
    assert.equal(await app(owner.port),503);
    await python(owner.port,'unavailable');
    issuer=await start('issuer',issuerDir,issuerPort,'recover',children);
    assert.equal(await app(owner.port),404);
    await python(owner.port,'denied');
    await mutate(issuer.child,'issue',2);
    assert.equal(await app(owner.port),200);
    await kill(owner.child);
    owner=await startOwner('recover');
    assert.equal(await app(owner.port),200);
    await mutate(issuer.child,'revoke',3);
    assert.equal(await app(owner.port),404);
  }finally{
    await Promise.all(children.map(child=>kill(child)));
  }
}
