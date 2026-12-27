import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,rmSync,copyFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {generateKeyPairSync} from 'node:crypto';
import {initialState} from './lifecycle.mjs';
import {openDurableLifecycle} from './durable.mjs';
import {openCheckpoint,checkpointOf} from './checkpoint.mjs';
import {createSnapshotIssuer,createVerifiedAccess} from './snapshot.mjs';

test('separate checkpoint refuses restored issuer and interrupted commit',()=>{
  const dir=mkdtempSync(join(tmpdir(),'nexus-anchor-'));
  const {privateKey:signingKey,publicKey:verificationKey}=generateKeyPairSync('ed25519');
  const enrollment={issuer:'fixture-ca',subject:'fixture-alice',owner:'fixture-alpha',fingerprint:Array(32).fill('AA').join(':')};
  const authorityId='fixture-anchor',path=join(dir,'issuer.sqlite'),anchorPath=join(dir,'checkpoint.sqlite');
  let anchor,authority;
  try{
    assert.throws(()=>openCheckpoint({path:anchorPath}));
    anchor=openCheckpoint({path:anchorPath,initialize:true,initial:checkpointOf(initialState(enrollment,authorityId),verificationKey)});
    const options={path,signingKey,verificationKey,authorityId,checkpoint:anchor,now:()=>1000};
    authority=openDurableLifecycle({...options,initialize:true,enrollment});
    authority.issue(0,1200);authority.close();
    copyFileSync(path,join(dir,'old.sqlite'));
    authority=openDurableLifecycle(options);authority.revoke(1);authority.close();authority=null;
    copyFileSync(path,join(dir,'revoked.sqlite'));
    copyFileSync(join(dir,'old.sqlite'),path);
    assert.throws(()=>openDurableLifecycle(options),/checkpoint mismatch/);
    copyFileSync(join(dir,'revoked.sqlite'),path);
    authority=openDurableLifecycle(options);assert.equal(authority.state().grant.revoked,true);authority.close();authority=null;
    const broken={check:x=>anchor.check(x),advance:(a,b)=>{anchor.advance(a,b);throw new Error('simulated interruption');}};
    authority=openDurableLifecycle({...options,checkpoint:broken});
    assert.throws(()=>authority.issue(2,1300),/interruption/);
    assert.throws(()=>authority.state(),/checkpoint mismatch/);authority.close();authority=null;
    assert.throws(()=>openDurableLifecycle(options),/checkpoint mismatch/);
  }finally{authority?.close();anchor?.close();rmSync(dir,{recursive:true,force:true});}
});

test('signed nonce-bound owner snapshot rejects replay, wrong key and stale time',()=>{
  const dir=mkdtempSync(join(tmpdir(),'nexus-exchange-'));
  const {privateKey:signingKey,publicKey:verificationKey}=generateKeyPairSync('ed25519');
  const enrollment={issuer:'fixture-ca',subject:'fixture-alice',owner:'fixture-alpha',fingerprint:Array(32).fill('AA').join(':')};
  let at=1000,ownerTime=1000,authority,anchor;
  const authorityId='fixture-exchange',audience='fixture-alpha';
  try{
    anchor=openCheckpoint({path:join(dir,'anchor.sqlite'),initialize:true,initial:checkpointOf(initialState(enrollment,authorityId),verificationKey)});
    authority=openDurableLifecycle({path:join(dir,'issuer.sqlite'),initialize:true,enrollment,signingKey,verificationKey,authorityId,checkpoint:anchor,now:()=>at});
    const issuer=createSnapshotIssuer({authority,signingKey,authorityId,audience});
    let exchange=issuer, saved;
    const opts={exchange:r=>exchange(r),verificationKey,authorityId,audience,now:()=>ownerTime};
    const access=createVerifiedAccess(opts);
    assert.equal(access().grant,null);
    authority.issue(0,1200);
    exchange=r=>saved=issuer(r);assert.equal(access().grant.revoked,false);
    authority.revoke(1);
    exchange=()=>saved;assert.throws(access,/binding/);
    exchange=issuer;assert.equal(access().grant.revoked,true);
    exchange=r=>({...issuer(r),signature:'00'.repeat(64)});assert.throws(access,/signature/);
    exchange=issuer;
    const wrong=generateKeyPairSync('ed25519');
    assert.throws(createVerifiedAccess({...opts,verificationKey:wrong.publicKey}),/signature/);
    assert.throws(createVerifiedAccess({...opts,authorityId:'other'}),/binding/);
    assert.throws(createVerifiedAccess({...opts,minimumSequence:100}),/binding/);
    ownerTime=2001;assert.throws(access,/stale/);
    at=2001;assert.equal(access().grant.revoked,true);
    ownerTime=2000;assert.throws(access,/clock/);
    anchor.close();assert.throws(access);
  }finally{authority?.close();anchor?.close();rmSync(dir,{recursive:true,force:true});}
});
