// Fixed public algorithm-reference fixture. No caller metadata or runtime data.
import {readHealthContext, healthSignalAborted} from './exact-health-fixture.mjs';
export const CRYPTO_CONTRACT=Object.freeze({
  capability:'ucli.crypto.classify',source:'GoreeCloud/UCLI-tools',
  sourceRef:'cd55d8788cfee546e94a6dcf4bcfdac3754667d8',
  schema:1,mode:'synthetic-local-only',sourceAdmission:'draft-candidate-only'
});
const privacy=Object.freeze({purpose:'synthetic-crypto-classification-status',data:'status-only',retention:'no-raw-receipt-retention'});
const security=Object.freeze({operation:CRYPTO_CONTRACT.capability,sourceRef:CRYPTO_CONTRACT.sourceRef,mode:'fixed-synthetic-input'});
const own=(obj,key)=>Object.prototype.hasOwnProperty.call(obj,key);
const unavailable=()=>new Error('crypto classification status unavailable');

// Exact fixed Python JSON bytes, including key order and final newline.
// Rejects extra fields, raw inventory, runtime metadata and altered claims.
const expected=JSON.stringify({"schema_version":1,"kind":"offline-reference-classification","live_negotiation_verified":false,"deployment_compliance_assessed":false,"purpose":"key-establishment","recognized":true,"classification":{"purpose":"key-establishment","algorithm":"x25519mlkem768","category":"hybrid-key-establishment","quantum_outlook":"post-quantum-component"}},null,2)+'\n';

export function projectCryptoReceipt(raw){
  if(typeof raw!=='string'||Buffer.byteLength(raw,'utf8')>2048||raw!==expected)
    throw unavailable();
  return 'ok';
}
export function createCryptoFixtureAdapter(options){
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
      if(!ctx||healthSignalAborted(ctx.signal)||capability?.id!==CRYPTO_CONTRACT.capability)return false;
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
        const raw=await transport({tool:CRYPTO_CONTRACT.capability,signal:ctx.signal});
        if(healthSignalAborted(ctx.signal))throw unavailable();
        const state=projectCryptoReceipt(raw),observed_at=clock();
        if(typeof observed_at!=='string'||new Date(observed_at).toISOString()!==observed_at)throw unavailable();
        return {state,observed_at};
      }catch{throw unavailable();}
    }
  });
}
