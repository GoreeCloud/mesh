// Synthetic-only local durable replay state. Separate from worker leases.
// Trusted, quiescent owner-only directory on a local Linux filesystem.
import {DatabaseSync} from 'node:sqlite';
import {openSync,closeSync,lstatSync} from 'node:fs';
import {isAbsolute,join} from 'node:path';
import {randomBytes,createHash} from 'node:crypto';

const AGE=60_000,LIMIT=256,MAX_DB=1024*1024;
const hex32=/^[0-9a-f]{32}$/;
const hex64=/^[0-9a-f]{64}$/;
const schema=[
  'CREATE TABLE state (id INTEGER PRIMARY KEY CHECK(id=1), generation TEXT NOT NULL, key_sha256 TEXT NOT NULL, high_water INTEGER NOT NULL) STRICT',
  'CREATE TABLE consumed (receipt_id TEXT PRIMARY KEY, expires INTEGER NOT NULL) STRICT'
];
const unavailable=()=>new Error('context replay state unavailable');
function pathFor(directory,name='context-replay.sqlite3') {
  if(process.platform!=='linux'||typeof directory!=='string'||!isAbsolute(directory))throw unavailable();
  const s=lstatSync(directory);
  if(!s.isDirectory()||s.uid!==process.getuid()||(s.mode&0o7777)!==0o700)throw unavailable();
  return join(directory,name);
}
function privateFile(path) {
  const s=lstatSync(path);
  if(!s.isFile()||s.uid!==process.getuid()||(s.mode&0o7777)!==0o600||s.nlink!==1||s.size>MAX_DB)throw unavailable();
  return s;
}
function journalSafe(path) {
  // A crash may leave a rollback journal. SQLite may recover it, but do
  // not open an unsafe sidecar. WAL is not part of this fixture.
  for(const suffix of ['-journal','-wal','-shm']) {
    try {
      privateFile(path+suffix);
      if(suffix!=='-journal')throw unavailable();
    } catch(e) {
      if(e?.code!=='ENOENT')throw e;
    }
  }
}
function openExisting(path) {
  const before=privateFile(path);
  journalSafe(path);
  const db=new DatabaseSync(path,{timeout:25,allowExtension:false,enableDoubleQuotedStringLiterals:false});
  try {
    const after=privateFile(path);
    if(before.dev!==after.dev||before.ino!==after.ino)throw unavailable();
    db.exec('PRAGMA busy_timeout=25; PRAGMA trusted_schema=OFF; PRAGMA synchronous=FULL;');
    if(db.prepare('PRAGMA journal_mode').get().journal_mode!=='delete')throw unavailable();
    const pages=db.prepare('PRAGMA page_count').get().page_count;
    const pageSize=db.prepare('PRAGMA page_size').get().page_size;
    if(pages*pageSize>MAX_DB)throw unavailable();
    db.exec('PRAGMA max_page_count=256');
    return db;
  } catch(e){db.close();throw e;}
}
function transaction(path,fn) {
  let db;
  try {
    db=openExisting(path);
    db.exec('BEGIN IMMEDIATE');
    try {
      const result=fn(db);
      db.exec('COMMIT');
      return result;
    } catch(e){try{db.exec('ROLLBACK');}catch{}throw e;}
  } catch{throw unavailable();}
  finally {if(db)db.close();}
}
function validate(db,generation,keySha256) {
  const objects=db.prepare("SELECT name,sql FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%' ORDER BY name").all();
  if(objects.length!==2||objects[0].name!=='consumed'||objects[0].sql!==schema[1]||objects[1].name!=='state'||objects[1].sql!==schema[0])throw unavailable();
  const state=db.prepare('SELECT id,generation,key_sha256,high_water FROM state').all();
  if(state.length!==1||state[0].id!==1||state[0].generation!==generation||state[0].key_sha256!==keySha256||
     !Number.isSafeInteger(state[0].high_water)||state[0].high_water<0)throw unavailable();
  const rows=db.prepare('SELECT receipt_id,expires FROM consumed LIMIT 257').all();
  if(rows.length>LIMIT||rows.some(r=>typeof r.receipt_id!=='string'||!hex32.test(r.receipt_id)||!Number.isSafeInteger(r.expires)||r.expires<0||r.expires>state[0].high_water+AGE))throw unavailable();
  return state[0].high_water;
}

// Separate explicit provisioning. Never auto-create on verification, never
// reset a lost ledger. An interrupted initialization remains refused.
export function initializeReplayLedger(directory,keySha256) {
  try {
    if(typeof keySha256!=='string'||!hex64.test(keySha256))throw unavailable();
    const path=pathFor(directory);
    // Refuse all leftover sidecars before exclusive initialization.
    for(const s of ['-journal','-wal','-shm']) {
      try {lstatSync(path+s);throw unavailable();}catch(e){if(e?.code!=='ENOENT')throw e;}
    }
    const fd=openSync(path,'wx',0o600);closeSync(fd);
    const generation=randomBytes(16).toString('hex');
    transaction(path,db=>{
      for(const sql of schema)db.exec(sql);
      db.prepare('INSERT INTO state VALUES(1,?,?,0)').run(generation,keySha256);
      validate(db,generation,keySha256);
    });
    // Persist directory entry too. Owner must preserve generation separately.
    const dirFd=openSync(directory,'r');
    try { // fsync is supplied by the standard filesystem implementation.
      syncDirectory(dirFd);
    } finally {closeSync(dirFd);}
    return generation;
  } catch{throw unavailable();}
}
import {fsyncSync as syncDirectory} from 'node:fs';

