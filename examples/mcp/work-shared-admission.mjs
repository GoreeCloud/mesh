/** Synthetic shared work-tool admission. Never use a local-owner CLI as a shared source. */
import {createIdentityBoundWorkReader} from '../identity-contracts/identity-verified-reader.mjs';
import {modernFixture} from './work-mcp-modern.mjs';

const TOOLS=Object.freeze([
 'plane.projects-page-summary.v1','vikunja.projects-summary.v1','vikunja.projects-v2-summary.v1'
]);
const DENY=()=>({ok:false,error:{code:'denied'}});
const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
function exact(x,keys){
 try{
  if(!x||typeof x!=='object'||Array.isArray(x)||![Object.prototype,null].includes(Object.getPrototypeOf(x)))return null;
  const d=Object.getOwnPropertyDescriptors(x);
  if(Reflect.ownKeys(d).length!==keys.length||!keys.every(k=>own(d,k)&&own(d[k],'value')))return null;
  return Object.freeze(Object.fromEntries(keys.map(k=>[k,d[k].value])));
 }catch{return null;}
}
function sourceAllowed(fn,request){
 try{
  const result=fn(request);
  if(result instanceof Promise)void result.catch(()=>{});
  return result===true;
 }catch{return false;}
}
export function createSharedWorkFixture(options){
 const c=exact(options,['verifyBearer','sourceAuthorize','sourceRead','timeoutMs','maxConcurrent']);
 if(!c||typeof c.verifyBearer!=='function'||typeof c.sourceAuthorize!=='function'||typeof c.sourceRead!=='function')throw new TypeError('Trusted fixture dependencies required');
 const readers=new Map();
 for(const name of TOOLS){
  const resource=name.slice(0,-3);
  const harness={discover:()=>[],async read(request,{signal}){
   if(signal.aborted||!sourceAllowed(c.sourceAuthorize,request))return DENY();
   let sourceTask;
   const fixture=modernFixture(async(id,ownerSignal)=>{
    if(id!==resource||signal.aborted||ownerSignal.aborted||!sourceAllowed(c.sourceAuthorize,request))throw Error('denied');
    sourceTask=Promise.resolve().then(()=>c.sourceRead(request,{signal:AbortSignal.any([signal,ownerSignal])}));
    const raw=await sourceTask;
    // Only bounded JSON from the injected synthetic source; no source objects/accessors.
    if(typeof raw!=='string'||Buffer.byteLength(raw,'utf8')>65536)throw Error('invalid source result');
    if(signal.aborted||ownerSignal.aborted||!sourceAllowed(c.sourceAuthorize,request))throw Error('denied');
    return JSON.parse(raw);
   });
   let response;
   try{response=await fixture.handle({jsonrpc:'2.0',id:1,method:'tools/call',params:{name,arguments:{},_meta:{
    'io.modelcontextprotocol/protocolVersion':'2026-07-28',
    'io.modelcontextprotocol/clientCapabilities':{}
   }}});
   }finally{
    // Outer admission leases must remain charged until the actual source settles,
    // not merely until the inner MCP fixture times out.
    if(sourceTask)await sourceTask.catch(()=>{});
   }
   if(signal.aborted||!sourceAllowed(c.sourceAuthorize,request)||response.result?.isError!==false)return DENY();
   const summary=JSON.parse(response.result.content[0].text);
   // Existing fixed owner projection has already removed raw names and records.
   // Label explicitly as synthetic, never advertise owner-local permissions.
   const {mode,...data}=summary;
   return {ok:true,kind:'synthetic_work_summary',data:{...data,evidence:'synthetic-only'}};
  }};
  readers.set(name,createIdentityBoundWorkReader({harness,verifyBearer:c.verifyBearer,timeoutMs:c.timeoutMs,maxConcurrent:c.maxConcurrent},resource));
 }
 return Object.freeze({async call(input,context){
  const x=exact(input,['bearer','tool']);
  if(!x||typeof x.tool!=='string'||!readers.has(x.tool))return DENY();
  return readers.get(x.tool).read({bearer:x.bearer},context);
 }});
}
