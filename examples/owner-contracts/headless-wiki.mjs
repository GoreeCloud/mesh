// Synthetic-only status contract for the distinct headless UCLI capability.
import {readHealthContext, healthSignalAborted} from './exact-health-fixture.mjs';
export const HEADLESS_WIKI_CONTRACT=Object.freeze({capability:'ucli.wiki.audit-opencloud',source:'GoreeCloud/UCLI-tools',sourceRef:'5f85a68c1c5bf0aab7b08267c9b90f65cb428213',schema:1,mode:'synthetic-local-only'});
const id=HEADLESS_WIKI_CONTRACT.capability;
const privacy=Object.freeze({purpose:'synthetic-headless-wiki-status',data:'status-only',retention:'no-raw-receipt-retention'});
const security=Object.freeze({operation:id,sourceRef:HEADLESS_WIKI_CONTRACT.sourceRef,mode:'fixed-synthetic-owner-config'});
const keys=['schema_version','ok','status','files_expected','files_verified','changed','missing','unexpected','links_checked','links_missing','links_invalid','links_skipped','inventories_verified','inventories_changed','snapshot_atomic'];
const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
const unavailable=()=>new Error('headless wiki status unavailable');

export function projectHeadlessWikiReceipt(raw) {
  try {
    if(typeof raw!=='string'||Buffer.byteLength(raw,'utf8')>2048) throw unavailable();
    const x=JSON.parse(raw);
    if(!x||Object.getPrototypeOf(x)!==Object.prototype||Object.keys(x).length!==keys.length||!keys.every(k=>own(x,k))||
       x.schema_version!==1||x.status!=='complete'||typeof x.ok!=='boolean'||x.snapshot_atomic!==false) throw unavailable();
    for(const k of keys.slice(3,-1)) {
      const max=k.startsWith('links_')?8192:k==='unexpected'?512*513:k.startsWith('inventories_')?513:512;
      if(!Number.isSafeInteger(x[k])||x[k]<0||x[k]>max) throw unavailable();
    }
    if(x.files_expected<1||x.files_verified+x.changed+x.missing!==x.files_expected||
       x.links_missing>x.links_checked||x.links_checked+x.links_skipped+x.links_invalid>8192||
       x.inventories_verified+x.inventories_changed>x.files_expected+1) throw unavailable();
    const clean=x.files_verified===x.files_expected&&x.inventories_verified>=2&&
      ['changed','missing','unexpected','links_missing','links_invalid','inventories_changed'].every(k=>x[k]===0);
    if(x.ok!==clean||raw!==JSON.stringify(Object.fromEntries(keys.map(k=>[k,x[k]])),null,2)+'\n') throw unavailable();
    return clean?'ok':'degraded';
  } catch {throw unavailable();}
}

export function createHeadlessWikiFixtureAdapter(options) {
  const fields=Object.create(null);
  if(!options||Object.getPrototypeOf(options)!==Object.prototype) throw unavailable();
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
      if(!ctx||healthSignalAborted(ctx.signal)||capability?.id!==id) return false;
      try {
        if(await permit(actor,capability,{signal:ctx.signal})!==true||healthSignalAborted(ctx.signal)) return false;
        if(await privacyPermit(actor,privacy,{signal:ctx.signal})!==true||healthSignalAborted(ctx.signal)) return false;
        return await securityPermit(actor,security,{signal:ctx.signal})===true&&!healthSignalAborted(ctx.signal);
      } catch {return false;}
    },
    async readStatus(context) {
      const ctx=readHealthContext(context);
      if(!ctx||healthSignalAborted(ctx.signal)) throw unavailable();
      try {
        const raw=await transport({tool:id,signal:ctx.signal});
        if(healthSignalAborted(ctx.signal)) throw unavailable();
        const state=projectHeadlessWikiReceipt(raw), observed_at=clock();
        if(typeof observed_at!=='string'||new Date(observed_at).toISOString()!==observed_at) throw unavailable();
        return {state,observed_at};
      } catch {throw unavailable();}
    }
  });
}
