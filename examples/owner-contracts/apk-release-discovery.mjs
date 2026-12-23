// SPDX-License-Identifier: Apache-2.0
// Offline release discovery contract, not a GitHub client or deployment authority.
// Trusted host must independently obtain policy and complete source/run snapshots.
const hex=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
const sha=s=>typeof s==='string'&&/^[a-f0-9]{40}$/.test(s);
const label=s=>typeof s==='string'&&/^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$/.test(s)&&!s.includes('..');
const repo=s=>typeof s==='string'&&/^GoreeCloud\/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$/.test(s)&&!s.includes('..');
const branch=s=>typeof s==='string'&&/^[A-Za-z0-9][A-Za-z0-9_./-]{0,127}$/.test(s)&&!s.includes('..')&&!s.includes('//');
const workflow=s=>typeof s==='string'&&/^\.github\/workflows\/[A-Za-z0-9][A-Za-z0-9_.-]{0,100}\.ya?ml$/.test(s)&&!s.includes('..');
const id=n=>Number.isSafeInteger(n)&&n>0;
const shape=(o,k)=>o!==null&&typeof o==='object'&&!Array.isArray(o)&&Object.keys(o).length===k.length&&k.every(x=>Object.hasOwn(o,x));
const req=(v)=>{if(!v)throw Error('invalid-discovery-input');};
const channel=new Set(['alpha','beta','development','debug','rc','stable']);
function parse(raw,limit){
 req(typeof raw==='string'&&Buffer.byteLength(raw,'utf8')<=limit);
 const x=JSON.parse(raw);req(JSON.stringify(x)===raw);return x;
}
export function reviewReleaseDiscovery(policyJson,snapshotJson){
 try{
 const p=parse(policyJson,16384),s=parse(snapshotJson,262144);
 req(shape(p,['schema','repository','branch','sourceCommit','channel','artifactName','requiredWorkflows'])&&p.schema===1&&repo(p.repository)&&branch(p.branch)&&sha(p.sourceCommit)&&channel.has(p.channel)&&label(p.artifactName)&&Array.isArray(p.requiredWorkflows)&&p.requiredWorkflows.length>=1&&p.requiredWorkflows.length<=12&&p.requiredWorkflows.every(workflow)&&new Set(p.requiredWorkflows).size===p.requiredWorkflows.length);
 req(shape(s,['schema','repository','inventoryComplete','runsComplete','artifacts','runs'])&&s.schema===1&&s.repository===p.repository&&typeof s.inventoryComplete==='boolean'&&typeof s.runsComplete==='boolean'&&Array.isArray(s.artifacts)&&s.artifacts.length<=100&&Array.isArray(s.runs)&&s.runs.length<=100);
 const artifacts=new Set(),runs=new Map();
 for(const r of s.runs){
  req(shape(r,['id','repository','headSha','headBranch','path','status','conclusion','attempt'])&&id(r.id)&&r.repository===p.repository&&sha(r.headSha)&&branch(r.headBranch)&&workflow(r.path)&&['completed','queued','in_progress','waiting','requested','pending'].includes(r.status)&&[null,'success','failure','cancelled','skipped','timed_out','neutral','action_required','stale','startup_failure'].includes(r.conclusion)&&id(r.attempt)&&!runs.has(r.id));
  runs.set(r.id,r);
 }
 for(const a of s.artifacts){
  req(shape(a,['id','name','sha256','sizeBytes','expired','runId','headSha','headBranch'])&&id(a.id)&&label(a.name)&&hex(a.sha256)&&id(a.sizeBytes)&&a.sizeBytes<=268435456&&typeof a.expired==='boolean'&&id(a.runId)&&sha(a.headSha)&&branch(a.headBranch)&&!artifacts.has(a.id));
  artifacts.add(a.id);
 }
 const global=[];
 if(!s.inventoryComplete)global.push('artifact-inventory-incomplete');
 if(!s.runsComplete)global.push('workflow-inventory-incomplete');
 const matches=s.artifacts.filter(a=>a.name===p.artifactName&&a.headSha===p.sourceCommit&&a.headBranch===p.branch);
 if(matches.length!==1)global.push(matches.length?'ambiguous-artifact':'artifact-not-found');
 for(const path of p.requiredWorkflows){
  const matching=s.runs.filter(r=>r.headSha===p.sourceCommit&&r.headBranch===p.branch&&r.path===path);
  // Never infer a winning retry by list order, timestamp, ID or attempt number.
  if(matching.length!==1){global.push(matching.length?'ambiguous-required-workflow':'required-workflow-missing');continue;}
  if(matching[0].status!=='completed'||matching[0].conclusion!=='success')global.push('required-workflow-not-successful');
 }
 if(matches.length===1){
  const a=matches[0],r=runs.get(a.runId);
  if(a.expired)global.push('artifact-expired');
  if(!r||r.headSha!==a.headSha||r.headBranch!==a.headBranch||!p.requiredWorkflows.includes(r.path)||r.status!=='completed'||r.conclusion!=='success')global.push('artifact-run-unqualified');
 }
 const blocked=[...new Set(global)];
 return {schema:1,status:blocked.length?'blocked':'download-review-required',reasons:blocked,candidate:blocked.length?null:{artifactId:matches[0].id,archiveSha256:matches[0].sha256,sizeBytes:matches[0].sizeBytes,sourceCommit:p.sourceCommit,channel:p.channel},execution:'none',writeEnabled:false};
 }catch{return {schema:1,status:'blocked',reasons:['invalid-discovery-input'],candidate:null,execution:'none',writeEnabled:false};}
}
