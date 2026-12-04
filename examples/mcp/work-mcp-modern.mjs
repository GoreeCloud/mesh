/** Isolated modern stdio read-only work API subset; no shared transport or new scopes. */
import {compatibleFixture} from './work-mcp-compatible.mjs';
import {ownerRead} from './local-service-summary-mcp.mjs';
import {serve} from './local-service-status-mcp.mjs';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
const VERSION='2026-07-28';
const prefix='io.modelcontextprotocol/';
const names=['plane.projects-page-summary.v1','vikunja.projects-summary.v1','vikunja.projects-v2-summary.v1'];
const own=(x,k)=>Object.prototype.hasOwnProperty.call(x,k);
function record(x,keys){
 if(!x||typeof x!=='object'||Array.isArray(x)||![Object.prototype,null].includes(Object.getPrototypeOf(x)))return false;
 return Reflect.ownKeys(x).every(k=>typeof k==='string'&&(!keys||keys.includes(k))&&own(Object.getOwnPropertyDescriptor(x,k),'value'));
}
const validId=x=>typeof x==='string'&&x.length<=128||Number.isSafeInteger(x);
const error=(id,code,message,data)=>({jsonrpc:'2.0',id,error:{code,message,...(data?{data}:{})}});
const complete=(id,result)=>({jsonrpc:'2.0',id,result:{...result,resultType:'complete',_meta:{[prefix+'serverInfo']:{name:'goreecloud-work-api-local',version:'0.1.0'}}}});
export function modernFixture(read=ownerRead){
 let active=false;
 return Object.freeze({async handle(req){
  if(!record(req,['jsonrpc','id','method','params'])||req.jsonrpc!=='2.0'||typeof req.method!=='string')return error(null,-32600,'Invalid Request');
  if(!own(req,'id'))return null;
  if(!validId(req.id))return error(null,-32600,'Invalid Request');
  const id=req.id,p=req.params;
  if(req.method==='initialize')return error(id,-32601,'Modern-only protocol: '+VERSION);
  if(!record(p)||!record(p._meta))return error(id,-32602,'Required request metadata missing');
  const meta=p._meta,ver=meta[prefix+'protocolVersion'];
  if(typeof ver!=='string'||ver.length>64||!record(meta[prefix+'clientCapabilities']))return error(id,-32602,'Invalid request metadata');
  if(ver!==VERSION)return error(id,-32022,'Unsupported protocol version',{supported:[VERSION],requested:ver});
  // Never consume client metadata as identity, authorization, arguments or routing hints.
  if(!Reflect.ownKeys(meta).every(k=>[prefix+'protocolVersion',prefix+'clientCapabilities',prefix+'clientInfo','progressToken','traceparent','tracestate','baggage'].includes(k)))return error(id,-32602,'Unsupported metadata');
  if(req.method==='server/discover'){
   if(!record(p,['_meta']))return error(id,-32602,'Invalid params');
   return complete(id,{supportedVersions:[VERSION],capabilities:{tools:{}},ttlMs:0,cacheScope:'private'});
  }
  if(req.method==='ping'){
   if(!record(p,['_meta']))return error(id,-32602,'Invalid params');
   return complete(id,{});
  }
  if(!['tools/list','tools/call'].includes(req.method))return error(id,-32601,'Method not found');
  if(req.method==='tools/list'&&!record(p,['_meta']))return error(id,-32602,'Invalid params');
  if(req.method==='tools/call'&&(!record(p,['_meta','name','arguments'])||!names.includes(p.name)||(own(p,'arguments')&&!record(p.arguments,[]))))return error(id,-32602,'Unknown tool or invalid params');
  const call=req.method==='tools/call';
  if(call&&active)return complete(id,{content:[{type:'text',text:'Owner unavailable'}],isError:true});
  if(call)active=true;
  try{
   // Fresh internal adapter per request; never depend on client session history.
   const f=compatibleFixture(read);
   await f.handle({jsonrpc:'2.0',id:1,method:'initialize',params:{protocolVersion:'2025-11-25'}});
   await f.handle({jsonrpc:'2.0',method:'notifications/initialized'});
   const params=req.method==='tools/list'?{}:{name:p.name,arguments:p.arguments??{}};
   const out=await f.handle({jsonrpc:'2.0',id,method:req.method,params});
   return out.error?out:complete(id,call?out.result:{...out.result,ttlMs:0,cacheScope:'private'});
  }finally{if(call)active=false;}
 }});
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
 try{
  if(typeof process.getuid!=='function'||process.getuid()===0||process.argv.length!==2)throw new Error('owner-only');
  await serve(process.stdin,process.stdout,modernFixture());
 }catch{process.stderr.write('Modern owner-local candidate unavailable.\n');process.exitCode=1;}
}
