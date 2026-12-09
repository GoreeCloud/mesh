/** Owner-local, read-only status qualification. No network listener or credential export. */
import {CapabilityRegistry} from './capability-registry.mjs';
import {createMcpFixture} from './mcp-dispatcher.mjs';
import {spawn} from 'node:child_process';
import {lstatSync,realpathSync} from 'node:fs';
import {homedir} from 'node:os';
import {join,resolve} from 'node:path';
import {pathToFileURL} from 'node:url';

const SERVICES=Object.freeze(['opencloud','paperless','docmost','mitra','stirling','plane','vikunja','netbird','adguard','kopia','radicale','authentik','ntfy','searxng','vaultwarden']);
const HEALTH=Object.freeze(['mitra','kopia','radicale','authentik','ntfy','searxng','vaultwarden']);
const mode=s=>s==='kopia'?'repository-health':s==='vaultwarden'?'frontend-health':HEALTH.includes(s)?'health':'authenticated-read';
export function ownerCommand(service){
 if(!SERVICES.includes(service))throw new TypeError('unknown service');
 return service==='netbird'?{exe:'gc-netbird',args:['auth-check']}:HEALTH.includes(service)?{exe:'gc-services',args:['service','health',service]}:{exe:'gc-services',args:['auth-check',service]};
}
export function createLocalStatusFixture({allowed,check}){
 if(!Array.isArray(allowed)||!allowed.length||new Set(allowed).size!==allowed.length||allowed.some(s=>!SERVICES.includes(s))||typeof check!=='function')throw new TypeError('invalid local scope');
 const scopes=Object.freeze(allowed.map(s=>s+'.status.read'));
 const permit=new Set(allowed);
 const registry=new CapabilityRegistry();
 for(const s of allowed)registry.register({id:s+'.status',version:'1.0.0',owner:s,kind:'tool',access:'read',scopes:[s+'.status.read'],classification:'internal',timeoutMs:25000,maxOutputBytes:256});
 return createMcpFixture({registry,context:{actor:'local-os-owner',tenant:'local-only',authenticated:true,scopes:[...scopes]},
  authorize:(_a,c)=>permit.has(c.owner)&&c.id===c.owner+'.status',maxConcurrent:1,
  invoke:async(c,_actor,{signal})=>{
   if(!permit.has(c.owner)||signal.aborted)throw new Error('denied');
   const result=await check(c.owner,signal);
   if(signal.aborted||typeof result!=='boolean')throw new Error('check unavailable');
   return JSON.stringify({service:c.owner,check:mode(c.owner),state:result?'passed':'not_verified',mode:'owner-local'});
  }});
}
function executable(name){
 const path=join(homedir(),'.local','bin',name), st=lstatSync(path);
 if(!st.isFile()||st.isSymbolicLink()||st.uid!==process.getuid()||(st.mode&0o022)!==0||(st.mode&0o100)===0||realpathSync(path)!==path)throw new Error('unsafe executable');
 return path;
}
export function ownerCheck(service,signal){
 if(!SERVICES.includes(service)||signal.aborted)return Promise.resolve(false);
 let exe,args;
 try{const command=ownerCommand(service);exe=executable(command.exe);args=command.args;}catch{return Promise.resolve(false);}
 return new Promise(resolve=>{
  const child=spawn(exe,args,{shell:false,stdio:'ignore',cwd:homedir(),env:{HOME:homedir(),PATH:'/usr/local/bin:/usr/bin:/bin',LANG:'C.UTF-8'}});
  let settled=false;
  const cancel=()=>child.kill('SIGKILL');
  const timer=setTimeout(cancel,20000);
  const finish=ok=>{if(settled)return;settled=true;clearTimeout(timer);signal.removeEventListener('abort',cancel);resolve(ok&&!signal.aborted);};
  signal.addEventListener('abort',cancel,{once:true});
  if(signal.aborted)cancel();
  child.once('error',()=>finish(false));child.once('close',code=>finish(code===0));
 });
}
export async function serve(input,output,fixture){
 // Sequential newline-delimited JSON-RPC; cap frames before JSON.parse. No batch requests.
 let pending=Buffer.alloc(0),discard=false;
 const error=()=>output.write(JSON.stringify({jsonrpc:'2.0',id:null,error:{code:-32700,message:'Invalid frame'}})+'\n');
 for await(const chunk of input){
  let rest=Buffer.isBuffer(chunk)?chunk:Buffer.from(chunk);
  while(rest.length){
   const at=rest.indexOf(10),part=at<0?rest:rest.subarray(0,at);
   if(!discard){if(pending.length+part.length>16384){discard=true;pending=Buffer.alloc(0);}else pending=Buffer.concat([pending,part]);}
   if(at<0)break;
   if(discard)error();
   else{
    let req;
    try{req=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(pending));}catch{error();req=undefined;}
    if(req!==undefined){const reply=await fixture.handle(req);if(reply!==null)output.write(JSON.stringify(reply)+'\n');}
   }
   pending=Buffer.alloc(0);discard=false;rest=rest.subarray(at+1);
  }
 }
 if(discard||pending.length)error();
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
 try{
  if(typeof process.getuid!=='function'||process.getuid()===0||process.argv.length!==4||process.argv[2]!=='--allow')throw new Error('explicit owner-local scope required');
  const fixture=createLocalStatusFixture({allowed:process.argv[3].split(','),check:ownerCheck});
  await serve(process.stdin,process.stdout,fixture);
 }catch{process.stderr.write('Local status bridge refused configuration or failed.\n');process.exitCode=1;}
}
