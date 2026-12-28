import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync, copyFileSync, writeFileSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { generateKeyPairSync } from 'node:crypto';
import { DatabaseSync } from 'node:sqlite';
import { spawnSync } from 'node:child_process';
import { openDurableLifecycle } from './durable.mjs';

const fingerprint = byte => Array(32).fill(byte).join(':');
const enrollment={issuer:'fixture-ca',subject:'fixture-alice',owner:'fixture-alpha',fingerprint:fingerprint('AA')};

test('signed durable lifecycle, restart and rollback boundary',()=>{
  const dir=mkdtempSync(join(tmpdir(),'nexus-durable-'));
  const {privateKey:signingKey,publicKey:verificationKey}=generateKeyPairSync('ed25519');
  const path=join(dir,'state.sqlite'), backup=join(dir,'old.sqlite');
  let at=1000, authority, second;
  const opts={path,signingKey,verificationKey,authorityId:'fixture-store',now:()=>at};
  const reopen=extra=>openDurableLifecycle({...opts,...extra});
  try{
    assert.throws(()=>reopen());assert.equal(existsSync(path),false);
    authority=reopen({initialize:true,enrollment});
    assert.throws(()=>reopen({initialize:true,enrollment}));
    assert.equal(authority.state().revision,0);
    assert.equal(authority.issue(0,1200).revision,1);
    const issued=authority.state();
    assert.equal(issued.grantId,1);assert.equal(issued.epoch,0);
    authority.close();authority=null;
    copyFileSync(path,backup);
    authority=reopen({minimumSequence:issued.sequence});
    assert.equal(authority.state().grantId,1);
    second=reopen();
    assert.equal(authority.renew(1,1300).revision,2);
    assert.throws(()=>second.revoke(1),/stale/);
    assert.equal(second.state().grantId,1);
    assert.equal(second.revoke(2).revision,3);
    const revoked=second.state();
    assert.equal(revoked.epoch,1);assert.equal(authority.state().grant.revoked,true);
    second.close();second=null;authority.close();authority=null;
    authority=reopen({minimumSequence:revoked.sequence});
    assert.equal(authority.state().grant.revoked,true);
    assert.throws(()=>authority.renew(3,1400));
    assert.equal(authority.rotate(3,fingerprint('BB')).revision,4);
    assert.equal(authority.state().epoch,2);
    assert.equal(authority.state().grant,null);
    authority.close();authority=null;
    authority=reopen();
    assert.throws(()=>authority.rotate(4,fingerprint('AA')));
    assert.equal(authority.issue(4,1300).revision,5);
    assert.equal(authority.state().grantId,5);
    at=1300;const expired=authority.state();
    authority.close();authority=null;at=1250;
    authority=reopen({minimumSequence:expired.sequence});
    assert.throws(()=>authority.snapshot(),/clock unavailable/);
    at=1300;assert.equal(authority.state().highWater,1300);
    authority.close();authority=null;
    assert.throws(()=>reopen({authorityId:'other-store'}));
    const wrong=generateKeyPairSync('ed25519');
    assert.throws(()=>reopen({signingKey:wrong.privateKey,verificationKey:wrong.publicKey}));
    copyFileSync(backup,path);
    assert.throws(()=>reopen({minimumSequence:expired.sequence}),/rollback/);
    // Without a trusted external floor, a correctly signed old state is not detectable.
    authority=reopen();assert.equal(authority.state().revision,1);authority.close();authority=null;
    const db=new DatabaseSync(path);
    db.exec("UPDATE state SET payload=replace(payload,'fixture-alice','fixture-other')");
    db.close();
    assert.throws(()=>reopen(),/signature/);
  } finally {second?.close();authority?.close();rmSync(dir,{recursive:true,force:true});}
});

test('committed state survives process kill; uncommitted transaction rolls back',()=>{
  const dir=mkdtempSync(join(tmpdir(),'nexus-crash-'));
  const {privateKey:signingKey,publicKey:verificationKey}=generateKeyPairSync('ed25519');
  const path=join(dir,'state.sqlite'), privatePath=join(dir,'key.pem'), publicPath=join(dir,'public.pem');
  let authority;
  const opts={path,signingKey,verificationKey,authorityId:'fixture-crash',now:()=>1000};
  try{
    authority=openDurableLifecycle({...opts,initialize:true,enrollment});authority.close();authority=null;
    writeFileSync(privatePath,signingKey.export({type:'pkcs8',format:'pem'}),{mode:0o600});
    writeFileSync(publicPath,verificationKey.export({type:'spki',format:'pem'}),{mode:0o600});
    const script=`
      import {readFileSync} from 'node:fs';
      import {createPrivateKey,createPublicKey} from 'node:crypto';
      import {openDurableLifecycle} from ${JSON.stringify(new URL('./durable.mjs',import.meta.url).href)};
      const [path,priv,pub]=process.argv.slice(1);
      const a=openDurableLifecycle({path,signingKey:createPrivateKey(readFileSync(priv)),verificationKey:createPublicKey(readFileSync(pub)),authorityId:'fixture-crash',now:()=>1000});
      a.issue(0,1200);process.kill(process.pid,'SIGKILL');
    `;
    const child=spawnSync(process.execPath,['--input-type=module','-e',script,path,privatePath,publicPath],{timeout:5000});
    assert.equal(child.signal,'SIGKILL',child.stderr?.toString());
    authority=openDurableLifecycle(opts);const committed=authority.state();
    assert.equal(committed.revision,1);assert.equal(committed.grantId,1);
    authority.close();authority=null;
    const partial=spawnSync(process.execPath,['--input-type=module','-e',
      "import {DatabaseSync} from 'node:sqlite';const db=new DatabaseSync(process.argv[1]);db.exec(\"BEGIN IMMEDIATE; UPDATE state SET payload='incomplete'\");process.kill(process.pid,'SIGKILL');",path],{timeout:5000});
    assert.equal(partial.signal,'SIGKILL',partial.stderr?.toString());
    authority=openDurableLifecycle({...opts,minimumSequence:committed.sequence});
    assert.deepEqual(authority.state(),committed);
  }finally{authority?.close();rmSync(dir,{recursive:true,force:true});}
});
