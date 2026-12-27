// Signed, local SQLite fixture. Trusted disposable directory and test keys only.
import { DatabaseSync } from 'node:sqlite';
import { closeSync, openSync, lstatSync } from 'node:fs';
import { createPublicKey, sign, verify } from 'node:crypto';
import { checkpointOf } from './checkpoint.mjs';
import { initialState, validateState, advance, lifecycleMethods } from './lifecycle.mjs';
const domain=Buffer.concat([Buffer.from('Nexus fixture lifecycle state v1','ascii'),Buffer.from([0])]);
const signedBytes=payload=>Buffer.concat([domain,Buffer.from(payload,'utf8')]);
const maximum=16_384;
export function openDurableLifecycle({path, signingKey, verificationKey, authorityId, enrollment, initialize=false, minimumSequence=0, checkpoint, now=Date.now}){
  if(signingKey?.asymmetricKeyType!=='ed25519'||verificationKey?.asymmetricKeyType!=='ed25519'||
      signingKey.type!=='private'||verificationKey.type!=='public'||
      !createPublicKey(signingKey).export({type:'spki',format:'der'}).equals(verificationKey.export({type:'spki',format:'der'}))) throw new Error('invalid signing keys');
  if(!Number.isSafeInteger(minimumSequence)||minimumSequence<0||typeof authorityId!=='string')throw new Error('invalid recovery anchor');
  if(checkpoint!==undefined && (typeof checkpoint.check!=='function'||typeof checkpoint.advance!=='function'))throw new Error('invalid checkpoint');
  if(initialize){if(minimumSequence!==0)throw new Error('invalid initial anchor');closeSync(openSync(path,'wx',0o600));}
  const stat=lstatSync(path);
  if(!stat.isFile()||stat.nlink!==1||(stat.mode&0o077)!==0)throw new Error('unsafe fixture database');
  const db=new DatabaseSync(path);
  let closed=false;
  const transaction=fn=>{
    if(closed)throw new Error('authority closed');
    db.exec('BEGIN IMMEDIATE');
    try{const result=fn();db.exec('COMMIT');return result;}
    catch(error){try{db.exec('ROLLBACK');}catch{}throw error;}
  };
  const encode=state=>{
    const payload=JSON.stringify(state);
    if(Buffer.byteLength(payload)>maximum)throw new Error('state too large');
    return [payload,sign(null,signedBytes(payload),signingKey)];
  };
  let observedSequence=minimumSequence;
  const load=()=>{
    const row=db.prepare('SELECT payload, signature FROM state WHERE id=1 AND length(CAST(payload AS BLOB))<=16384 AND length(signature)=64').get();
    if(!row||typeof row.payload!=='string'||Buffer.byteLength(row.payload)>maximum||
      !(row.signature instanceof Uint8Array)||row.signature.length!==64||
      !verify(null,signedBytes(row.payload),verificationKey,row.signature))throw new Error('invalid state signature');
    const state=validateState(JSON.parse(row.payload));
    if(JSON.stringify(state)!==row.payload||state.authorityId!==authorityId||state.sequence<observedSequence)throw new Error('invalid state or rollback');
    if(checkpoint)checkpoint.check(checkpointOf(state,verificationKey));
    observedSequence=state.sequence;
    return state;
  };
  try{
    db.exec('PRAGMA trusted_schema=OFF; PRAGMA busy_timeout=1000; PRAGMA synchronous=FULL; PRAGMA journal_mode=DELETE;');
    if(initialize)transaction(()=>{
      const state=initialState(enrollment,authorityId);
      if(checkpoint)checkpoint.check(checkpointOf(state,verificationKey));
      db.exec('CREATE TABLE state (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL, signature BLOB NOT NULL) STRICT');
      db.prepare('INSERT INTO state VALUES (1,?,?)').run(...encode(state));
    });
    else if(enrollment!==undefined)throw new Error('recovery cannot enroll');
    observedSequence=transaction(()=>load().sequence);
    const methods=lifecycleMethods((action,expected,value)=>{
      const state=transaction(()=>{
        const before=load(), next=advance(before,now,action,expected,value);
        if(next!==before){
          const encoded=encode(next);
          db.prepare('UPDATE state SET payload=?,signature=? WHERE id=1').run(...encoded);
          // Anchor commits first; an interruption before issuer commit fails closed.
          if(checkpoint)checkpoint.advance(checkpointOf(before,verificationKey),checkpointOf(next,verificationKey));
        }
        return next;
      });
      observedSequence=state.sequence;
      return state;
    });
    return Object.freeze({...methods,close(){if(!closed){db.close();closed=true;}}});
  }catch(error){db.close();throw error;}
}
