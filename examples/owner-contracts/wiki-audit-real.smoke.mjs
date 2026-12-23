// Opt-in synthetic smoke against independently pinned UCLI source, no private data.
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdtempSync,mkdirSync,writeFileSync,rmSync,readFileSync,realpathSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {tmpdir} from 'node:os';
import {join,isAbsolute} from 'node:path';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createWikiAuditFixtureAdapter,WIKI_AUDIT_CONTRACT} from './wiki-audit.mjs';
assert.equal(process.argv.length,3);
assert.ok(isAbsolute(process.argv[2]));
const source=realpathSync(process.argv[2]);
const revision=spawnSync('git',['-C',source,'rev-parse','HEAD'],{encoding:'utf8',timeout:2000,maxBuffer:1024});
assert.equal(revision.status,0);assert.equal(revision.stdout.trim(),WIKI_AUDIT_CONTRACT.sourceRef);
const clean=spawnSync('git',['-C',source,'status','--porcelain','--untracked-files=all'],{encoding:'utf8',timeout:3000,maxBuffer:4096});
assert.equal(clean.status,0);assert.equal(clean.stdout,'');
const dir=mkdtempSync(join(tmpdir(),'mesh-wiki-audit-'));
try {
  const root=join(dir,'root'),manifest=join(dir,'manifest.json');
  mkdirSync(join(root,'wiki'),{recursive:true,mode:0o700});
  const text='# Synthetic wiki\n',doc=join(root,'wiki','index.md');
  writeFileSync(doc,text,{mode:0o600});
  writeFileSync(manifest,JSON.stringify({schema_version:1,files:{'wiki/index.md':createHash('sha256').update(text).digest('hex')}}),{mode:0o600});
  let granted=false,calls=0;
  const id=WIKI_AUDIT_CONTRACT.capability;
  const adapter=createWikiAuditFixtureAdapter({permit:()=>granted,privacyPermit:()=>true,securityPermit:()=>true,transport:()=>{
    calls++;
    const r=spawnSync('/usr/bin/python3',['-I','-B','-c','import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_module("ucli",run_name="__main__")',source,'wiki','audit',root,manifest],
      {cwd:dir,env:{HOME:dir,PATH:'/usr/bin:/bin',LANG:'C.UTF-8'},encoding:'utf8',timeout:5000,maxBuffer:2048});
    if(r.error || ![0,1].includes(r.status) || r.stderr)throw Error('unavailable');
    return r.stdout;
  }});
  const harness=createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},adapters:{[id]:adapter},meshPermit:()=>true,timeoutMs:1000});
  const read=()=>harness.read({actor:'fixture.reader',capabilityId:id});
  assert.equal((await read()).error.code,'denied');assert.equal(calls,0);
  granted=true;assert.equal((await read()).data.state,'ok');
  writeFileSync(doc,'# Changed synthetic wiki\n');assert.equal((await read()).data.state,'degraded');
  assert.equal(readFileSync(doc,'utf8'),'# Changed synthetic wiki\n');
  writeFileSync(doc,text);assert.equal((await read()).data.state,'ok');
  granted=false;assert.equal((await read()).error.code,'denied');assert.equal(calls,3);
  console.log('PASS actual pinned UCLI synthetic audit, drift, recovery, denied access; no private files');
} finally {rmSync(dir,{recursive:true,force:true});}
