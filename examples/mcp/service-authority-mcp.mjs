/** Synthetic service authority status contract, no live transport or credentials. */
import {CapabilityRegistry} from './capability-registry.mjs';
import {createMcpFixture} from './mcp-dispatcher.mjs';

export const SERVICE_AUTHORITIES=Object.freeze([
 'opencloud','paperless','docmost','mitra','stirling','plane','vikunja','netbird','adguard','kopia','radicale','authentik','ntfy','searxng','vaultwarden'
]);
const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
function snapshot(input, allowed, required=allowed) {
 try {
  if(!input||typeof input!=='object'||Array.isArray(input)||![Object.prototype,null].includes(Object.getPrototypeOf(input)))return null;
  const keys=Reflect.ownKeys(input),descriptors=Object.getOwnPropertyDescriptors(input);
  if(keys.some(k=>typeof k!=='string'||!allowed.includes(k))||required.some(k=>!keys.includes(k)))return null;
  const out=Object.create(null);
  for(const k of keys){if(!own(descriptors[k],'value'))return null;out[k]=descriptors[k].value;}
  return out;
 }catch{return null;}
}
/** Explicit trusted test callbacks only. Never deploy or pass owner credentials. */
export function createServiceAuthorityMcpFixture(options){
 const o=snapshot(options,['context','authorize','permit','transport','maxConcurrent'],['context','authorize','permit','transport']);
 if(!o||typeof o.authorize!=='function'||typeof o.permit!=='function'||typeof o.transport!=='function')throw new TypeError('invalid authority fixture options');
 const registry=new CapabilityRegistry();
 for(const service of SERVICE_AUTHORITIES)registry.register({
  id:service+'.status',version:'1.0.0',owner:service,kind:'tool',access:'read',
  scopes:[service+'.status.read'],classification:'internal',timeoutMs:500,maxOutputBytes:256
 });
 return createMcpFixture({registry,context:o.context,authorize:o.authorize,
  ...(own(o,'maxConcurrent')?{maxConcurrent:o.maxConcurrent}:{}),
  invoke:async(cap,actor,{signal})=>{
   const service=cap.owner;
   if(!SERVICE_AUTHORITIES.includes(service)||cap.id!==service+'.status'||cap.access!=='read')throw new Error('owner denied');
   if(await o.permit(actor,Object.freeze({service,operation:'status.read'}),{signal})!==true||signal.aborted)throw new Error('owner denied');
   const result=snapshot(await o.transport(Object.freeze({service,operation:'status.read'}),{signal}),['state']);
   if(signal.aborted||!result||!['ok','degraded','unavailable'].includes(result.state))throw new Error('invalid fixture status');
   return JSON.stringify({service,state:result.state,mode:'synthetic-only'});
  }
 });
}
