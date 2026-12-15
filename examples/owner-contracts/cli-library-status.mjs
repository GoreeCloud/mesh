// Synthetic owner-contract fixture only. No filesystem, live catalog, commands or network.
import {createHash} from 'node:crypto';
import {readHealthContext, healthSignalAborted} from './exact-health-fixture.mjs';
export const CONTRACT = Object.freeze({operation:'cli-library.status.read', profile:'legacy-stdio-2025-11-25', schemaVersion:2, environment:'synthetic-local-only'});
export const MODERN_CONTRACT = Object.freeze({...CONTRACT,profile:'stateless-stdio-2026-07-28'});
export const PRIVACY = Object.freeze({purpose:'synthetic-catalog-status-qualification', data:'fictional-command-catalog', retention:'no-raw-response-retention'});
export const SECURITY = Object.freeze({operation:CONTRACT.operation, transport:'injected-offline-status-only'});
// Disposable fictional bytes, NOT the private OpenCloud catalog or its digest.
export const SNAPSHOT = JSON.stringify({schema_version:2, source_sha256:{'GoreeCloud/Synthetic.md':'a'.repeat(64)}, master_sha256:'b'.repeat(64), families:[{reference:'GoreeCloud/Synthetic.md',family:'demo status'}],tasks:[{reference:'GoreeCloud/Synthetic.md',task:'Fictional status'}],exact_examples:[{reference:'GoreeCloud/Synthetic.md',command:'demo status'}],help_observations:[]})+'\n';
export const DIGEST = createHash('sha256').update(SNAPSHOT).digest('hex');
// Python owner fixture uses sorted inner JSON keys and default separators; outer JSON is compact.
const STATUS = '{"counts": {"exact_examples": 1, "families": 1, "help_observations": 0, "source_sha256": 1, "tasks": 1}, "notice": "Pinned offline snapshot; may be stale.", "schema_version": 2, "snapshot_sha256": "'+DIGEST+'"}';
export const WIRE = JSON.stringify({jsonrpc:'2.0',id:4,result:{content:[{type:'text',text:STATUS}],isError:false}})+'\n';
// Fixed owner request IDs and metadata, not model-supplied identity or authorization.
const VERSION = '2026-07-28';
const SERVER = Object.freeze({name:'goreecloud-cli-library-preview',version:'0.2.0-dev'});
const meta = () => ({'io.modelcontextprotocol/protocolVersion':VERSION,'io.modelcontextprotocol/clientCapabilities':{},'io.modelcontextprotocol/clientInfo':{name:'mesh-synthetic-owner',version:'1'}});
const rpc = (id,method,params={}) => JSON.stringify({jsonrpc:'2.0',id,method,params:{_meta:meta(),...params}})+'\n';
export const MODERN_DISCOVER_REQUEST = rpc(3,'server/discover');
export const MODERN_STATUS_REQUEST = rpc(4,'tools/call',{name:'cli_catalog_status',arguments:{}});
const complete = result => ({...result,resultType:'complete',_meta:{'io.modelcontextprotocol/serverInfo':SERVER}});
export const MODERN_DISCOVER_WIRE = JSON.stringify({jsonrpc:'2.0',id:3,result:complete({supportedVersions:[VERSION],capabilities:{tools:{}},ttlMs:0})})+'\n';
export const MODERN_WIRE = JSON.stringify({jsonrpc:'2.0',id:4,result:complete({content:[{type:'text',text:STATUS}],isError:false})})+'\n';
const unavailable=()=>new Error('catalog fixture unavailable');
function createAdapter(options, modern) {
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
        // Only the modern factory can select the modern profile. Do not fall back.
        // A single owner call; discovery is separately tested against the source.
        const request=modern
          ? {profile:MODERN_CONTRACT.profile,operation:'cli_catalog_status',request:MODERN_STATUS_REQUEST,signal:ctx.signal}
          : {profile:CONTRACT.profile,operation:'cli_catalog_status',signal:ctx.signal};
        const wire=await transport(request);
        if (healthSignalAborted(ctx.signal)||typeof wire!=='string'||wire!==(modern?MODERN_WIRE:WIRE)) throw unavailable();
        const observed_at=clock();
        if (typeof observed_at!=='string'||new Date(observed_at).toISOString()!==observed_at) throw unavailable();
        // A fixture response is not a live freshness claim. No count or digest leaves owner.
        return {state:'ok',observed_at};
      } catch {throw unavailable();}
    },
  });
}

export function createCliLibraryStatusFixtureAdapter(options) {return createAdapter(options,false);}
export function createModernCliLibraryStatusFixtureAdapter(options) {return createAdapter(options,true);}

export const STATUS_TOOL='mesh__cli-library_status__status_read';
// Synchronous trusted-host visibility predicate, not an Identity issuer or a policy service.
// Unknown/async/throwing decisions fail closed. Owner gates still run on every actual read.
export function createCliLibraryVisibilityFixture(options={}) {
  const expected=['identityPermit','meshPermit','ownerPermit','privacyPermit','securityPermit'];
  const fields=Object.create(null);
  if(!options||Object.getPrototypeOf(options)!==Object.prototype) throw unavailable();
  for(const key of Reflect.ownKeys(options)){
    const d=Object.getOwnPropertyDescriptor(options,key);
    if(!expected.includes(key)||!d||!Object.hasOwn(d,'value')||typeof d.value!=='function')throw unavailable();
    fields[key]=d.value;
  }
  const identity=Object.freeze({tenantId:'synthetic-family',resource:'cli-library.status',action:'read'});
  return (host,tool)=>{
    if(tool!==STATUS_TOOL)return false;
    try{
      // Dispatcher snapshots trusted context before calling this function.
      const actor=Object.getOwnPropertyDescriptor(host,'actor')?.value;
      if(typeof actor!=='string'||! /^[a-z][a-z0-9.-]{1,63}$/.test(actor))return false;
      for(const [key,scope] of [['identityPermit',identity],['meshPermit',MODERN_CONTRACT],['ownerPermit',MODERN_CONTRACT],['privacyPermit',PRIVACY],['securityPermit',SECURITY]]){
        if(!fields[key])return false;
        const d=Reflect.apply(fields[key],undefined,[actor,scope]);
        if(d&&typeof d.then==='function')Promise.resolve(d).catch(()=>{});
        if(d!==true)return false;
      }
      return true;
    }catch{return false;}
  };
}
