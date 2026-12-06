// Synthetic-only projection of an already produced owner-local context receipt.
// No acquisition invocation, filesystem, network, raw records or real worker grant.
import {readHealthContext, healthSignalAborted} from './exact-health-fixture.mjs';

export const CONTEXT_SOURCE_CONTRACT=Object.freeze({
  capability:'ucli.context.source.status',
  ucliRef:'12c8c6e1fe95d9e94948391148c94120c74277db',
  aiRef:'1b806f739c207ce3122e95539d17f7ca2e5ffeab',
  mode:'synthetic-local-only',schema:1
});
const id=CONTEXT_SOURCE_CONTRACT.capability;
const privacy=Object.freeze({purpose:'synthetic-context-status',data:'status-only',retention:'no-raw-receipt-retention'});
const security=Object.freeze({operation:id,mode:'precomputed-synthetic-receipt',ucliRef:CONTEXT_SOURCE_CONTRACT.ucliRef,aiRef:CONTEXT_SOURCE_CONTRACT.aiRef});
const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
const unavailable=()=>new Error('context status unavailable');
// Exact closed canonical encoding of the successful AI admission summary.
// Refusals, extra keys, duplicates, reordered keys, alternate encodings and
// contradictory authority flags are all unavailable, not healthy.
const clean=JSON.stringify({
  state:'verified-local-snapshot',root_records:6,discovery_records:2,records_verified:8,
  permissions_granted:false,provider_transmission_authorized:false,
  repository_instruction_review_complete:false
})+'\n';

export function projectContextReceipt(raw) {
  if(typeof raw!=='string'||raw.length>512||Buffer.byteLength(raw,'utf8')>512||raw!==clean) throw unavailable();
  return 'ok';
}

export function createContextSourceFixtureAdapter(options) {
  const fields=Object.create(null);
  try {
    if(!options||Object.getPrototypeOf(options)!==Object.prototype) throw unavailable();
    for(const key of Reflect.ownKeys(options)) {
      const d=Object.getOwnPropertyDescriptor(options,key);
      if(!['transport','permit','privacyPermit','securityPermit','clock'].includes(key)||!d||!own(d,'value')||typeof d.value!=='function') throw unavailable();
      fields[key]=d.value;
    }
    if(!own(fields,'transport')) throw unavailable();
  } catch {throw unavailable();}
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
        const state=projectContextReceipt(raw), observed_at=clock();
        if(typeof observed_at!=='string'||new Date(observed_at).toISOString()!==observed_at||healthSignalAborted(ctx.signal)) throw unavailable();
        return {state,observed_at};
      } catch {throw unavailable();}
    }
  });
}
