/** Owner-local network mutation preflight. No apply capability, credentials or network writes. */
import {CapabilityRegistry} from './capability-registry.mjs';
import {createMcpFixture} from './mcp-dispatcher.mjs';
import {serve} from './local-service-status-mcp.mjs';
import {spawn} from 'node:child_process';
import {lstatSync,realpathSync,mkdtempSync,writeFileSync,rmSync} from 'node:fs';
import {homedir} from 'node:os';
import {join,resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {createHash} from 'node:crypto';
const NB='netbird.empty-group-preflight',AG='adguard.test-rewrite-preflight';
const policies={
 [NB]:{keys:['name'],schema:{type:'object',additionalProperties:false,required:['name'],properties:{name:{type:'string',pattern:'^gc-test-[a-z0-9-]{1,40}$'}}},parse(a){
  if(typeof a.name!=='string'||!/^gc-test-[a-z0-9-]{1,40}$/.test(a.name))throw new Error('invalid fixture group');
  return Object.freeze({name:a.name,peers:Object.freeze([])});
 }},
 [AG]:{keys:['domain','answer'],schema:{type:'object',additionalProperties:false,required:['domain','answer'],properties:{domain:{type:'string',pattern:'^[a-z0-9-]{1,40}\\.test$'},answer:{type:'string',enum:['192.0.2.1','198.51.100.1','203.0.113.1']}}},parse(a){
  if(typeof a.domain!=='string'||! /^[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?\.test$/.test(a.domain)||!['192.0.2.1','198.51.100.1','203.0.113.1'].includes(a.answer))throw new Error('invalid fixture rewrite');
  return Object.freeze({domain:a.domain,answer:a.answer});
 }}
};
const known=id=>id===NB||id===AG;
export function command(id,file){
 if(id===NB)return {exe:'gc-netbird',args:['create','groups','--data-file',file,'--dry-run']};
 if(id===AG)return {exe:'gc-services',args:['api','adguard','POST','/control/rewrite/add','--data-file',file,'--dry-run']};
 throw new Error('unknown operation');
}
export function createPreflightFixture({allowed,validate}){
 if(!Array.isArray(allowed)||!allowed.length||new Set(allowed).size!==allowed.length||allowed.some(id=>!known(id))||typeof validate!=='function')throw new TypeError('explicit scope required');
 const permit=new Set(allowed),registry=new CapabilityRegistry();
 for(const id of allowed)registry.register({id,version:'1.0.0',owner:id.split('.')[0],kind:'tool',access:'read',scopes:[id+'.read'],classification:'internal',timeoutMs:12000,maxOutputBytes:1024});
 return createMcpFixture({registry,context:{actor:'local-os-owner',tenant:'local-only',authenticated:true,scopes:allowed.map(id=>id+'.read')},authorize:(_a,c)=>permit.has(c.id),maxConcurrent:1,inputPolicy:c=>policies[c.id],
 invoke:async(c,_a,{signal,args})=>{
  if(signal.aborted||!permit.has(c.id))throw new Error('denied');
  if(await validate(c.id,args,signal)!==true||signal.aborted)throw new Error('preflight unavailable');
  return JSON.stringify({operation:c.id,mode:'offline-cli-preflight',validated:true,network_sent:false,applied:false,server_schema_verified:false,apply_available:false,payload_sha256:createHash('sha256').update(JSON.stringify(args)).digest('hex')});
 }});
}
export async function ownerValidate(id,payload,signal){
 if(signal.aborted)throw new Error('cancelled');
 // Revalidate even if the exported owner entry point is called independently.
 const input=id===NB?{name:payload.name}:id===AG?{domain:payload.domain,answer:payload.answer}:null;
 if(!known(id)||JSON.stringify(policies[id].parse(input))!==JSON.stringify(payload))throw new Error('invalid payload');
 const root=join(homedir(),'.local','share','goreecloud'),rs=lstatSync(root);
 if(!rs.isDirectory()||rs.uid!==process.getuid()||(rs.mode&0o777)!==0o700||realpathSync(root)!==root)throw new Error('unsafe root');
 const dir=mkdtempSync(join(root,'network-preflight-')),file=join(dir,'payload.json');
 try{
  writeFileSync(file,JSON.stringify(payload),{mode:0o600,flag:'wx'});
  const c=command(id,file),exe=join(homedir(),'.local','bin',c.exe),st=lstatSync(exe);
  if(!st.isFile()||st.uid!==process.getuid()||(st.mode&0o022)!==0||!(st.mode&0o100)||realpathSync(exe)!==exe)throw new Error('unsafe executable');
  const raw=await new Promise((resolve,reject)=>{
   const child=spawn(exe,c.args,{shell:false,stdio:['ignore','pipe','ignore'],cwd:homedir(),env:{HOME:homedir(),PATH:'/usr/local/bin:/usr/bin:/bin',LANG:'C.UTF-8'}});
   let buf=Buffer.alloc(0),settled=false,bad=false;
   const stop=()=>{bad=true;child.kill('SIGKILL');};
   const timer=setTimeout(stop,10000);
   const finish=ok=>{if(settled)return;settled=true;clearTimeout(timer);signal.removeEventListener('abort',stop);ok&&!bad&&!signal.aborted?resolve(buf.toString('utf8')):reject(new Error('owner unavailable'));};
   signal.addEventListener('abort',stop,{once:true});if(signal.aborted)stop();
   child.stdout.on('data',b=>{if(bad)return;if(buf.length+b.length>4096){stop();return;}buf=Buffer.concat([buf,b]);});
   child.stdout.once('error',stop);child.once('error',()=>finish(false));child.once('close',code=>finish(code===0));
  });
  if(id===NB){const r=JSON.parse(raw);return r.dry_run===true&&r.network_sent===false&&r.method==='POST'&&r.path==='/api/groups';}
  return raw.trim()==='Dry run passed: fixed service origin, scoped path, optional JSON file validated; no request sent.';
 }finally{rmSync(dir,{recursive:true,force:true});}
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
 try{if(typeof process.getuid!=='function'||process.getuid()===0||process.argv.length!==4||process.argv[2]!=='--allow')throw new Error('scope required');
 await serve(process.stdin,process.stdout,createPreflightFixture({allowed:process.argv[3].split(','),validate:ownerValidate}));
 }catch{process.stderr.write('Owner-local preflight refused or unavailable.\n');process.exitCode=1;}
}
