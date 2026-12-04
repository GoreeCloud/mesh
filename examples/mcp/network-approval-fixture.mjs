/** Synthetic-only admission reference; no network, MCP apply, or production Identity verifier. */
import { randomBytes } from 'node:crypto';
import { performance } from 'node:perf_hooks';
const OPS=new Set(['netbird.empty-group-preflight','adguard.test-rewrite-preflight']);
const FIELDS=['actor','tenant','operation','target','payload_sha256','baseline_sha256'];
const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
function snapshot(x,fields){
 try{
  if(!x||typeof x!=='object'||Array.isArray(x)||![Object.prototype,null].includes(Object.getPrototypeOf(x)))return null;
  const keys=Reflect.ownKeys(x),d=Object.getOwnPropertyDescriptors(x);
  if(keys.length!==fields.length||fields.some(k=>!own(d,k)||!own(d[k],'value')))return null;
  return Object.freeze(Object.fromEntries(fields.map(k=>[k,d[k].value])));
 }catch{return null;}
}
const identifier=v=>typeof v==='string'&&/^[a-zA-Z0-9_.:-]{1,128}$/.test(v);
const hash=v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v);
function plan(x){
 const p=snapshot(x,FIELDS);
 if(!p||!identifier(p.actor)||!identifier(p.tenant)||!identifier(p.target)||!OPS.has(p.operation)||!hash(p.payload_sha256)||!hash(p.baseline_sha256))return null;
 return p;
}
const deny=()=>Object.freeze({admitted:false,execution_available:false});
const same=(a,b)=>FIELDS.every(k=>a[k]===b[k]);
/**
 * Callbacks must be trusted, separately verified server-side decisions.
 * The caller is not a verified Identity actor merely because it supplies actor/tenant.
 * authorize and approve must synchronously return literal true.
 * currentFingerprint must be a trusted owner snapshot, not a client claim.
 * This in-memory synthetic fixture has no durable journal, atomic backend CAS or apply.
 */
export function createNetworkApprovalFixture(options){
 const o=snapshot(options,['authorize','approve','currentFingerprint','ttlMs','capacity','clock']);
 if(!o||typeof o.authorize!=='function'||typeof o.approve!=='function'||typeof o.currentFingerprint!=='function'||typeof o.clock!=='function'||!Number.isSafeInteger(o.ttlMs)||o.ttlMs<1||o.ttlMs>300000||!Number.isSafeInteger(o.capacity)||o.capacity<1||o.capacity>128)throw new TypeError('invalid trusted configuration');
 const grants=new Map();let lastTime=-Infinity,busy=false;
 function now(){
  const n=o.clock();
  if(!Number.isFinite(n)||n<0||n<lastTime)throw new Error('invalid clock');
  lastTime=n;return n;
 }
 function prune(n){for(const [id,g] of grants)if(n>=g.expires)grants.delete(id);}
 function decision(fn,p){const v=fn(p);if(v instanceof Promise)void v.catch(()=>{});return v===true;}
 function serialized(f,otherwise){if(busy)return otherwise;busy=true;try{return f();}catch{return otherwise;}finally{busy=false;}}
 return Object.freeze({
  issue(input){return serialized(()=>{
   const p=plan(input);if(!p)return null;
   const n=now();prune(n);if(grants.size>=o.capacity)return null;
   if(!decision(o.authorize,p)||o.currentFingerprint(p)!==p.baseline_sha256||!decision(o.approve,p))return null;
   // Human decision may have taken time or state may have changed.
   const t=now();if(t-n>=o.ttlMs||!decision(o.authorize,p)||o.currentFingerprint(p)!==p.baseline_sha256)return null;
   const id=randomBytes(32).toString('hex');
   grants.set(id,{plan:p,expires:n+o.ttlMs});
   return Object.freeze({ticket:id,expires_in_ms:n+o.ttlMs-t,execution_available:false});
  },null);},
  claim(ticket,input){return serialized(()=>{
   if(!hash(ticket))return deny();
   const n=now();prune(n);const g=grants.get(ticket);if(!g)return deny();
   // Consume before any validation or callback. No retry with this ticket,
   // including malformed requests, stale baseline and authorization revocation.
   grants.delete(ticket);
   const p=plan(input);
   if(!p||!same(p,g.plan)||!decision(o.authorize,p)||o.currentFingerprint(p)!==p.baseline_sha256||now()>=g.expires)return deny();
   return Object.freeze({admitted:true,execution_available:false,mode:'synthetic-admission-only'});
  },deny());},
  revoke(ticket){return serialized(()=>hash(ticket)&&grants.delete(ticket),false);}
 });
}
export const monotonicFixtureClock=()=>performance.now();
