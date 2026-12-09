// Disposable, source-pinned contract qualification only. Never supply real queue data.
import { readHealthContext, healthSignalAborted } from './exact-health-fixture.mjs';
export const CLI_ADM_CONTRACT = Object.freeze({
  source: 'GoreeCloud/UCLI-tools', sourcePath: 'tools/adm', sourceRef: '28aabab40c7cc4ac13fefbc3fa231f1dffbf81c9',
  version: '0.6.3-dev', operation: 'cli-adm.status.read', mode: 'synthetic-owner-local',
});
export const CLI_ADM_PRIVACY_INTENT = Object.freeze({
  purpose: 'synthetic-cli-adm-status-qualification', data: 'disposable-job-status',
  recipient: 'local-mesh-status-projection', retention: 'no-raw-metadata-retention',
});
export const CLI_ADM_SECURITY_INTENT = Object.freeze({
  operation: CLI_ADM_CONTRACT.operation, sourceRef: CLI_ADM_CONTRACT.sourceRef,
  transport: 'owner-local-readonly-stdio',
});
const row = [{id:1,state:'pending',priority:5}];
// Exact reviewed Go wire form, not a permissive parser; duplicate keys, altered
// fields, IDs, trailing responses, or noncanonical shapes all fail closed.
export const API_WIRE = JSON.stringify({jsonrpc:'2.0',id:1,result:row})+'\n';
export const MCP_WIRE = JSON.stringify({jsonrpc:'2.0',id:1,result:{
  _meta:{'io.modelcontextprotocol/serverInfo':{name:'goreecloud-cli-adm',version:'0.6.3-dev'}},
  content:[{text:JSON.stringify(row),type:'text'}],isError:false,resultType:'complete',
}})+'\n';
const unavailable=()=>new Error('CLI-ADM fixture unavailable');
export function createCliAdmStatusFixtureAdapter(options) {
  const fields=Object.create(null);
  if (!options || Object.getPrototypeOf(options)!==Object.prototype) throw unavailable();
  for (const key of Reflect.ownKeys(options)) {
    const d=Object.getOwnPropertyDescriptor(options,key);
    if (!['transport','permit','privacyPermit','securityPermit','clock'].includes(key) ||
        !d || !Object.hasOwn(d,'value') || typeof d.value!=='function') throw unavailable();
    fields[key]=d.value;
  }
  if (!fields.transport) throw unavailable();
  const {transport,permit=()=>false,privacyPermit=()=>false,securityPermit=()=>false,clock=()=>new Date().toISOString()}=fields;
  return Object.freeze({
    async authorize(actor, capability, context) {
      const ctx=readHealthContext(context);
      if (!ctx || healthSignalAborted(ctx.signal)) return false;
      try {
        if (await permit(actor,capability,{signal:ctx.signal})!==true || healthSignalAborted(ctx.signal)) return false;
        if (await privacyPermit(actor,CLI_ADM_PRIVACY_INTENT,{signal:ctx.signal})!==true || healthSignalAborted(ctx.signal)) return false;
        return await securityPermit(actor,CLI_ADM_SECURITY_INTENT,{signal:ctx.signal})===true && !healthSignalAborted(ctx.signal);
      } catch { return false; }
    },
    async readStatus(context) {
      const ctx=readHealthContext(context);
      if (!ctx || healthSignalAborted(ctx.signal)) throw unavailable();
      try {
        // No caller-supplied URL, command, path, job ID, or writable method.
        const api=await transport({profile:'api',signal:ctx.signal});
        if (healthSignalAborted(ctx.signal) || typeof api!=='string' || api!==API_WIRE) throw unavailable();
        const mcp=await transport({profile:'modern-mcp',signal:ctx.signal});
        if (healthSignalAborted(ctx.signal) || typeof mcp!=='string' || mcp!==MCP_WIRE) throw unavailable();
        const observed_at=clock();
        if (typeof observed_at!=='string' || new Date(observed_at).toISOString()!==observed_at) throw unavailable();
        return {state:'ok',observed_at};
      } catch { throw unavailable(); }
    },
  });
}
