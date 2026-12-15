// Development-only, fixed synthetic Documentor metadata status projection.
import { readHealthContext, healthSignalAborted } from './exact-health-fixture.mjs';

export const DOCUMENTOR_METADATA_CONTRACT=Object.freeze({
  capability:'documentor.metadata.status',source:'GoreeCloud/UCLI-tools',
  sourceRef:'04200e76a8b652ee4d1cba7dcffb84b89ac58e7d',
  tool:'document_check_metadata',schema:1,mode:'synthetic-local-only',
});
const privacy=Object.freeze({purpose:'synthetic-documentor-metadata-status',data:'aggregate-status-only',retention:'no-raw-receipt-retention'});
const security=Object.freeze({operation:DOCUMENTOR_METADATA_CONTRACT.capability,sourceRef:DOCUMENTOR_METADATA_CONTRACT.sourceRef,mode:'fixed-synthetic-owner-snapshot'});
const unavailable=()=>new Error('Documentor metadata status unavailable');
const own=(obj,key)=>Object.prototype.hasOwnProperty.call(obj,key);
const statuses=new Set(['valid','missing_or_unsupported','duplicate','invalid','ambiguous_tables']);
const scope='structural control-table validation; not proof of historical edit time';

export function projectMetadataReceipt(raw) {
  try {
    if(typeof raw!=='string'||Buffer.byteLength(raw,'utf8')>2048) throw unavailable();
    const x=JSON.parse(raw);
    if(!x||Object.getPrototypeOf(x)!==Object.prototype||x.schema_version!==1||
       !x.fields||Object.getPrototypeOf(x.fields)!==Object.prototype||
       !statuses.has(x.fields.revision)||!(statuses.has(x.fields.timestamp)||x.fields.timestamp==='future')||
       x.scope!==scope) throw unavailable();
    const clean=x.fields.revision==='valid'&&x.fields.timestamp==='valid';
    if(x.ok!==clean||raw!==JSON.stringify({schema_version:1,fields:{revision:x.fields.revision,timestamp:x.fields.timestamp},ok:clean,scope}))
      throw unavailable();
    return clean?'ok':'degraded';
  } catch {throw unavailable();}
}

export function createDocumentorMetadataFixtureAdapter(options) {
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
      if(!ctx||healthSignalAborted(ctx.signal)||capability?.id!==DOCUMENTOR_METADATA_CONTRACT.capability) return false;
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
        // The trusted fixture transport owns a fixed synthetic source and digest.
        // Callers never select paths, digests, history, or operation arguments.
        const raw=await transport({tool:DOCUMENTOR_METADATA_CONTRACT.tool,signal:ctx.signal});
        if(healthSignalAborted(ctx.signal)) throw unavailable();
        const state=projectMetadataReceipt(raw),observed_at=clock();
        if(typeof observed_at!=='string'||new Date(observed_at).toISOString()!==observed_at) throw unavailable();
        return {state,observed_at};
      } catch {throw unavailable();}
    }
  });
}
