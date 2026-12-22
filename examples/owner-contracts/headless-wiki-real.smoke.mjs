// Exact protected UCLI command with a disposable fictional helper, never real OpenCloud.
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdtempSync,mkdirSync,writeFileSync,rmSync,realpathSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {tmpdir} from 'node:os';
import {join,isAbsolute} from 'node:path';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createHeadlessWikiFixtureAdapter,HEADLESS_WIKI_CONTRACT} from './headless-wiki.mjs';
assert.equal(process.argv.length,3);assert.ok(isAbsolute(process.argv[2]));
const source=realpathSync(process.argv[2]);
const revision=spawnSync('git',['-C',source,'rev-parse','HEAD'],{encoding:'utf8',timeout:2000,maxBuffer:1024});
assert.equal(revision.status,0);assert.equal(revision.stdout.trim(),HEADLESS_WIKI_CONTRACT.sourceRef);
const clean=spawnSync('git',['-C',source,'status','--porcelain','--untracked-files=all'],{encoding:'utf8',timeout:3000,maxBuffer:4096});
assert.equal(clean.status,0);assert.equal(clean.stdout,'');
const dir=mkdtempSync(join(tmpdir(),'mesh-headless-wiki-'));
const digest=raw=>createHash('sha256').update(raw).digest('hex');
try {
 const bin=join(dir,'.local','bin');mkdirSync(bin,{recursive:true,mode:0o700});
 const helper=join(bin,'gc-services'),manifest=join(dir,'manifest.json'),config=join(dir,'config.json'),doc=join(dir,'synthetic.md'),outage=join(dir,'outage');
 const text='# Synthetic wiki\n[Authority](../../Directive.md)\n';
 const script=`#!/usr/bin/env python3
import hashlib,json,os,pathlib,sys
home=pathlib.Path(os.environ['HOME'])
if sys.argv[1:]==['--version']:
 print('gc-services 0.3.10');sys.exit(0)
assert not any(k in os.environ for k in ('DISPLAY','WAYLAND_DISPLAY','DBUS_SESSION_BUS_ADDRESS'))
assert len(sys.argv)==8 and sys.argv[1:3]==['transfer','opencloud']
op,flag,path,flag2,output=sys.argv[3:]
assert flag=='--path' and flag2=='--output' and op in ('list','snapshot')
root='/dav/spaces/synthetic/GoreeCloud'
assert path==root or path.startswith(root+'/')
if (home/'outage').exists():sys.exit(1)
rel=path[len(root):].lstrip('/')
p=pathlib.Path(output);assert not p.exists()
if op=='list':
 rows={'':[('AI-OS','folder'),('Directive.md','file')],'AI-OS':[('CORE','folder')],'AI-OS/CORE':[('INDEX.md','file')]}[rel]
 p.write_text(json.dumps({'entries':[{'name':n,'type':t} for n,t in rows],'depth':1,'count':len(rows)}))
 print('verified listing')
else:
 assert rel=='AI-OS/CORE/INDEX.md'
 raw=(home/'synthetic.md').read_bytes();p.write_bytes(raw)
 print(json.dumps({'etag':'fixture','file_id':'fixture','sha256':hashlib.sha256(raw).hexdigest(),'size':len(raw)}))
`;
 writeFileSync(helper,script,{mode:0o700});writeFileSync(doc,text,{mode:0o600});
 const manifestText=JSON.stringify({schema_version:1,files:{'AI-OS/CORE/INDEX.md':digest(text)}});
 writeFileSync(manifest,manifestText,{mode:0o600});
 writeFileSync(config,JSON.stringify({schema_version:1,dav_root:'/dav/spaces/synthetic/GoreeCloud',manifest,manifest_sha256:digest(manifestText),helper_sha256:digest(script)}),{mode:0o600});
 const run=expected=>{
  const r=spawnSync('/usr/bin/python3',['-I','-B','-c','import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_module("ucli",run_name="__main__")',source,'wiki','audit-opencloud',config],
    {cwd:dir,env:{HOME:dir,PATH:'/usr/bin:/bin',LANG:'C.UTF-8'},encoding:'utf8',timeout:10000,maxBuffer:2048});
  assert.equal(r.error,undefined);assert.equal(r.status,expected);assert.equal(r.stderr,'');return r.stdout;
 };
 // Produce fresh actual receipts in a synthetic owner process. The fixture
 // transport projects these receipts, not a remotely callable executable.
 const passed=run(0);writeFileSync(doc,'# Drift\n');const changed=run(1);
 writeFileSync(doc,text);writeFileSync(outage,'offline',{mode:0o600});const refused=run(1);
 rmSync(outage);const recovered=run(0);
 let raw=passed,allowed=false,calls=0;const id=HEADLESS_WIKI_CONTRACT.capability;
 const adapter=createHeadlessWikiFixtureAdapter({permit:()=>allowed,privacyPermit:()=>true,securityPermit:()=>true,transport:()=>{calls++;return raw;}});
 const h=createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},adapters:{[id]:adapter},meshPermit:()=>true,timeoutMs:1000});
 const read=()=>h.read({actor:'fixture.reader',capabilityId:id});
 assert.equal((await read()).error.code,'denied');assert.equal(calls,0);allowed=true;
 assert.equal((await read()).data.state,'ok');raw=changed;assert.equal((await read()).data.state,'degraded');
 raw=refused;assert.equal((await read()).error.code,'unavailable');raw=recovered;assert.equal((await read()).data.state,'ok');
 allowed=false;assert.equal((await read()).error.code,'denied');assert.equal(calls,4);
 console.log('PASS actual protected UCLI headless source with disposable helper: clean, drift, outage, recovery and denied projection');
} finally {rmSync(dir,{recursive:true,force:true});}
