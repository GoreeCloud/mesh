/** Development-only durable audit for the synthetic network approval gate.
 * Tickets remain memory-only; a restart deliberately invalidates approvals.
 * No MCP apply, production Identity verification, or actual service writes.
 */
import {DatabaseSync} from 'node:sqlite';
import {lstatSync,realpathSync,openSync,closeSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {createHash} from 'node:crypto';
import {createNetworkApprovalFixture} from './network-approval-fixture.mjs';
const OPS=new Set(['netbird.empty-group-preflight','adguard.test-rewrite-preflight']);
const HASH=/^[a-f0-9]{64}$/;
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
