import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { execFile, execFileSync } from 'node:child_process';
import https from 'node:https';
import { generateKeyPairSync } from 'node:crypto';
import { promisify } from 'node:util';
import { fileURLToPath } from 'node:url';
import { checkServerIdentity, connect } from 'node:tls';
import { createReadFixture, fingerprint } from './read.mjs';
import { createLifecycle } from './lifecycle.mjs';
import { openDurableLifecycle } from './durable.mjs';
import { initialState } from './lifecycle.mjs';
import { openCheckpoint, checkpointOf } from './checkpoint.mjs';
import { createSnapshotIssuer, createVerifiedAccess } from './snapshot.mjs';
import { createIssuerServer, createIssuerExchange } from './issuer-channel.mjs';
import { processConformance } from './process-harness.mjs';

test('direct mTLS owner grant conformance (disposable loopback)', async t => {
  const dir = mkdtempSync(join(tmpdir(),'nexus-access-'));
  const openssl = (...args) => execFileSync('openssl',args,{cwd:dir,stdio:'ignore'});
  const read = name => readFileSync(join(dir,name));
  let server;
  try {
    openssl('req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256','-nodes','-days','1','-addext','basicConstraints=critical,CA:TRUE,pathlen:0','-addext','keyUsage=critical,keyCertSign,cRLSign','-addext','subjectKeyIdentifier=hash','-subj','/CN=Fixture CA','-keyout','ca.key','-out','ca.pem');
    openssl('req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256','-nodes','-days','1','-addext','basicConstraints=critical,CA:TRUE,pathlen:0','-addext','keyUsage=critical,keyCertSign,cRLSign','-addext','subjectKeyIdentifier=hash','-subj','/CN=Untrusted CA','-keyout','badca.key','-out','badca.pem');
    for (const [name,ca,ext] of [['server','ca','subjectAltName=IP:127.0.0.1\nextendedKeyUsage=serverAuth'],['alice','ca','extendedKeyUsage=clientAuth'],['other','ca','extendedKeyUsage=clientAuth'],['bad','badca','extendedKeyUsage=clientAuth'],['issuer','ca','subjectAltName=IP:127.0.0.1\nextendedKeyUsage=serverAuth'],['owner-client','ca','extendedKeyUsage=clientAuth']]) {
      openssl('req','-new','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256','-nodes','-subj','/CN='+name,'-keyout',name+'.key','-out',name+'.csr');
      writeFileSync(join(dir,name+'.ext'),'basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid,issuer\n'+ext);
      openssl('x509','-req','-in',name+'.csr','-CA',ca+'.pem','-CAkey',ca+'.key','-CAcreateserial','-days','1','-extfile',name+'.ext','-out',name+'.pem');
    }
    for (const [name,ca,purpose] of [['server','ca','sslserver'],['alice','ca','sslclient'],['other','ca','sslclient'],['bad','badca','sslclient'],['issuer','ca','sslserver'],['owner-client','ca','sslclient']]) {
      openssl('verify','-x509_strict','-purpose',purpose,'-CAfile',ca+'.pem',name+'.pem');
    }
    const enrollment={issuer:'fixture-ca',subject:'fixture-alice',owner:'fixture-alpha',fingerprint:fingerprint(read('alice.pem'))};
    const valid={...enrollment,audience:'fixture-alpha',capability:'fixture.alpha.status.read',effect:'read',revoked:false,notBefore:100,expires:200};
    let grant=valid, now=150;
    for (const invalid of [{...enrollment,subject:''},{...enrollment,subject:'alice\n'},{...enrollment,extra:true},Object.create(enrollment)]) {
      assert.throws(()=>createReadFixture({key:read('server.key'),cert:read('server.pem'),ca:read('ca.pem'),enrollment:invalid,currentGrant:()=>valid}),TypeError);
    }
    server=createReadFixture({key:read('server.key'),cert:read('server.pem'),ca:read('ca.pem'),enrollment,currentGrant:()=>{ if (grant instanceof Error) throw grant; return grant; },now:()=>now});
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
      for(const patch of [{issuer:'other'},{subject:'other'},{fingerprint:'AA:'.repeat(31)+'AA'},{owner:'other'},{audience:'other'},{effect:'write'},{capability:'fixture.beta.status.read'},{revoked:true},{notBefore:151},{expires:150}]){
        grant={...valid,...patch};assert.deepEqual(await request(),deny);assert.deepEqual((await request(prefix)).body.capabilities,[]);
      }
      grant=null;assert.deepEqual(await request(),deny);
      grant=undefined;assert.equal((await request()).status,503);
      grant=valid;now=200;assert.deepEqual(await request(),deny);now=150;assert.equal((await request()).status,200);
    });
    await t.test('malformed grant and unavailable authority fail closed',async()=>{
      let getterCalls=0;
      const getter={...valid};Object.defineProperty(getter,'subject',{enumerable:true,get(){getterCalls++;return valid.subject;}});
      for(const invalid of [undefined,42,[],Promise.resolve(valid),Object.create(valid),getter,
        {...valid,extra:true},{...valid,expires:'200'},{...valid,expires:100},{...valid,revoked:0},
        {...valid,fingerprint:'wrong'},{...valid,subject:''},{...valid,subject:'fixture-alice\n'},{...valid,capability:valid.capability+'\n'},new Error('fixture outage')]) {
        grant=invalid;assert.equal((await request()).status,503);assert.equal((await request(prefix)).status,503);
      }
      assert.equal(getterCalls,0);
      grant=valid;now=NaN;assert.equal((await request()).status,503);now=150;
    });
    await t.test('independent Python HTTPS client',async()=>{
      const run=mode=>promisify(execFile)('python3',['-I','-B',fileURLToPath(new URL('./conformance.py',import.meta.url)),
        String(server.address().port),dir,mode],{timeout:15000,maxBuffer:4096});
      try {
        grant=valid;await run('allowed');
        grant={...valid,revoked:true};await run('denied');
        grant=undefined;await run('unavailable');
        grant=valid;await run('allowed');
      } finally {grant=valid;}
    });
    await t.test('raw duplicate Host, upgrade and CONNECT denied',async()=>{
      const raw=message=>new Promise((resolve,reject)=>{
        const socket=connect({host:'127.0.0.1',port:server.address().port,ca:read('ca.pem'),key:read('alice.key'),cert:read('alice.pem'),minVersion:'TLSv1.3',maxVersion:'TLSv1.3'},()=>socket.write(message));
        let text='';socket.setEncoding('utf8');socket.on('data',chunk=>text+=chunk);
        socket.on('error',reject);socket.on('close',()=>resolve(text));
        socket.setTimeout(3000,()=>socket.destroy(new Error('timeout')));
      });
      const host='127.0.0.1:'+server.address().port;
      const duplicate=await raw('GET '+target+' HTTP/1.1\r\nHost: '+host+'\r\nHost: other\r\nConnection: close\r\n\r\n');
      assert.match(duplicate,/^HTTP\/1\.1 404 /);assert.doesNotMatch(duplicate,/synthetic-ready/);
      for(const message of ['GET '+target+' HTTP/1.1\r\nHost: '+host+'\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n\r\n','CONNECT '+host+' HTTP/1.1\r\nHost: '+host+'\r\n\r\n']) {
        assert.equal(await raw(message),'');
      }
    });
    await t.test('unknown path, legacy fallback, query and spoofed identity denied',async()=>{
      for(const path of [prefix+'/unknown',target+'?x=1',target+'/',target.replace('0.3','0.2')]) assert.deepEqual(await request(path),deny);
      for(const headers of [{authorization:'Bearer test'},{'x-actor':'fixture-alice'},{forwarded:'for=127.0.0.1'},{'x-forwarded-for':'127.0.0.1'},{'x-forwarded-host':'other'},{host:'other'},{'content-length':'0'}]) assert.deepEqual(await request(target,'alice',headers),deny);
    });
    await t.test('trusted lifecycle issue, renew, revoke and rotate over live TLS',async()=>{
      await new Promise(resolve=>{server.close(resolve);server.closeAllConnections();});
      let at=1000;
      const authority=createLifecycle({enrollment,now:()=>at});
      server=createReadFixture({key:read('server.key'),cert:read('server.pem'),ca:read('ca.pem'),
        currentAccess:()=>authority.snapshot(),now:()=>at});
      await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve);});
      assert.deepEqual(await request(),deny);
      assert.throws(()=>authority.issue(0,at+300001));
      assert.equal(authority.issue(0,1100).revision,1);
      assert.equal((await request()).status,200);
      assert.throws(()=>authority.issue(1,1200));
      assert.throws(()=>authority.renew(0,1200));
      assert.throws(()=>authority.renew(1,1050));
      assert.equal(authority.renew(1,1200).revision,2);
      at=1100;assert.equal((await request()).status,200);
      assert.equal(authority.revoke(2).revision,3);
      assert.deepEqual(await request(),deny);
      assert.throws(()=>authority.renew(3,1300));
      assert.equal(authority.issue(3,1300).revision,4);
      assert.equal((await request()).status,200);
      assert.throws(()=>authority.rotate(3,fingerprint(read('other.pem'))));
      assert.equal(authority.rotate(4,fingerprint(read('other.pem'))).revision,5);
      assert.deepEqual(await request(),deny);assert.deepEqual(await request(target,'other'),deny);
      assert.throws(()=>authority.rotate(5,enrollment.fingerprint));
      assert.equal(authority.issue(5,1300).revision,6);
      assert.deepEqual(await request(),deny);assert.equal((await request(target,'other')).status,200);
      at=1300;assert.deepEqual(await request(target,'other'),deny);
      assert.throws(()=>authority.renew(6,1400));
      at=1250;assert.equal((await request(target,'other')).status,503);
      assert.throws(()=>authority.issue(6,1400));
      at=1300;assert.equal(authority.issue(6,1400).revision,7);
      assert.equal((await request(target,'other')).status,200);
      assert.equal(authority.state().grant.subject,enrollment.subject);
      assert.ok(Object.isFrozen(authority.state().grant));
    });
    await t.test('durable owner access survives restart without restoring revoked grants',async()=>{
      await new Promise(resolve=>{server.close(resolve);server.closeAllConnections();});
      let at=1000, authority;
      const {privateKey:signingKey,publicKey:verificationKey}=generateKeyPairSync('ed25519');
      const options={path:join(dir,'durable.sqlite'),signingKey,verificationKey,authorityId:'fixture-live',now:()=>at};
      const start=async()=>{
        server=createReadFixture({key:read('server.key'),cert:read('server.pem'),ca:read('ca.pem'),
          currentAccess:()=>authority.snapshot(),now:()=>{throw new Error('second clock must not be used');}});
        await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve);});
      };
      try {
        authority=openDurableLifecycle({...options,initialize:true,enrollment});
        authority.issue(0,1200);
        await start();assert.equal((await request()).status,200);
        authority.revoke(1);const checkpoint=authority.state().sequence;
        await new Promise(resolve=>{server.close(resolve);server.closeAllConnections();});
        authority.close();authority=openDurableLifecycle({...options,minimumSequence:checkpoint});
        await start();assert.deepEqual(await request(),deny);
        authority.rotate(2,fingerprint(read('other.pem')));
        authority.issue(3,1300);
        assert.deepEqual(await request(),deny);assert.equal((await request(target,'other')).status,200);
        at=1300;assert.deepEqual(await request(target,'other'),deny);
        authority.close();authority=openDurableLifecycle(options);at=1299;
        assert.equal((await request(target,'other')).status,503);
      } finally {authority?.close();}
    });
    await t.test('anchored issuer signed snapshot drives real owner mTLS decisions',async()=>{
      await new Promise(resolve=>{server.close(resolve);server.closeAllConnections();});
      const {privateKey:signingKey,publicKey:verificationKey}=generateKeyPairSync('ed25519');
      const authorityId='fixture-anchored',audience='fixture-alpha';
      let at=1000,anchor,authority,saved;
      try{
        anchor=openCheckpoint({path:join(dir,'anchored-checkpoint.sqlite'),initialize:true,initial:checkpointOf(initialState(enrollment,authorityId),verificationKey)});
        authority=openDurableLifecycle({path:join(dir,'anchored-issuer.sqlite'),initialize:true,enrollment,signingKey,verificationKey,authorityId,checkpoint:anchor,now:()=>at});
        authority.state();
        const issuer=createSnapshotIssuer({authority,signingKey,authorityId,audience});
        let exchange=r=>saved=issuer(r);
        const access=createVerifiedAccess({exchange:r=>exchange(r),verificationKey,authorityId,audience,now:()=>at});
        server=createReadFixture({key:read('server.key'),cert:read('server.pem'),ca:read('ca.pem'),currentAccess:access});
        await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve);});
        assert.deepEqual(await request(),deny);
        authority.issue(0,1200);assert.equal((await request()).status,200);
        authority.revoke(1);
        exchange=()=>saved;assert.equal((await request()).status,503);
        exchange=issuer;assert.deepEqual(await request(),deny);
        authority.rotate(2,fingerprint(read('other.pem')));authority.issue(3,1300);
        assert.deepEqual(await request(),deny);assert.equal((await request(target,'other')).status,200);
        at=1300;assert.deepEqual(await request(target,'other'),deny);
        anchor.close();assert.equal((await request(target,'other')).status,503);
      }finally{authority?.close();anchor?.close();}
    });
    await t.test('separate authenticated issuer channel and owner denial paths',async()=>{
      await new Promise(resolve=>{server.close(resolve);server.closeAllConnections();});
      const {privateKey:signingKey,publicKey:verificationKey}=generateKeyPairSync('ed25519');
      const authorityId='fixture-network',audience='fixture-alpha';
      let at=1000,anchor,authority,issuerServer,stalled;
      const listen=async s=>{await new Promise((resolve,reject)=>{s.once('error',reject);s.listen(0,'127.0.0.1',resolve);});return s.address().port;};
      const stop=async s=>{if(s?.listening)await new Promise(resolve=>{s.close(resolve);s.closeAllConnections();});};
      const credentials=name=>({key:read(name+'.key'),cert:read(name+'.pem'),ca:read('ca.pem')});
      try{
        anchor=openCheckpoint({path:join(dir,'network-anchor.sqlite'),initialize:true,initial:checkpointOf(initialState(enrollment,authorityId),verificationKey)});
        authority=openDurableLifecycle({path:join(dir,'network-issuer.sqlite'),initialize:true,enrollment,signingKey,verificationKey,authorityId,checkpoint:anchor,now:()=>at});
        authority.state();
        const issuer=createSnapshotIssuer({authority,signingKey,authorityId,audience});
        let issuerCalls=0;
        issuerServer=createIssuerServer({...credentials('issuer'),ownerFingerprint:fingerprint(read('owner-client.pem')),issuer:r=>{issuerCalls++;return issuer(r);}});
        const port=await listen(issuerServer);
        const config={port,...credentials('owner-client'),issuerFingerprint:fingerprint(read('issuer.pem'))};
        const requestBody={audience,nonce:'aa'.repeat(32)};
        await assert.rejects(createIssuerExchange({...config,...credentials('alice')})(requestBody));
        await assert.rejects(createIssuerExchange({...config,issuerFingerprint:fingerprint(read('server.pem'))})(requestBody));
        const rawRequest=(body,headers={})=>new Promise((resolve,reject)=>{
          const req=https.request({host:'127.0.0.1',port,path:'/nexus/issuer/1/snapshot',method:'POST',
            ...credentials('owner-client'),agent:false,minVersion:'TLSv1.3',maxVersion:'TLSv1.3',
            headers:{'content-type':'application/json','content-length':Buffer.byteLength(body),...headers}},res=>{res.resume();res.once('end',()=>resolve(res.statusCode));});
          req.on('error',reject);req.setTimeout(2000,()=>req.destroy(new Error('timeout')));req.end(body);
        });
        const validBody=JSON.stringify(requestBody);
        for(const body of ['{}',validBody+' ',validBody.replace('"audience"','"unexpected"'),JSON.stringify({...requestBody,audience:'other'}),validBody.replace('"nonce":','"audience":"fixture-alpha","nonce":'),'x'.repeat(257)]) {
          assert.equal(await rawRequest(body),404);
        }
        assert.equal(await rawRequest(validBody,{'x-actor':'fixture-alpha'}),404);
        assert.equal(issuerCalls,0);
        let exchange=createIssuerExchange(config);
        const access=createVerifiedAccess({exchange:(r,o)=>exchange(r,o),verificationKey,authorityId,audience,now:()=>at,asynchronous:true});
        server=createReadFixture({...credentials('server'),currentAccessAsync:access});
        await listen(server);
        assert.deepEqual(await request(),deny);
        authority.issue(0,1200);assert.equal((await request()).status,200);
        authority.revoke(1);assert.deepEqual(await request(),deny);
        authority.rotate(2,fingerprint(read('other.pem')));authority.issue(3,1300);
        assert.deepEqual(await request(),deny);assert.equal((await request(target,'other')).status,200);
        const pre=issuerCalls;
        const aborted=new AbortController();aborted.abort();
        await assert.rejects(exchange(requestBody,{signal:aborted.signal}));
        assert.equal(issuerCalls,pre);
        stalled=https.createServer({...credentials('issuer'),requestCert:true,rejectUnauthorized:true,minVersion:'TLSv1.3',maxVersion:'TLSv1.3'},(_req,_res)=>{});
        const stalledPort=await listen(stalled);
        exchange=createIssuerExchange({...config,port:stalledPort});
        const started=performance.now();
        assert.equal((await request(target,'other')).status,503);
        assert.ok(performance.now()-started<2500);
        await stop(stalled);
        exchange=createIssuerExchange(config);
        assert.equal((await request(target,'other')).status,200);
        await stop(issuerServer);
        assert.equal((await request(target,'other')).status,503);
      }finally{await stop(stalled);await stop(issuerServer);authority?.close();anchor?.close();}
    });
    await t.test('isolated issuer and owner child processes survive issuer failure without restoring access',async()=>{
      await new Promise(resolve=>{server.close(resolve);server.closeAllConnections();});
      await processConformance(dir);
    });
    await t.test('independent Python owner interoperates with Node issuer and rejects invalid signed snapshots',async()=>{
      await processConformance(dir,'python');
    });
  } finally {
    if(server) await new Promise(resolve=>{server.close(resolve);server.closeAllConnections();});
    rmSync(dir,{recursive:true,force:true});
  }
});
