// Separate trusted checkpoint fixture. It must not be restored with the issuer.
import { DatabaseSync } from 'node:sqlite';
import { openSync, closeSync, lstatSync } from 'node:fs';
import { createHash } from 'node:crypto';

export function checkpointOf(state, verificationKey) {
  return Object.freeze({
    authorityId:state.authorityId,
    keyId:createHash('sha256').update(verificationKey.export({type:'spki',format:'der'})).digest('hex'),
    sequence:state.sequence,
    digest:createHash('sha256').update(JSON.stringify(state),'utf8').digest('hex')
  });
}
const valid = c => c && typeof c.authorityId==='string' && /^[a-z][a-z0-9-]{0,63}$/.test(c.authorityId) &&
  !/[^a-z0-9-]/.test(c.authorityId) && Number.isSafeInteger(c.sequence) && c.sequence>=0 &&
  [c.keyId,c.digest].every(v=>typeof v==='string' && v.length===64 && !/[^0-9a-f]/.test(v));
const equal=(a,b)=>a.authorityId===b.authorityId && a.keyId===b.keyId && a.sequence===b.sequence && a.digest===b.digest;
export function openCheckpoint({path, initialize=false, initial}){
  if(initialize){
    if(!valid(initial)||initial.sequence!==0)throw new Error('invalid initial checkpoint');
    closeSync(openSync(path,'wx',0o600));
  }else if(initial!==undefined)throw new Error('recovery cannot initialize checkpoint');
  const stat=lstatSync(path);
  if(!stat.isFile()||stat.nlink!==1||(stat.mode&0o077)!==0)throw new Error('unsafe checkpoint file');
  const db=new DatabaseSync(path);let closed=false;
  const transaction=fn=>{
    if(closed)throw new Error('checkpoint unavailable');
    db.exec('BEGIN IMMEDIATE');
    try{const v=fn();db.exec('COMMIT');return v;}
    catch(error){try{db.exec('ROLLBACK');}catch{}throw error;}
  };
  const read=()=>{
    const v=db.prepare('SELECT authorityId,keyId,sequence,digest FROM checkpoint WHERE id=1').get();
    if(!valid(v))throw new Error('invalid checkpoint');
    return v;
  };
  const check=expected=>{
    if(!valid(expected)||!equal(read(),expected))throw new Error('checkpoint mismatch');
  };
  try{
    db.exec('PRAGMA trusted_schema=OFF; PRAGMA busy_timeout=1000; PRAGMA synchronous=FULL; PRAGMA journal_mode=DELETE;');
    if(initialize)transaction(()=>{
      db.exec('CREATE TABLE checkpoint (id INTEGER PRIMARY KEY CHECK(id=1), authorityId TEXT NOT NULL,keyId TEXT NOT NULL,sequence INTEGER NOT NULL,digest TEXT NOT NULL) STRICT');
      db.prepare('INSERT INTO checkpoint VALUES(1,?,?,?,?)').run(initial.authorityId,initial.keyId,initial.sequence,initial.digest);
    });
    transaction(read);
    return Object.freeze({
      check(expected){transaction(()=>check(expected));},
      advance(before,next){transaction(()=>{
        check(before);
        if(!valid(next)||next.authorityId!==before.authorityId||next.keyId!==before.keyId||next.sequence!==before.sequence+1)throw new Error('invalid checkpoint transition');
        db.prepare('UPDATE checkpoint SET sequence=?,digest=? WHERE id=1').run(next.sequence,next.digest);
      });},
      close(){if(!closed){db.close();closed=true;}}
    });
  }catch(error){db.close();throw error;}
}
