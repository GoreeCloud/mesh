// Fixed synthetic UCLI credential-label status. No caller metadata or secret input.
import {readHealthContext, healthSignalAborted} from './exact-health-fixture.mjs';
export const CREDENTIAL_CONTRACT=Object.freeze({
  capability:'ucli.credential.name',source:'GoreeCloud/UCLI-tools',
  sourceRef:'fbdda7e3aa327ee22d3808cee482cd6f264a466e',
  schema:1,mode:'synthetic-local-only',sourceAdmission:'draft-candidate'
});
const privacy=Object.freeze({purpose:'synthetic-credential-name-status',data:'status-only',retention:'no-raw-receipt-retention'});
const security=Object.freeze({operation:CREDENTIAL_CONTRACT.capability,sourceRef:CREDENTIAL_CONTRACT.sourceRef,mode:'fixed-synthetic-input'});
const own=(obj,key)=>Object.prototype.hasOwnProperty.call(obj,key);
const unavailable=()=>new Error('credential naming status unavailable');

// Exact output of the fixed Python UCLI command, including ensure_ascii encoding.
// Byte-for-byte equality rejects duplicate keys, extra keys, real labels and altered guidance.
const expected=JSON.stringify({
  schema_version:1,recommended_entry_name:'Example Service — API Token — Read Only',
  purpose_code:'api-token',independent_recovery_review_required:false,
  guidance:[
    'Use an existing verified entry when updating a credential.',
    'Enter secret values privately in an approved vault or protected interface.',
    'Keep vault-unlock and disaster-recovery credentials independently accessible.',
    'This validates label shape only, not whether input is sensitive.'
  ],
  vault_accessed:false,credential_created:false
},null,2).replace(/—/g,'\\u2014')+'\n';

export function projectCredentialReceipt(raw){
  if(typeof raw!=='string'||Buffer.byteLength(raw,'utf8')>2048||raw!==expected)
    throw unavailable();
  return 'ok';
}
export function createCredentialFixtureAdapter(options){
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
      if(!ctx||healthSignalAborted(ctx.signal)||capability?.id!==CREDENTIAL_CONTRACT.capability)return false;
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
        // The trusted fixture transport owns the fixed synthetic inputs, never the caller.
        const raw=await transport({tool:CREDENTIAL_CONTRACT.capability,signal:ctx.signal});
        if(healthSignalAborted(ctx.signal))throw unavailable();
        const state=projectCredentialReceipt(raw),observed_at=clock();
        if(typeof observed_at!=='string'||new Date(observed_at).toISOString()!==observed_at)throw unavailable();
        return {state,observed_at};
      }catch{throw unavailable();}
    }
  });
}
