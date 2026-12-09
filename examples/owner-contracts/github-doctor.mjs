// Synthetic-only GitHub doctor projection. Never invoke an authentication probe.
import {readHealthContext,healthSignalAborted} from './exact-health-fixture.mjs';
export const GITHUB_DOCTOR_CONTRACT=Object.freeze({
  capability:'ucli.github.doctor',source:'GoreeCloud/UCLI-tools',
  sourceRef:'898591ce58910ce646b5dec6c0a15653e30ed470',
  sourceBlob:'5d46d018c7c5ad11110ab378b1dcac5f7bb9bc9d',
  schema:1,mode:'synthetic-local-only',production_authorized:false
});
const unavailable=()=>new Error('GitHub doctor fixture unavailable');
const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
export function projectGithubDoctorReceipt(raw) {
  try {
    if(typeof raw!=='string'||Buffer.byteLength(raw,'utf8')>512) throw unavailable();
    const x=JSON.parse(raw);
    if(!x||Object.getPrototypeOf(x)!==Object.prototype||
      Reflect.ownKeys(x).length!==6||x.schema_version!==1||
      typeof x.github_cli_ready!=='boolean'||
      x.vault_adapter_qualified!==false||x.remote_execution_allowed!==false||
      x.persistent_authentication!==false||x.credential_accessed!==false) throw unavailable();
    const canonical={schema_version:1,github_cli_ready:x.github_cli_ready,
      vault_adapter_qualified:false,remote_execution_allowed:false,
      persistent_authentication:false,credential_accessed:false};
    // Exact Python CLI JSON shape/order prevents duplicate or hidden fields.
    if(raw!==JSON.stringify(canonical,null,2)+'\n')throw unavailable();
    return x.github_cli_ready?'ok':'degraded';
  }catch{throw unavailable();}
}
export function createGithubDoctorFixtureAdapter(options) {
  const fields=Object.create(null);
  if(!options||Object.getPrototypeOf(options)!==Object.prototype) throw unavailable();
  for(const key of Reflect.ownKeys(options)) {
    const d=Object.getOwnPropertyDescriptor(options,key);
    if(!['transport','permit','privacyPermit','securityPermit','clock'].includes(key)||!d||!own(d,'value')||typeof d.value!=='function') throw unavailable();
    fields[key]=d.value;
  }
  if(!own(fields,'transport')) throw unavailable();
  const {transport,permit=()=>false,privacyPermit=()=>false,securityPermit=()=>false,clock=()=>new Date().toISOString()}=fields;
  const privacy=Object.freeze({purpose:'synthetic-github-doctor-metadata',data:'aggregate-status-only',retention:'no-raw-receipt-retention'});
  const security=Object.freeze({operation:'ucli.github.doctor',sourceRef:GITHUB_DOCTOR_CONTRACT.sourceRef,mode:'fixed-synthetic-executable-metadata'});
  return Object.freeze({
    async authorize(actor,capability,context) {
      const ctx=readHealthContext(context);
      if(!ctx||healthSignalAborted(ctx.signal)||capability?.id!==GITHUB_DOCTOR_CONTRACT.capability)return false;
      try {
        if(await permit(actor,capability,{signal:ctx.signal})!==true||healthSignalAborted(ctx.signal))return false;
        if(await privacyPermit(actor,privacy,{signal:ctx.signal})!==true||healthSignalAborted(ctx.signal))return false;
        return await securityPermit(actor,security,{signal:ctx.signal})===true&&!healthSignalAborted(ctx.signal);
      } catch{return false;}
    },
    async readStatus(context) {
      const ctx=readHealthContext(context);
      if(!ctx||healthSignalAborted(ctx.signal))throw unavailable();
      try {
        const raw=await transport({tool:'ucli.github.doctor',signal:ctx.signal});
        if(healthSignalAborted(ctx.signal))throw unavailable();
        const state=projectGithubDoctorReceipt(raw),observed_at=clock();
        if(typeof observed_at!=='string'||new Date(observed_at).toISOString()!==observed_at)throw unavailable();
        return {state,observed_at};
      }catch{throw unavailable();}
    }
  });
}
