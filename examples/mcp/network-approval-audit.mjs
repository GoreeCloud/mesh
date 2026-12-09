/** Development-only durable audit for the synthetic network approval gate.
 * Tickets remain memory-only; a restart deliberately invalidates approvals.
 * No MCP apply, production Identity verification, or actual service writes.
 */
import {DatabaseSync} from 'node:sqlite';
import {lstatSync,realpathSync,openSync,closeSync,writeFileSync,readFileSync,fsyncSync,readdirSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {createHash} from 'node:crypto';
import {createNetworkApprovalFixture} from './network-approval-fixture.mjs';
const OPS=new Set(['netbird.empty-group-preflight','adguard.test-rewrite-preflight']);
const HASH=/^[a-f0-9]{64}$/;
const EVENTS=['issued','issue_denied','claimed','claim_denied','revoked','revoke_denied'];
const ARCHIVE='network-approval-audit.v1.json',DB='network-approval-audit.sqlite',MAX_ARCHIVE=2*1024*1024;
function digest(bytes){return createHash('sha256').update(bytes).digest('hex');}
function privateDir(directory){
 if(typeof directory!=='string'||typeof process.getuid!=='function'||process.getuid()===0)throw new Error('invalid audit directory');
 const dir=resolve(directory),d=lstatSync(dir);
 if(!d.isDirectory()||d.uid!==process.getuid()||(d.mode&0o777)!==0o700||realpathSync(dir)!==dir)throw new Error('unsafe audit directory');
 return dir;
}
function validRows(rows){
 if(!Array.isArray(rows)||rows.length>4096)throw new Error('invalid archive size');
 for(let i=0;i<rows.length;i++){
  const r=rows[i];
  if(!r||Object.keys(r).sort().join(',')!=='correlation,event,operation,sequence,time_utc'||r.sequence!==i+1||typeof r.time_utc!=='string'||new Date(r.time_utc).toISOString()!==r.time_utc||!EVENTS.includes(r.event)||!(OPS.has(r.operation)||r.operation==='unknown')||!(r.correlation===null||typeof r.correlation==='string'&&HASH.test(r.correlation)))throw new Error('invalid archive event');
 }
 return rows;
}
function archiveBytes(rows){return Buffer.from(JSON.stringify({version:1,records:validRows(rows)})+'\n','utf8');}
function syncDir(dir){const fd=openSync(dir,'r');try{fsyncSync(fd);}finally{closeSync(fd);}}

const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
function operation(p){
 try{const d=Object.getOwnPropertyDescriptor(p,'operation');return d&&own(d,'value')&&OPS.has(d.value)?d.value:'unknown';}catch{return 'unknown';}
}
function correlation(ticket){return typeof ticket==='string'&&HASH.test(ticket)?createHash('sha256').update(ticket).digest('hex'):null;}
function privateFile(p,uid){
 const s=lstatSync(p);
 if(!s.isFile()||s.uid!==uid||(s.mode&0o777)!==0o600||s.nlink!==1||realpathSync(p)!==p)throw new Error('unsafe audit file');
}
/** Trusted owner supplies an existing private directory, not a caller path.
 * Single-host fixture; audit is not tamper-proof against the OS owner.
 * Bounded retention requires reviewed export/rotation before capacity.
 */
export function openNetworkAudit(directory,{capacity=4096}={}){
 if(typeof directory!=='string'||!Number.isSafeInteger(capacity)||capacity<1||capacity>4096||typeof process.getuid!=='function'||process.getuid()===0)throw new Error('invalid audit configuration');
 const dir=resolve(directory),uid=process.getuid(),d=lstatSync(dir);
 if(!d.isDirectory()||d.uid!==uid||(d.mode&0o777)!==0o700||realpathSync(dir)!==dir)throw new Error('unsafe audit directory');
 const file=join(dir,'network-approval-audit.sqlite');
 try{const fd=openSync(file,'wx',0o600);closeSync(fd);}catch(e){if(e.code!=='EEXIST')throw e;}
 privateFile(file,uid);
 const db=new DatabaseSync(file,{timeout:1000});
 try{
  db.exec('PRAGMA journal_mode=DELETE; PRAGMA synchronous=FULL; PRAGMA trusted_schema=OFF;');
  db.exec("CREATE TABLE IF NOT EXISTS audit (sequence INTEGER PRIMARY KEY, time_utc TEXT NOT NULL, event TEXT NOT NULL CHECK(event IN ('issued','issue_denied','claimed','claim_denied','revoked','revoke_denied')), operation TEXT NOT NULL CHECK(operation IN ('netbird.empty-group-preflight','adguard.test-rewrite-preflight','unknown')), correlation TEXT CHECK(correlation IS NULL OR length(correlation)=64)) STRICT;");
  const integrity=db.prepare('PRAGMA quick_check').all();
  if(integrity.length!==1||Object.values(integrity[0])[0]!=='ok')throw new Error('audit integrity unavailable');
  const count=db.prepare('SELECT COUNT(*) AS n FROM audit');
  const insert=db.prepare('INSERT INTO audit(time_utc,event,operation,correlation) VALUES (?,?,?,?)');
  return Object.freeze({
   append(event,op,corr){
    if(!['issued','issue_denied','claimed','claim_denied','revoked','revoke_denied'].includes(event)||!(OPS.has(op)||op==='unknown')||!(corr===null||typeof corr==='string'&&HASH.test(corr)))throw new Error('invalid audit event');
    db.exec('BEGIN IMMEDIATE');
    try{
     if(count.get().n>=capacity)throw new Error('audit capacity exhausted');
     insert.run(new Date().toISOString(),event,op,corr);db.exec('COMMIT');
     return true;
    }catch(e){try{db.exec('ROLLBACK');}catch{}throw e;}
   },
   exportArchive(directory){
    const dir=privateDir(directory),p=join(dir,ARCHIVE);
    // Snapshot of one SQL statement; no deletion/rotation of live records.
    const rows=db.prepare('SELECT sequence,time_utc,event,operation,correlation FROM audit ORDER BY sequence LIMIT 4097').all();
    const bytes=archiveBytes(rows);
    if(bytes.length>MAX_ARCHIVE)throw new Error('archive too large');
    const fd=openSync(p,'wx',0o600);
    try{writeFileSync(fd,bytes);fsyncSync(fd);}finally{closeSync(fd);}
    syncDir(dir);
    return Object.freeze({records:rows.length,sha256:digest(bytes),version:1});
   },
   count:()=>count.get().n,
   close:()=>db.close()
  });
 }catch(e){db.close();throw e;}
}
/** Calls existing admission gate; no new authority. If logging fails,
 * issue revokes the hidden grant; claim consumes the ticket and denies.
 * Raw tickets, actor, tenant, target and payload never enter the journal.
 */
export function createAuditedNetworkApproval({gateOptions,audit}){
 if(!audit||typeof audit.append!=='function')throw new TypeError('audit required');
 const gate=createNetworkApprovalFixture(gateOptions);
 const deny=()=>Object.freeze({admitted:false,execution_available:false});
 const record=(event,op,ticket)=>audit.append(event,op,correlation(ticket))===true;
 return Object.freeze({
  issue(input){
   const a=gate.issue(input);
   try{if(!record(a?'issued':'issue_denied',operation(input),a?.ticket))throw new Error('audit unavailable');return a;}
   catch{if(a)gate.revoke(a.ticket);return null;}
  },
  claim(ticket,input){
   const r=gate.claim(ticket,input);
   try{if(!record(r.admitted?'claimed':'claim_denied',operation(input),ticket))return deny();return r;}catch{return deny();}
  },
  revoke(ticket){
   const r=gate.revoke(ticket);
   try{return record(r?'revoked':'revoke_denied','unknown',ticket)&&r;}catch{return false;}
  }
 });
}

/** Restore only into a new, empty, private directory using an independently
 * trusted expected digest. No ticket reconstruction and no live DB overwrite.
 * This checksum detects accidental damage, not an adversary who controls both
 * the archive and its expected digest.
 */
export function restoreNetworkAudit(sourceDirectory,destinationDirectory,expectedSha256){
 if(typeof expectedSha256!=='string'||!HASH.test(expectedSha256))throw new Error('expected digest required');
 const src=privateDir(sourceDirectory),dest=privateDir(destinationDirectory);
 if(src===dest||readdirSync(dest).length!==0)throw new Error('fresh destination required');
 const archive=join(src,ARCHIVE);privateFile(archive,process.getuid());
 const st=lstatSync(archive);if(st.size>MAX_ARCHIVE)throw new Error('oversized archive');
 const bytes=readFileSync(archive);
 if(bytes.length>MAX_ARCHIVE||digest(bytes)!==expectedSha256)throw new Error('archive digest mismatch');
 const body=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes));
 if(!body||Object.keys(body).sort().join(',')!=='records,version'||body.version!==1)throw new Error('invalid archive version');
 const rows=validRows(body.records);
 if(!archiveBytes(rows).equals(bytes))throw new Error('noncanonical archive');
 // Reserve destination exclusively before using the existing schema initializer.
 const file=join(dest,DB),fd=openSync(file,'wx',0o600);closeSync(fd);
 let db;
 try{
  const initial=openNetworkAudit(dest);initial.close();
  db=new DatabaseSync(file,{timeout:1000});
  db.exec('PRAGMA synchronous=FULL; PRAGMA trusted_schema=OFF; BEGIN IMMEDIATE;');
  if(db.prepare('SELECT COUNT(*) AS n FROM audit').get().n!==0)throw new Error('destination changed');
  const insert=db.prepare('INSERT INTO audit(sequence,time_utc,event,operation,correlation) VALUES (?,?,?,?,?)');
  for(const r of rows)insert.run(r.sequence,r.time_utc,r.event,r.operation,r.correlation);
  const restored=db.prepare('SELECT sequence,time_utc,event,operation,correlation FROM audit ORDER BY sequence LIMIT 4097').all();
  if(!archiveBytes(restored).equals(bytes))throw new Error('restore verification failed');
  db.exec('COMMIT');db.close();db=undefined;syncDir(dest);
  return Object.freeze({records:rows.length,sha256:expectedSha256,restored:true,approvals_restored:false});
 }catch(e){
  if(db){try{db.exec('ROLLBACK');}catch{}db.close();}
  // Preserve failed restore for investigation; never automatically replace it.
  throw new Error('restore failed; inspect isolated destination');
 }
}
