// Fixed protected-source UCLI capability summary. No caller arguments or registry exposure.
import {readHealthContext, healthSignalAborted} from './exact-health-fixture.mjs';
export const CAPABILITY_SUMMARY_CONTRACT=Object.freeze({
  capability:'ucli.capability.summary',source:'GoreeCloud/UCLI-tools',
  sourceRef:'95f48dbba218afc160a83461079e69ab0555e83a',
  schema:1,mode:'synthetic-local-only',sourceAdmission:'protected-main'
});
const privacy=Object.freeze({purpose:'synthetic-capability-summary-status',data:'status-only',retention:'no-raw-receipt-retention'});
const security=Object.freeze({operation:CAPABILITY_SUMMARY_CONTRACT.capability,sourceRef:CAPABILITY_SUMMARY_CONTRACT.sourceRef,mode:'fixed-synthetic-input'});
const own=(obj,key)=>Object.prototype.hasOwnProperty.call(obj,key);
const unavailable=()=>new Error('capability summary status unavailable');

// Exact protected-source stdout; status-only projection.
const expected="{\n  \"schema_version\": 1,\n  \"kind\": \"public-static-capability-summary\",\n  \"owner\": \"GoreeCloud/UCLI-tools\",\n  \"ucli_version\": \"0.1.0-alpha.1\",\n  \"registered_descriptors\": 43,\n  \"core_command_leaves\": 41,\n  \"module_entry_points\": 2,\n  \"by_group\": {\n    \"adm\": 1,\n    \"capability\": 6,\n    \"credential\": 1,\n    \"crypto\": 5,\n    \"documentor\": 1,\n    \"file\": 10,\n    \"fleet\": 9,\n    \"network\": 1,\n    \"package\": 1,\n    \"system\": 3,\n    \"text\": 3,\n    \"wiki\": 2\n  },\n  \"by_risk\": {\n    \"explicit-write\": 7,\n    \"local-compute\": 3,\n    \"local-read\": 25,\n    \"module-mixed\": 3,\n    \"public-metadata\": 5\n  },\n  \"by_platform\": {\n    \"linux-amd64\": 9,\n    \"linux-only\": 4,\n    \"module-specific\": 2,\n    \"supported-hosts\": 28\n  },\n  \"by_mesh_state\": {\n    \"development-qualified\": 7,\n    \"required-unqualified\": 36\n  },\n  \"production_authorized_descriptors\": 0,\n  \"remote_execution_allowed_descriptors\": 0,\n  \"installed_state_assessed\": false,\n  \"module_internal_commands_counted\": false,\n  \"release_readiness_assessed\": false\n}\n";
export function projectCapabilitySummaryReceipt(raw){
  if(typeof raw!=='string'||Buffer.byteLength(raw,'utf8')>2048||raw!==expected)
    throw unavailable();
  return 'ok';
}
export function createCapabilitySummaryFixtureAdapter(options){
  const fields=Object.create(null);
  if(!options||Object.getPrototypeOf(options)!==Object.prototype)throw unavailable();
  for(const key of Reflect.ownKeys(options)){
    const d=Object.getOwnPropertyDescriptor(options,key);
    if(!['transport','permit','privacyPermit','securityPermit','clock'].includes(key)||!d||!own(d,'value')||typeof d.value!=='function')throw unavailable();
    fields[key]=d.value;
  }
  if(!own(fields,'transport'))throw unavailable();
  const {transport,permit=()=>false,privacyPermit=()=>false,securityPermit=()=>false,clock=()=>new Date().toISOString()}=fields;
  return Object.freeze({
    async authorize(actor,capability,context){
      const ctx=readHealthContext(context);
      if(!ctx||healthSignalAborted(ctx.signal)||capability?.id!==CAPABILITY_SUMMARY_CONTRACT.capability)return false;
      try{
        if(await permit(actor,capability,{signal:ctx.signal})!==true||healthSignalAborted(ctx.signal))return false;
        if(await privacyPermit(actor,privacy,{signal:ctx.signal})!==true||healthSignalAborted(ctx.signal))return false;
        return await securityPermit(actor,security,{signal:ctx.signal})===true&&!healthSignalAborted(ctx.signal);
      }catch{return false;}
    },
    async readStatus(context){
      const ctx=readHealthContext(context);
      if(!ctx||healthSignalAborted(ctx.signal))throw unavailable();
      try{
        const raw=await transport({tool:CAPABILITY_SUMMARY_CONTRACT.capability,signal:ctx.signal});
        if(healthSignalAborted(ctx.signal))throw unavailable();
        const state=projectCapabilitySummaryReceipt(raw),observed_at=clock();
        if(typeof observed_at!=='string'||new Date(observed_at).toISOString()!==observed_at)throw unavailable();
        return {state,observed_at};
      }catch{throw unavailable();}
    }
  });
}
