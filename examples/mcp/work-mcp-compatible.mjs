/** Owner-local name compatibility adapter. Existing fixture enforces all scope and input policy. */
import {createSummaryFixture,ownerRead} from './local-service-summary-mcp.mjs';
import {serve} from './local-service-status-mcp.mjs';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';

const ALIASES=Object.freeze({
 'plane.projects-page-summary.v1':'plane.projects-page-summary@1.0.0',
 'vikunja.projects-summary.v1':'vikunja.projects-summary@1.0.0',
 'vikunja.projects-v2-summary.v1':'vikunja.projects-v2-summary@1.0.0'
});
const descriptions=Object.freeze({
 'plane.projects-page-summary.v1':'Read only: count projects in the first Plane page and report pagination metadata.',
 'vikunja.projects-summary.v1':'Read only: count first-page Vikunja API v1 projects and saved filters separately.',
 'vikunja.projects-v2-summary.v1':'Read only: count first-page Vikunja API v2 projects and saved filters; report pagination consistency.'
});
const allowed=Object.values(ALIASES).map(n=>n.split('@')[0]);
const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
const record=x=>x!==null&&typeof x==='object'&&!Array.isArray(x)&&[Object.prototype,null].includes(Object.getPrototypeOf(x));
const VERSIONS=Object.freeze(['2025-06-18','2025-11-25']);
export function compatibleFixture(read=ownerRead){
 const fixture=createSummaryFixture({allowed,read});
 let selected=null;
 return {async handle(req){
  // A narrow legacy handshake adapter; never treats client identity or capabilities as authorization.
  if(record(req)&&req.method==='initialize'){
   const p=req.params;
   if(!record(p)||typeof p.protocolVersion!=='string'||! /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(p.protocolVersion))
    return fixture.handle(req);
   const version=VERSIONS.includes(p.protocolVersion)?p.protocolVersion:VERSIONS.at(-1);
   const reply=await fixture.handle({...req,params:{...p,protocolVersion:'2025-06-18'}});
   if(reply?.result?.protocolVersion==='2025-06-18'){
    selected=version;reply.result.protocolVersion=selected;
   }
   return reply;
  }
  if(record(req)&&req.method==='tools/call'&&record(req.params)&&typeof req.params.name==='string'){
   const name=req.params.name;
   // Use an unknown internal name for denied aliases, retaining normal fixture lifecycle and validation.
   req={...req,params:{...req.params,name:own(ALIASES,name)?ALIASES[name]:'denied.invalid@1.0.0'}};
  }
  const reply=await fixture.handle(req);
  if(record(req)&&req.method==='tools/list'&&Array.isArray(reply?.result?.tools)){
   const reverse=new Map(Object.entries(ALIASES).map(([a,n])=>[n,a]));
   reply.result.tools=reply.result.tools.filter(t=>reverse.has(t.name)).map(t=>{
    const name=reverse.get(t.name);
    return {...t,name,description:descriptions[name],annotations:{readOnlyHint:true,destructiveHint:false,idempotentHint:true,openWorldHint:true}};
   });
  }
  return reply;
 }};
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
 try{
  if(typeof process.getuid!=='function'||process.getuid()===0||process.argv.length!==2)throw new Error('owner-only fixed scope');
  await serve(process.stdin,process.stdout,compatibleFixture());
 }catch{process.stderr.write('Compatible owner-local work MCP unavailable.\n');process.exitCode=1;}
}
