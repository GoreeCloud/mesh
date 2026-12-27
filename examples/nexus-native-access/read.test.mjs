import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { execFileSync } from 'node:child_process';
import https from 'node:https';
import { checkServerIdentity } from 'node:tls';
import { createReadFixture, fingerprint } from './read.mjs';

test('direct mTLS owner grant conformance (disposable loopback)', async t => {
  const dir = mkdtempSync(join(tmpdir(),'nexus-access-'));
  const openssl = (...args) => execFileSync('openssl',args,{cwd:dir,stdio:'ignore'});
  const read = name => readFileSync(join(dir,name));
  let server;
  try {
    openssl('req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256','-nodes','-days','1','-subj','/CN=Fixture CA','-keyout','ca.key','-out','ca.pem');
    openssl('req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256','-nodes','-days','1','-subj','/CN=Untrusted CA','-keyout','badca.key','-out','badca.pem');
    for (const [name,ca,ext] of [['server','ca','subjectAltName=IP:127.0.0.1\nextendedKeyUsage=serverAuth'],['alice','ca','extendedKeyUsage=clientAuth'],['other','ca','extendedKeyUsage=clientAuth'],['bad','badca','extendedKeyUsage=clientAuth']]) {
      openssl('req','-new','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256','-nodes','-subj','/CN='+name,'-keyout',name+'.key','-out',name+'.csr');
      writeFileSync(join(dir,name+'.ext'),ext);
      openssl('x509','-req','-in',name+'.csr','-CA',ca+'.pem','-CAkey',ca+'.key','-CAcreateserial','-days','1','-extfile',name+'.ext','-out',name+'.pem');
    }
    const enrollment={issuer:'fixture-ca',subject:'fixture-alice',owner:'fixture-alpha',fingerprint:fingerprint(read('alice.pem'))};
    const valid={...enrollment,audience:'fixture-alpha',capability:'fixture.alpha.status.read',effect:'read',revoked:false,notBefore:100,expires:200};
    let grant=valid, now=150;
    server=createReadFixture({key:read('server.key'),cert:read('server.pem'),ca:read('ca.pem'),enrollment,currentGrant:()=>grant,now:()=>now});
    await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve);});
    const prefix='/nexus/0.3/capabilities', target=prefix+'/fixture.alpha.status.read';
    const request=(path=target,who='alice',headers={})=>new Promise((resolve,reject)=>{
      const identity=who?{key:read(who+'.key'),cert:read(who+'.pem')}:{};
      const req=https.get({host:'127.0.0.1',port:server.address().port,path,ca:read('ca.pem'),...identity,headers,agent:false,
        // Authenticate the actual loopback destination even when testing a forged HTTP Host.
        checkServerIdentity: (_,certificate)=>checkServerIdentity('127.0.0.1',certificate),minVersion:'TLSv1.3',maxVersion:'TLSv1.3',timeout:3000},res=>{
        let text='';res.setEncoding('utf8');res.on('data',x=>text+=x);res.on('error',reject);res.on('end',()=>resolve({status:res.statusCode,body:JSON.parse(text)}));
      });req.on('error',reject);req.on('timeout',()=>req.destroy(new Error('timeout')));
    });
    const deny={status:404,body:{title:'Not found',status:404}};
    await t.test('authorized direct read and discovery',async()=>{assert.equal((await request()).body.data.status,'synthetic-ready');assert.equal((await request(prefix)).body.capabilities.length,1);});
    await t.test('valid CA but not enrolled',async()=>{assert.deepEqual(await request(target,'other'),deny);assert.deepEqual((await request(prefix,'other')).body.capabilities,[]);});
    await t.test('missing/untrusted certificate',async()=>{await assert.rejects(request(target,''));await assert.rejects(request(target,'bad'));});
    await t.test('grant constraints and revocation',async()=>{
      for(const patch of [{issuer:'other'},{subject:'other'},{fingerprint:'wrong'},{owner:'other'},{audience:'other'},{effect:'write'},{capability:'other'},{revoked:true},{notBefore:151},{expires:150},{expires:'200'}]){
        grant={...valid,...patch};assert.deepEqual(await request(),deny);assert.deepEqual((await request(prefix)).body.capabilities,[]);
      }
      grant=null;assert.deepEqual(await request(),deny);
      grant=undefined;assert.equal((await request()).status,503);
      grant=valid;now=200;assert.deepEqual(await request(),deny);now=150;assert.equal((await request()).status,200);
    });
    await t.test('unknown path, legacy fallback, query and spoofed identity denied',async()=>{
      for(const path of [prefix+'/unknown',target+'?x=1',target+'/',target.replace('0.3','0.2')]) assert.deepEqual(await request(path),deny);
      for(const headers of [{authorization:'Bearer test'},{'x-actor':'fixture-alice'},{forwarded:'for=127.0.0.1'},{'x-forwarded-for':'127.0.0.1'},{'x-forwarded-host':'other'},{host:'other'},{'content-length':'0'}]) assert.deepEqual(await request(target,'alice',headers),deny);
    });
  } finally {
    if(server) await new Promise(resolve=>{server.close(resolve);server.closeAllConnections();});
    rmSync(dir,{recursive:true,force:true});
  }
});
