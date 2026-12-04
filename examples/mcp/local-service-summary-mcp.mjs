/** Owner-local application summaries. Reuses reviewed service CLI; not a shared MCP server. */
import {CapabilityRegistry} from './capability-registry.mjs';
import {createMcpFixture} from './mcp-dispatcher.mjs';
import {serve} from './local-service-status-mcp.mjs';
import {spawn} from 'node:child_process';
import {lstatSync,realpathSync,mkdtempSync,readFileSync,rmSync,chmodSync} from 'node:fs';
import {homedir} from 'node:os';
import {join,resolve} from 'node:path';
import {pathToFileURL} from 'node:url';

const OPS=Object.freeze({
 'plane.projects-page-summary':{owner:'plane',args:['api','plane','GET','/api/v1/workspaces/goreecloud/projects/?per_page=20'],file:true},
 'vikunja.projects-v2-summary':{owner:'vikunja',args:['api','vikunja','GET','/api/v2/projects?page=1&per_page=20'],file:true},
 'plane.projects-summary':{owner:'plane',args:['api','plane','GET','/api/v1/workspaces/goreecloud/projects/'],file:true},
 'vikunja.projects-summary':{owner:'vikunja',args:['api','vikunja','GET','/api/v1/projects?per_page=20&page=1'],file:true},
 'kopia.snapshots-summary':{owner:'kopia',args:['service','native','kopia','snapshot-summary']},
 'radicale.collections-summary':{owner:'radicale',args:['scoped-read','radicale','collections']},
 'ntfy.latest-summary':{owner:'ntfy',args:['scoped-read','ntfy','latest-summary']},
 'authentik.account-check':{owner:'authentik',args:['auth-check','authentik']},
 'netbird.peers-summary':{owner:'netbird',exe:'gc-netbird',args:['list','peers'],file:true},
 'adguard.protection-summary':{owner:'adguard',args:['api','adguard','GET','/control/status'],file:true},
 'netbird.groups-summary':{owner:'netbird',exe:'gc-netbird',args:['list','groups'],file:true},
 'netbird.policies-summary':{owner:'netbird',exe:'gc-netbird',args:['list','policies'],file:true},
 'netbird.networks-summary':{owner:'netbird',exe:'gc-netbird',args:['list','networks'],file:true},
 'netbird.dns-zones-summary':{owner:'netbird',exe:'gc-netbird',args:['list','dns-zones'],file:true},
 'adguard.filtering-summary':{owner:'adguard',args:['api','adguard','GET','/control/filtering/status'],file:true},
 'adguard.rewrites-summary':{owner:'adguard',args:['api','adguard','GET','/control/rewrite/list'],file:true},
 'adguard.statistics-summary':{owner:'adguard',args:['api','adguard','GET','/control/stats'],file:true}
});
const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
const bounded=n=>Number.isSafeInteger(n)&&n>=0&&n<=1000000;
function validRecord(v,keys){
 if(!v||typeof v!=='object'||Array.isArray(v)||Object.getPrototypeOf(v)!==Object.prototype)return false;
 const d=Object.getOwnPropertyDescriptors(v);
 return Reflect.ownKeys(d).length===keys.length&&keys.every(k=>own(d,k)&&own(d[k],'value'));
}
export function ownerCommand(id){
 if(!own(OPS,id))throw new Error('unknown operation');
 const {args,file,exe}=OPS[id];
 return {args:[...args],file:file===true,...(exe?{exe}:{})};
}
function vikunjaPage(items){
 if(!Array.isArray(items)||items.length>1000)throw new Error('invalid project page');
 const seen=new Set();let projects=0,filters=0;
 for(const r of items){
  if(!r||typeof r!=='object'||Array.isArray(r)||!Number.isSafeInteger(r.id)||r.id===0||seen.has(r.id))throw new Error('invalid project identity');
  seen.add(r.id);if(r.id>0)projects++;else filters++;
 }
 if(projects>20)throw new Error('too many projects');
 return {returned:items.length,projects,saved_filters:filters};
}
function project(id,x){
 if(id==='plane.projects-page-summary'){
  if(!x||!Array.isArray(x.results)||x.results.length>20||x.results.some(r=>!r||typeof r!=='object'||Array.isArray(r))||!bounded(x.count)||x.count!==x.results.length||!bounded(x.total_count)||x.total_count<x.count||typeof x.next_page_results!=='boolean')throw new Error('invalid page');
  if(x.next_page_results!==(x.total_count>x.count))throw new Error('inconsistent page flags');
  return {returned:x.count,reported_total:x.total_count,has_next:x.next_page_results,coverage:'first-page-at-most-20'};
 }
 if(id==='vikunja.projects-v2-summary'){
  if(!x||x.page!==1||x.per_page!==20||!bounded(x.total)||!bounded(x.total_pages))throw new Error('invalid page');
  const counts=vikunjaPage(x.items);
  return {...counts,reported_total:x.total,reported_pages:x.total_pages,count_mismatch:counts.projects!==Math.min(x.total,20)||x.total_pages!==Math.ceil(x.total/20),coverage:'first-project-page-at-most-20-plus-saved-filters'};
 }
 if(id==='plane.projects-summary'){
  if(!x||!Array.isArray(x.results)||x.results.length>1000||x.results.some(r=>!r||typeof r!=='object'||Array.isArray(r)))throw new Error('invalid page');
  return {returned:x.results.length,coverage:'returned-page-only'};
 }
 if(id==='vikunja.projects-summary'){
  return {...vikunjaPage(x),coverage:'first-project-page-at-most-20-plus-saved-filters'};
 }
 if(id==='kopia.snapshots-summary'){
  if(typeof x!=='string')throw new Error('invalid summary');
  const m=/^PASS kopia snapshot-summary: (\d{1,7}) entries returned \(at most one per source, not total snapshots\); source details suppressed\s*$/.exec(x);
  if(!m||!bounded(Number(m[1])))throw new Error('invalid summary');
  return {returned:Number(m[1]),coverage:'at-most-one-per-source'};
 }
 if(id==='radicale.collections-summary'&&validRecord(x,['check','state','calendars','addressbooks'])&&x.check==='scoped-dav-collections'&&x.state==='passed'&&bounded(x.calendars)&&bounded(x.addressbooks))return {calendars:x.calendars,addressbooks:x.addressbooks};
 if(id==='ntfy.latest-summary'&&validRecord(x,['check','state','latest_message_available'])&&x.check==='protected-topic-read'&&x.state==='passed'&&typeof x.latest_message_available==='boolean')return {latest_message_available:x.latest_message_available};
 if(id==='netbird.peers-summary'){
  if(!Array.isArray(x)||x.length>1000||x.some(p=>!p||typeof p!=='object'||Array.isArray(p)||typeof p.connected!=='boolean'))throw new Error('invalid peers');
  return {returned:x.length,connected:x.filter(p=>p.connected).length,coverage:'returned-peers-only'};
 }
 if(id==='adguard.protection-summary'){
  if(!x||typeof x!=='object'||Array.isArray(x)||typeof x.protection_enabled!=='boolean'||typeof x.running!=='boolean')throw new Error('invalid protection status');
  return {protection_enabled:x.protection_enabled,running:x.running};
 }
 if(['netbird.groups-summary','netbird.networks-summary','netbird.policies-summary','netbird.dns-zones-summary','adguard.rewrites-summary'].includes(id)){
  if(!Array.isArray(x)||x.length>1000||x.some(r=>!r||typeof r!=='object'||Array.isArray(r)))throw new Error('invalid collection');
  if(['netbird.policies-summary','netbird.dns-zones-summary'].includes(id)){
   if(x.some(r=>typeof r.enabled!=='boolean'))throw new Error('invalid enabled state');
   return {returned:x.length,enabled:x.filter(r=>r.enabled).length,coverage:'returned-items-only'};
  }
  return {returned:x.length,coverage:'returned-items-only'};
 }
 if(id==='adguard.filtering-summary'){
  if(!x||typeof x.enabled!=='boolean'||!Array.isArray(x.filters)||x.filters.length>1000||x.filters.some(r=>!r||typeof r.enabled!=='boolean')||!Array.isArray(x.user_rules)||x.user_rules.length>100000)throw new Error('invalid filtering status');
  return {enabled:x.enabled,filters:x.filters.length,enabled_filters:x.filters.filter(r=>r.enabled).length,user_rules:x.user_rules.length};
 }
 if(id==='adguard.statistics-summary'){
  const count=n=>Number.isSafeInteger(n)&&n>=0;
  if(!x||!count(x.num_dns_queries)||!count(x.num_blocked_filtering)||x.num_blocked_filtering>x.num_dns_queries||!['hours','days'].includes(x.time_units))throw new Error('invalid statistics');
  return {dns_queries:x.num_dns_queries,blocked_filtering:x.num_blocked_filtering,series_unit:x.time_units,coverage:'server-configured-statistics-window'};
 }
 if(id==='authentik.account-check'&&validRecord(x,['check','state'])&&x.check==='authenticated-service-account'&&x.state==='passed')return {authenticated_service_account:true};
 throw new Error('invalid owner response');
}
export function createSummaryFixture({allowed,read}){
 if(!Array.isArray(allowed)||!allowed.length||new Set(allowed).size!==allowed.length||allowed.some(id=>!own(OPS,id))||typeof read!=='function')throw new TypeError('invalid exact scope');
 const permit=new Set(allowed),registry=new CapabilityRegistry();
 for(const id of allowed)registry.register({id,version:'1.0.0',owner:OPS[id].owner,kind:'tool',access:'read',scopes:[id+'.read'],classification:'sensitive',timeoutMs:25000,maxOutputBytes:512});
 return createMcpFixture({registry,context:{actor:'local-os-owner',tenant:'local-only',authenticated:true,scopes:allowed.map(id=>id+'.read')},authorize:(_a,c)=>permit.has(c.id)&&OPS[c.id].owner===c.owner,maxConcurrent:1,
  invoke:async(c,_a,{signal})=>{
   if(!permit.has(c.id)||signal.aborted)throw new Error('denied');
   const raw=await read(c.id,signal);
   if(signal.aborted)throw new Error('cancelled');
   return JSON.stringify({service:c.owner,operation:c.id,mode:'owner-local',...project(c.id,raw)});
  }});
}
function executable(name='gc-services'){
 if(!['gc-services','gc-netbird'].includes(name))throw new Error('unsafe executable');
 const p=join(homedir(),'.local','bin',name),s=lstatSync(p);
 if(!s.isFile()||s.isSymbolicLink()||s.uid!==process.getuid()||(s.mode&(name==='gc-netbird'?0o022:0o077))!==0||!(s.mode&0o100)||realpathSync(p)!==p)throw new Error('unsafe executable');
 return p;
}
export async function ownerRead(id,signal){
 const command=ownerCommand(id);
 if(signal.aborted)throw new Error('cancelled');
 const exe=executable(command.exe);
 const root=join(homedir(),'.local','share','goreecloud'),st=lstatSync(root);
 if(!st.isDirectory()||st.uid!==process.getuid()||(st.mode&0o777)!==0o700||realpathSync(root)!==root)throw new Error('unsafe temporary root');
 const dir=mkdtempSync(join(root,'summary-'));chmodSync(dir,0o700);
 const output=join(dir,'response.json');
 try{
  const args=command.file?[...command.args,'--output',output]:command.args;
  const raw=await new Promise((resolve,reject)=>{
   const child=spawn(exe,args,{shell:false,stdio:['ignore','pipe','ignore'],cwd:homedir(),env:{HOME:homedir(),PATH:'/usr/local/bin:/usr/bin:/bin',LANG:'C.UTF-8'}});
   let data=Buffer.alloc(0),invalid=false,settled=false;
   const stop=()=>{invalid=true;child.kill('SIGKILL');};
   const timer=setTimeout(stop,20000);
   const finish=(err)=>{if(settled)return;settled=true;clearTimeout(timer);signal.removeEventListener('abort',stop);err?reject(new Error('owner unavailable')):resolve(data);};
   signal.addEventListener('abort',stop,{once:true});if(signal.aborted)stop();
   child.stdout.on('data',chunk=>{if(invalid)return;if(data.length+chunk.length>4096){stop();return;}data=Buffer.concat([data,chunk]);});
   child.stdout.once('error',stop);
   child.once('error',()=>finish(true));child.once('close',code=>finish(invalid||signal.aborted||code!==0));
  });
  if(signal.aborted)throw new Error('cancelled');
  if(command.file){
   const s=lstatSync(output);
   if(!s.isFile()||s.uid!==process.getuid()||(s.mode&0o777)!==0o600||s.nlink!==1||s.size>8*1024*1024)throw new Error('invalid private output');
   return JSON.parse(readFileSync(output,'utf8'));
  }
  const text=new TextDecoder('utf-8',{fatal:true}).decode(raw);
  return id==='kopia.snapshots-summary'?text:JSON.parse(text);
 }finally{rmSync(dir,{recursive:true,force:true});}
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
 try{
  if(typeof process.getuid!=='function'||process.getuid()===0||process.argv.length!==4||process.argv[2]!=='--allow')throw new Error('explicit scope required');
  await serve(process.stdin,process.stdout,createSummaryFixture({allowed:process.argv[3].split(','),read:ownerRead}));
 }catch{process.stderr.write('Owner-local summary refused or unavailable.\n');process.exitCode=1;}
}