const anchorSchema='CREATE TABLE checkpoint (id INTEGER PRIMARY KEY CHECK(id=1), anchor_generation TEXT NOT NULL, ledger_generation TEXT NOT NULL, key_sha256 TEXT NOT NULL, digest TEXT NOT NULL, sequence INTEGER NOT NULL) STRICT';
function digestState(db,generation,keySha256) {
  const high=validate(db,generation,keySha256);
  const rows=db.prepare('SELECT receipt_id,expires FROM consumed ORDER BY receipt_id').all();
  return createHash('sha256').update(JSON.stringify(['goreecloud.synthetic.replay-checkpoint.v1',generation,keySha256,high,rows.map(r=>[r.receipt_id,r.expires])])).digest('hex');
}
function separate(directory,anchorDirectory) {
  const a=lstatSync(directory),b=lstatSync(anchorDirectory);
  if(a.dev===b.dev&&a.ino===b.ino)throw unavailable();
}
function checkpoint(db,generation,keySha256,anchorGeneration) {
  const objects=db.prepare("SELECT name,sql FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'").all();
  if(objects.length!==1||objects[0].name!=='checkpoint'||objects[0].sql!==anchorSchema)throw unavailable();
  const rows=db.prepare('SELECT * FROM checkpoint').all(),r=rows[0];
  if(rows.length!==1||r.id!==1||r.anchor_generation!==anchorGeneration||r.ledger_generation!==generation||r.key_sha256!==keySha256||!hex64.test(r.digest)||!Number.isSafeInteger(r.sequence)||r.sequence<0)throw unavailable();
  return r;
}

// Explicit bootstrap only on a pristine ledger. No replacement/repair API.
// Separate directory models an independent authority but shares the host's
// trust domain. Never claim protection if both stores can be rolled back.
export function initializeReplayAnchor(directory,generation,keySha256,anchorDirectory) {
  try {
    if(typeof generation!=='string'||!hex32.test(generation)||typeof keySha256!=='string'||!hex64.test(keySha256))throw unavailable();
    const path=pathFor(directory),anchorPath=pathFor(anchorDirectory,'context-anchor.sqlite3');
    separate(directory,anchorDirectory);
    const anchorGeneration=randomBytes(16).toString('hex');
    transaction(path,db=>{
      if(validate(db,generation,keySha256)!==0||db.prepare('SELECT COUNT(*) AS n FROM consumed').get().n!==0)throw unavailable();
      for(const suffix of ['-journal','-wal','-shm']) {
        try{lstatSync(anchorPath+suffix);throw unavailable();}catch(e){if(e?.code!=='ENOENT')throw e;}
      }
      const fd=openSync(anchorPath,'wx',0o600);closeSync(fd);
      transaction(anchorPath,ad=>{
        ad.exec(anchorSchema);
        ad.prepare('INSERT INTO checkpoint VALUES(1,?,?,?,?,0)').run(anchorGeneration,generation,keySha256,digestState(db,generation,keySha256));
        checkpoint(ad,generation,keySha256,anchorGeneration);
      });
      const dirFd=openSync(anchorDirectory,'r');try{syncDirectory(dirFd);}finally{closeSync(dirFd);}
    });
    return anchorGeneration;
  }catch{throw unavailable();}
}
function openLedger(directory,generation,keySha256,anchorDirectory,anchorGeneration,anchored) {
  let path,anchorPath;
  const checkedAnchor=(db,advance)=>{
    if(pathFor(anchorDirectory,'context-anchor.sqlite3')!==anchorPath)throw unavailable();
    separate(directory,anchorDirectory);
    return transaction(anchorPath,ad=>{
      const prior=checkpoint(ad,generation,keySha256,anchorGeneration);
      const before=digestState(db,generation,keySha256);
      if(prior.digest!==before)throw unavailable();
      if(!advance)return;
      const result=advance();
      const after=digestState(db,generation,keySha256);
      if(after!==before) {
        if(prior.sequence>=Number.MAX_SAFE_INTEGER)throw unavailable();
        const changed=ad.prepare('UPDATE checkpoint SET digest=?,sequence=? WHERE id=1 AND digest=? AND sequence=?').run(after,prior.sequence+1,before,prior.sequence);
        if(changed.changes!==1)throw unavailable();
      }
      // Anchor commits first. If the outer ledger commit fails, the
      // mismatch blocks future admission; never roll the anchor back.
      return result;
    });
  };
  try {
    if(typeof generation!=='string'||!hex32.test(generation)||typeof keySha256!=='string'||!hex64.test(keySha256))throw unavailable();
    path=pathFor(directory);
    if(anchored) {
      if(typeof anchorGeneration!=='string'||!hex32.test(anchorGeneration))throw unavailable();
      anchorPath=pathFor(anchorDirectory,'context-anchor.sqlite3');separate(directory,anchorDirectory);
    }
    transaction(path,db=>{
      validate(db,generation,keySha256);
      if(anchored)checkedAnchor(db);
    });
  } catch{throw unavailable();}
  return Object.freeze({
    consume(id,completed,current) {
      if(typeof id!=='string'||!hex32.test(id)||!Number.isSafeInteger(completed)||!Number.isSafeInteger(current)||
         completed<0||current<0||completed>Number.MAX_SAFE_INTEGER-AGE||current>Number.MAX_SAFE_INTEGER-AGE)throw unavailable();
      try {
        if(pathFor(directory)!==path)throw unavailable();
        return transaction(path,db=>{
          const advance=()=>{
            const high=validate(db,generation,keySha256);
            if(current<high)return false;
            db.prepare('UPDATE state SET high_water=? WHERE id=1').run(current);
            if(completed>current||current-completed>=AGE)return false;
            db.prepare('DELETE FROM consumed WHERE expires<=?').run(current);
            if(db.prepare('SELECT 1 FROM consumed WHERE receipt_id=?').get(id))return false;
            if(db.prepare('SELECT COUNT(*) AS count FROM consumed').get().count>=LIMIT)return false;
            db.prepare('INSERT INTO consumed VALUES(?,?)').run(id,completed+AGE);
            return true;
          };
          return anchored?checkedAnchor(db,advance):advance();
        });
      }catch{throw unavailable();}
    }
  });
}
export function openReplayLedger(directory,generation,keySha256) {
  return openLedger(directory,generation,keySha256,undefined,undefined,false);
}
export function openAnchoredReplayLedger(directory,generation,keySha256,anchorDirectory,anchorGeneration) {
  return openLedger(directory,generation,keySha256,anchorDirectory,anchorGeneration,true);
}


