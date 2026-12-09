/** Owner-local direct SearXNG tool; no listener, arbitrary URLs or shell. */
import {CapabilityRegistry} from './capability-registry.mjs';
import {createMcpFixture} from './mcp-dispatcher.mjs';
import {serve} from './local-service-status-mcp.mjs';
import {spawn} from 'node:child_process';
import {lstatSync,realpathSync,mkdtempSync,writeFileSync,readFileSync,rmSync} from 'node:fs';
import {homedir} from 'node:os';
import {join,resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
const ID='searxng.search';
const policy={
 keys:['query','confirm_upstream'],
 schema:{type:'object',additionalProperties:false,required:['query','confirm_upstream'],properties:{query:{type:'string',minLength:1,maxLength:400},confirm_upstream:{type:'boolean',const:true}}},
 parse(a){
  if(typeof a.query!=='string'||a.confirm_upstream!==true||a.query.length>400||!a.query.trim()||/[\p{Cc}\p{Cf}\p{Cs}]/u.test(a.query)||Buffer.byteLength(a.query,'utf8')>2048)throw new Error('invalid query or consent');
  return Object.freeze({query:a.query.trim()});
 }
};
function project(raw){
 if(!raw||!Array.isArray(raw.results)||raw.results.length>1000)throw new Error('invalid results');
 const results=[];
 const seen=new Set();
 for(const r of raw.results){
  if(!r||typeof r.title!=='string'||typeof r.url!=='string'||r.url.length>1024||/[\p{Cc}\p{Cf}\p{Cs}]/u.test(r.url))continue;
  let u;try{u=new URL(r.url);}catch{continue;}
  if(!['http:','https:'].includes(u.protocol)||u.username||u.password)continue;
  u.hash='';
  if(seen.has(u.href)||u.href.length>1024)continue;
  const title=r.title.replace(/[\p{Cc}\p{Cf}\p{Cs}]/gu,' ').trim().slice(0,200);
  if(!title)continue;
  seen.add(u.href);results.push({title,url:u.href});
  if(results.length===8)break;
 }
 return JSON.stringify({service:'searxng',operation:ID,mode:'owner-local',untrusted_results:true,returned:results.length,results});
}
export function createSearchFixture({allowed,search}){
 if(!Array.isArray(allowed)||allowed.length!==1||allowed[0]!==ID||typeof search!=='function')throw new TypeError('explicit exact scope required');
 const registry=new CapabilityRegistry();
 registry.register({id:ID,owner:'searxng',version:'1.0.0',kind:'tool',access:'read',scopes:[ID+'.read'],classification:'sensitive',timeoutMs:30000,maxOutputBytes:16384});
 return createMcpFixture({registry,context:{actor:'local-os-owner',tenant:'local-only',authenticated:true,scopes:[ID+'.read']},authorize:(_a,c)=>c.id===ID&&c.owner==='searxng',maxConcurrent:1,inputPolicy:item=>item.id===ID?policy:undefined,
 invoke:async(_c,_a,{signal,args})=>{
  if(signal.aborted)throw new Error('cancelled');
  const raw=await search(args.query,signal);
  if(signal.aborted)throw new Error('cancelled');
  return project(raw);
 }});
}
export async function ownerSearch(query,signal){
 const exe=join(homedir(),'.local','bin','gc-services'),st=lstatSync(exe);
 if(!st.isFile()||st.uid!==process.getuid()||(st.mode&0o077)!==0||!(st.mode&0o100)||realpathSync(exe)!==exe||signal.aborted)throw new Error('unsafe executable');
 const root=join(homedir(),'.local','share','goreecloud'),rs=lstatSync(root);
 if(!rs.isDirectory()||rs.uid!==process.getuid()||(rs.mode&0o777)!==0o700||realpathSync(root)!==root)throw new Error('unsafe temporary root');
 const dir=mkdtempSync(join(root,'searxng-mcp-')),q=join(dir,'query'),out=join(dir,'results');
 try{
  writeFileSync(q,query,{mode:0o600,flag:'wx'});
  await new Promise((resolve,reject)=>{
   const child=spawn(exe,['search','searxng','--query-file',q,'--output',out,'--confirm-upstream'],{shell:false,stdio:'ignore',cwd:homedir(),env:{HOME:homedir(),PATH:'/usr/local/bin:/usr/bin:/bin',LANG:'C.UTF-8'}});
   let settled=false,cancelled=false;
   const stop=()=>{cancelled=true;child.kill('SIGKILL');};
   const timer=setTimeout(stop,27000);
   const finish=ok=>{if(settled)return;settled=true;clearTimeout(timer);signal.removeEventListener('abort',stop);ok&&!cancelled&&!signal.aborted?resolve():reject(new Error('owner unavailable'));};
   signal.addEventListener('abort',stop,{once:true});if(signal.aborted)stop();
   child.once('error',()=>finish(false));child.once('close',code=>finish(code===0));
  });
  if(signal.aborted)throw new Error('cancelled');
  const s=lstatSync(out);
  if(!s.isFile()||s.uid!==process.getuid()||(s.mode&0o777)!==0o600||s.nlink!==1||s.size>2*1024*1024)throw new Error('invalid result file');
  return JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(readFileSync(out)));
 }finally{rmSync(dir,{recursive:true,force:true});}
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
 try{
  if(typeof process.getuid!=='function'||process.getuid()===0||process.argv.length!==4||process.argv[2]!=='--allow')throw new Error('scope required');
  await serve(process.stdin,process.stdout,createSearchFixture({allowed:process.argv[3].split(','),search:ownerSearch}));
 }catch{process.stderr.write('Owner-local SearXNG unavailable.\n');process.exitCode=1;}
}
