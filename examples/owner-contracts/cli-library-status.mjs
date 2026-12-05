// Synthetic owner-contract fixture only. No filesystem, live catalog, commands or network.
import {createHash} from 'node:crypto';
import {readHealthContext, healthSignalAborted} from './exact-health-fixture.mjs';
export const CONTRACT = Object.freeze({operation:'cli-library.status.read', profile:'legacy-stdio-2025-11-25', schemaVersion:2, environment:'synthetic-local-only'});
export const PRIVACY = Object.freeze({purpose:'synthetic-catalog-status-qualification', data:'fictional-command-catalog', retention:'no-raw-response-retention'});
export const SECURITY = Object.freeze({operation:CONTRACT.operation, transport:'injected-offline-status-only'});
// Disposable fictional bytes, NOT the private OpenCloud catalog or its digest.
export const SNAPSHOT = JSON.stringify({schema_version:2, source_sha256:{'GoreeCloud/Synthetic.md':'a'.repeat(64)}, master_sha256:'b'.repeat(64), families:[{reference:'GoreeCloud/Synthetic.md',family:'demo status'}],tasks:[{reference:'GoreeCloud/Synthetic.md',task:'Fictional status'}],exact_examples:[{reference:'GoreeCloud/Synthetic.md',command:'demo status'}],help_observations:[]})+'\n';
export const DIGEST = createHash('sha256').update(SNAPSHOT).digest('hex');
// Python owner fixture uses sorted inner JSON keys and default separators; outer JSON is compact.
const STATUS = '{"counts": {"exact_examples": 1, "families": 1, "help_observations": 0, "source_sha256": 1, "tasks": 1}, "notice": "Pinned offline snapshot; may be stale.", "schema_version": 2, "snapshot_sha256": "'+DIGEST+'"}';
export const WIRE = JSON.stringify({jsonrpc:'2.0',id:4,result:{content:[{type:'text',text:STATUS}],isError:false}})+'\n';
const unavailable=()=>new Error('catalog fixture unavailable');
export function createCliLibraryStatusFixtureAdapter(options) {
  const fields=Object.create(null);
  try {
    if (!options || Object.getPrototypeOf(options)!==Object.prototype) throw unavailable();
    for (const key of Reflect.ownKeys(options)) {
      const d=Object.getOwnPropertyDescriptor(options,key);
      if (!['transport','permit','privacyPermit','securityPermit','clock'].includes(key)||!d||!Object.hasOwn(d,'value')||typeof d.value!=='function') throw unavailable();
      fields[key]=d.value;
    }
  } catch { throw unavailable(); }
  if (!fields.transport) throw unavailable();
  const {transport,permit=()=>false,privacyPermit=()=>false,securityPermit=()=>false,clock=()=>new Date().toISOString()}=fields;
  return Object.freeze({
    async authorize(actor,capability,context) {
      const ctx=readHealthContext(context);
      if (!ctx||healthSignalAborted(ctx.signal)) return false;
      try {
        if (await permit(actor,capability,{signal:ctx.signal})!==true||healthSignalAborted(ctx.signal)) return false;
        if (await privacyPermit(actor,PRIVACY,{signal:ctx.signal})!==true||healthSignalAborted(ctx.signal)) return false;
        return await securityPermit(actor,SECURITY,{signal:ctx.signal})===true&&!healthSignalAborted(ctx.signal);
      } catch {return false;}
    },
    async readStatus(context) {
      const ctx=readHealthContext(context);
      if (!ctx||healthSignalAborted(ctx.signal)) throw unavailable();
      try {
        // Fixed operation, no user-controlled paths, commands, digests or arguments.
        const wire=await transport({profile:CONTRACT.profile,operation:'cli_catalog_status',signal:ctx.signal});
        if (healthSignalAborted(ctx.signal)||typeof wire!=='string'||wire!==WIRE) throw unavailable();
        const observed_at=clock();
        if (typeof observed_at!=='string'||new Date(observed_at).toISOString()!==observed_at) throw unavailable();
        // A fixture response is not a live freshness claim. No count or digest leaves owner.
        return {state:'ok',observed_at};
      } catch {throw unavailable();}
    },
  });
}