// Recovery-only verification against externally retained exact state. Never
// derive expectedDigest or expectedSequence from a restored candidate.
// Read-only SQLite handles, no journal recovery, no pin adoption or writes.
// Caller must independently quiesce both stores for this offline rehearsal.
function recoveryRead(path,fn) {
  let db;
  try {
    const before=privateFile(path);
    for(const suffix of ['-journal','-wal','-shm']) {
      try {lstatSync(path+suffix);throw unavailable();}catch(e){if(e?.code!=='ENOENT')throw e;}
    }
    db=new DatabaseSync(path,{readOnly:true,timeout:25,allowExtension:false,enableDoubleQuotedStringLiterals:false});
    const after=privateFile(path);
    if(before.dev!==after.dev||before.ino!==after.ino)throw unavailable();
    db.exec('PRAGMA query_only=ON; PRAGMA trusted_schema=OFF; PRAGMA busy_timeout=25; BEGIN;');
    if(db.prepare('PRAGMA journal_mode').get().journal_mode!=='delete')throw unavailable();
    if(db.prepare('PRAGMA page_count').get().page_count*db.prepare('PRAGMA page_size').get().page_size>MAX_DB)throw unavailable();
    const result=fn(db);
    db.exec('COMMIT');
    const final=privateFile(path);
    if(before.dev!==final.dev||before.ino!==final.ino||before.size!==final.size||before.mtimeMs!==final.mtimeMs||before.ctimeMs!==final.ctimeMs)throw unavailable();
    return result;
  } catch{throw unavailable();}
  finally {if(db)db.close();}
}

export function verifyPinnedReplayRecovery(directory,generation,keySha256,anchorDirectory,anchorGeneration,expectedSequence,expectedDigest) {
  try {
    if(typeof generation!=='string'||!hex32.test(generation)||typeof keySha256!=='string'||!hex64.test(keySha256)||
       typeof anchorGeneration!=='string'||!hex32.test(anchorGeneration)||!Number.isSafeInteger(expectedSequence)||expectedSequence<0||
       typeof expectedDigest!=='string'||!hex64.test(expectedDigest))throw unavailable();
    const path=pathFor(directory),anchorPath=pathFor(anchorDirectory,'context-anchor.sqlite3');
    separate(directory,anchorDirectory);
    return recoveryRead(path,db=>recoveryRead(anchorPath,ad=>{
      const r=checkpoint(ad,generation,keySha256,anchorGeneration);
      if(r.sequence!==expectedSequence||r.digest!==expectedDigest||digestState(db,generation,keySha256)!==expectedDigest)throw unavailable();
      return true; // Evidence only. No restore, runtime admission or authorization.
    }));
  }catch{throw unavailable();}
}
