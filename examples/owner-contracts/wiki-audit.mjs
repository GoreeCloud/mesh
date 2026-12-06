// Synthetic-only Mesh contract for the bounded UCLI wiki audit.
import { readHealthContext, healthSignalAborted } from './exact-health-fixture.mjs';
export const WIKI_AUDIT_CONTRACT = Object.freeze({
  capability: 'ucli.wiki.audit', source: 'GoreeCloud/UCLI-tools',
  sourceRef: '946a17c74b59bbbfcad3c5f79bfaed4fba67123d',
  schema: 1, mode: 'synthetic-local-only',
});
const privacy = Object.freeze({purpose:'synthetic-wiki-audit-status', data:'aggregate-status-only', retention:'no-raw-receipt-retention'});
const security = Object.freeze({operation:'ucli.wiki.audit', sourceRef:WIKI_AUDIT_CONTRACT.sourceRef, mode:'fixed-owner-snapshot'});
const keys = ['schema_version','ok','status','files_expected','files_verified','missing','changed','invalid','unexpected','links_checked','links_missing','links_invalid','links_skipped'];
const own = (obj,key) => Object.prototype.hasOwnProperty.call(obj,key);
const unavailable=()=>new Error('wiki audit status unavailable');

// Exact UCLI CLI JSON representation. Canonical reconstruction rejects
// duplicate keys, extra fields, malformed values, and alternate encodings.
export function projectWikiReceipt(raw) {
  try {
    if(typeof raw!=='string' || Buffer.byteLength(raw,'utf8')>2048) throw unavailable();
    const x=JSON.parse(raw);
    if(!x || Object.getPrototypeOf(x)!==Object.prototype || Object.keys(x).length!==keys.length ||
       !keys.every(k=>own(x,k)) || x.schema_version!==1 || typeof x.ok!=='boolean' || x.status!=='complete')
      throw unavailable();
    for(const k of keys.slice(3)) {
      const limit=k.startsWith('links_')?8192:k==='unexpected'?512*512:1024;
      if(!Number.isSafeInteger(x[k]) || x[k]<0 || x[k]>limit) throw unavailable();
    }
    if(x.files_expected<1 || x.files_expected>512 || x.files_verified>x.files_expected ||
       x.changed+x.missing+x.files_verified>x.files_expected ||
       x.links_checked+x.links_skipped>8192 || x.links_missing>x.links_checked)
      throw unavailable();
    const clean=x.files_verified===x.files_expected &&
      ['missing','changed','invalid','unexpected','links_missing','links_invalid'].every(k=>x[k]===0);
    if(x.ok!==clean || raw!==JSON.stringify(Object.fromEntries(keys.map(k=>[k,x[k]])),null,2)+'\n')
      throw unavailable();
    return clean?'ok':'degraded';
  } catch { throw unavailable(); }
}

export function createWikiAuditFixtureAdapter(options) {
  const fields=Object.create(null);
  if(!options || Object.getPrototypeOf(options)!==Object.prototype) throw unavailable();
  for(const key of Reflect.ownKeys(options)) {
    const d=Object.getOwnPropertyDescriptor(options,key);
    if(!['transport','permit','privacyPermit','securityPermit','clock'].includes(key)||!d||!own(d,'value')||typeof d.value!=='function') throw unavailable();
    fields[key]=d.value;
  }
  if(!own(fields,'transport')) throw unavailable();
  const {transport,permit=()=>false,privacyPermit=()=>false,securityPermit=()=>false,clock=()=>new Date().toISOString()}=fields;
  return Object.freeze({
    async authorize(actor,capability,context) {
      const ctx=readHealthContext(context);
      if(!ctx || healthSignalAborted(ctx.signal) || capability?.id!==WIKI_AUDIT_CONTRACT.capability) return false;
      try {
        if(await permit(actor,capability,{signal:ctx.signal})!==true || healthSignalAborted(ctx.signal)) return false;
        if(await privacyPermit(actor,privacy,{signal:ctx.signal})!==true || healthSignalAborted(ctx.signal)) return false;
        return await securityPermit(actor,security,{signal:ctx.signal})===true && !healthSignalAborted(ctx.signal);
      } catch {return false;}
    },
    async readStatus(context) {
      const ctx=readHealthContext(context);
      if(!ctx || healthSignalAborted(ctx.signal)) throw unavailable();
      try {
        // Caller never selects the root, manifest, executable or command.
        const raw=await transport({tool:'ucli.wiki.audit',signal:ctx.signal});
        if(healthSignalAborted(ctx.signal)) throw unavailable();
        const state=projectWikiReceipt(raw), observed_at=clock();
        if(typeof observed_at!=='string'||new Date(observed_at).toISOString()!==observed_at) throw unavailable();
        return {state,observed_at};
      } catch {throw unavailable();}
    }
  });
}
