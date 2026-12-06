// Owner-local synthetic exact-source smoke. Never passed a live workspace.
import {execFileSync} from 'node:child_process';
import {mkdtempSync,chmodSync,writeFileSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {resolve,join} from 'node:path';
import assert from 'node:assert/strict';
import {FLEET_SELECTION_CONTRACT,projectFleetReceipt} from './fleet-selection.mjs';
if(process.argv.length!==3)throw Error('reviewed UCLI checkout required');
const source=resolve(process.argv[2]);
const git=(...args)=>execFileSync('/usr/bin/git',['-C',source,...args],{encoding:'utf8',timeout:10000}).trim();
assert.equal(git('rev-parse','HEAD'),FLEET_SELECTION_CONTRACT.sourceRef);
assert.equal(git('rev-parse','HEAD:ucli'),FLEET_SELECTION_CONTRACT.sourceTree);
assert.equal(git('status','--porcelain','--untracked-files=all','--','ucli'),'');
const root=mkdtempSync(join(tmpdir(),'ucli-fleet-selection-fixture-'));
chmodSync(root,0o700);
try{
 const ref=c=>({approval_sha256:c.repeat(64),slot:c.repeat(40)});
 for(const [state,expected] of [[null,'degraded'],[{active:ref('a'),previous:null,schema_version:1},'degraded'],[{active:ref('a'),previous:ref('b'),schema_version:1},'ok']]){
  if(state!==null)writeFileSync(join(root,'selection.json'),JSON.stringify(state)+'\n',{mode:0o600});
  const raw=execFileSync('/usr/bin/python3',['-I','-B','-c','import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_module("ucli",run_name="__main__")',source,'fleet','selection',root],{encoding:'utf8',timeout:10000,maxBuffer:4096,env:{PATH:'/usr/bin:/bin',LC_ALL:'C.UTF-8',HOME:root}});
  assert.equal(projectFleetReceipt(raw),expected);
 }
 console.log('PASS three exact-source synthetic selection receipts');
}finally{rmSync(root,{recursive:true,force:true});}
