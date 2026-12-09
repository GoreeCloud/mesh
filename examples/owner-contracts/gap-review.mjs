// Fixed synthetic UCLI gap-review receipt. No private records or caller paths.
import {readHealthContext, healthSignalAborted} from './exact-health-fixture.mjs';
export const GAP_REVIEW_CONTRACT=Object.freeze({
  capability:'ucli.capability.review-gaps',source:'GoreeCloud/UCLI-tools',
  sourceRef:'29ed1cd935a24b762be2092d37a79254e921ae23',
  schema:1,mode:'synthetic-local-only',sourceAdmission:'protected-main'
});
const privacy=Object.freeze({purpose:'synthetic-gap-review-status',data:'status-only',retention:'no-raw-receipt-retention'});
const security=Object.freeze({operation:GAP_REVIEW_CONTRACT.capability,sourceRef:GAP_REVIEW_CONTRACT.sourceRef,mode:'fixed-synthetic-input'});
const own=(obj,key)=>Object.prototype.hasOwnProperty.call(obj,key);
const unavailable=()=>new Error('gap review status unavailable');

// Exact expected Python JSON for one fixed, tracked, in-progress fixture.
const expected=JSON.stringify({
  schema_version:1,kind:'local-gap-record-review',ok:true,record_count:1,
  claimed_status_counts:{open:0,'in-progress':1,blocked:0,verified:0},
  findings:[],claims_verified:false,remote_execution_allowed:false,production_authorized:false
},null,2)+'\n';
export function projectGapReviewReceipt(raw){
  if(typeof raw!=='string'||Buffer.byteLength(raw,'utf8')>2048||raw!==expected)
    throw unavailable();
  return 'ok';
}
export function createGapReviewFixtureAdapter(options){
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
      if(!ctx||healthSignalAborted(ctx.signal)||capability?.id!==GAP_REVIEW_CONTRACT.capability)return false;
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
        const raw=await transport({tool:GAP_REVIEW_CONTRACT.capability,signal:ctx.signal});
        if(healthSignalAborted(ctx.signal))throw unavailable();
        const state=projectGapReviewReceipt(raw),observed_at=clock();
        if(typeof observed_at!=='string'||new Date(observed_at).toISOString()!==observed_at)throw unavailable();
        return {state,observed_at};
      }catch{throw unavailable();}
    }
  });
}
