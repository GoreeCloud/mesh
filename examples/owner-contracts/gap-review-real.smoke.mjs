// Actual source smoke; run only with a private, quiescent reviewed source tree.
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdtempSync,rmSync,readFileSync,readdirSync,lstatSync,realpathSync,writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {tmpdir} from 'node:os';
import {join,isAbsolute} from 'node:path';
import {createSyntheticHarness,CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createGapReviewFixtureAdapter,GAP_REVIEW_CONTRACT} from './gap-review.mjs';
assert.equal(process.argv.length,3);
assert.ok(isAbsolute(process.argv[2]));
const source=realpathSync(process.argv[2]);
const expected={
  "__init__.py": "609226bc51ab28bf3ad1671dbc764972fa7695b6",
  "__main__.py": "13be635566e79adccc98892cc67a44e636908b35",
  "activation.py": "b7f00cf0cec94e52bbd538ddfb06acb97f4cd53f",
  "artifact_selection.py": "3756b519d734065f3f6f9d176543b827f303946e",
  "cli.py": "28109c2bbe03fadcd44ceb9599f9419371f666d7",
  "credential.py": "d52c4a539e53d5f3deaa00f82efe82f3f0dc20fc",
  "crypto.py": "3c073f0fc0f36347720c18f632c55439bb4ec539",
  "crypto_native.py": "12856369ef6fe92e55a709f71e3a7053c3883335",
  "files.py": "d40ca78bb7ae819c60012f92a7cd4a7edca2b151",
  "fleet.py": "ed3bcc513a064351a989cda7ee6cd5c78d1e97a0",
  "fleet_signature.py": "05dc3e6d5bbad9462ffc62617defe24ec0eff441",
  "gap_review.py": "553ddd5ec1286993d513318cbb4ca9ca9fc205ac",
  "headless.py": "b8ac73b39e765d477b5b6317a868d9824c802add",
  "launcher_rehearsal.py": "76442203720a2fec63da60e52f5ab3bcf4013e21",
  "managed_launcher.py": "530bc9b25a487ede7c1620ed8f7cd8689c420498",
  "manifest.py": "6af3cd6aa0004132b4a894444fac5a6d8170e551",
  "modules.py": "dd5ccf340f10bb38d823f1c37ea4c25967f2c54a",
  "native_guard.py": "f8cae3bd7b0b9c651ead7272e641152e3f42fe96",
  "registry.py": "ed0e9e5a75cc76c657ee127563153f3e05861e84",
  "runtime_guard.py": "42f4a6775efe250706a78f90f16c119e398b7f6e",
  "selection.py": "7ef28a0dc0effb77641b322704168a9c1508d862",
  "signed_lifecycle.py": "c3d41fd5893f0bbd709b995cdf7d87a42ce64b22",
  "signed_managed_launcher.py": "ccbe5ab75fe7e7823a6b491b148f49136e6aa91b",
  "ssh_guard.py": "ad647e5df9212cfd250f86a2c9115a87a2d5a429",
  "system.py": "173228113ddc5b878f96226b3bc6bab0b7b03dbd",
  "text.py": "0c0c5b864da4dc8b462409898ca5a7dd84e009b7",
  "wiki.py": "c8cc45ba6e607c8a13d109471d8c678ea5553f13",
  "zip_audit.py": "cf1667e6469d38688704e9d957956b0093ace87b"
};
const pkg=join(source,'ucli');assert.ok(lstatSync(pkg).isDirectory());
assert.deepEqual(readdirSync(pkg).sort(),Object.keys(expected).sort());
for(const [name,sha] of Object.entries(expected)){
  const file=join(pkg,name),s=lstatSync(file);assert.ok(s.isFile()&&s.size<=65536);
  const bytes=readFileSync(file);
  assert.equal(createHash('sha1').update('blob '+bytes.length+'\0').update(bytes).digest('hex'),sha);
}
const dir=mkdtempSync(join(tmpdir(),'mesh-gap-review-'));
try{
  const fixture={schema_version:1,gaps:[{
    gap_id:'GC-SYNTHETIC-01',owner:'Synthetic product',requirement:'Synthetic capability',
    impact:'Synthetic workflow unavailable',evidence:['Fixture observation'],
    acceptance:['Fixture check'],dependencies:[],status:'in-progress',
    work_refs:['github:GoreeCloud/example#1'],blocker:null,fallback:null,
    completion_evidence:[],mips:Object.fromEntries(['ui','mesh','identity','open-sync','wardveil','goreeshield'].map(x=>[x,'pending']))
  }]};
  const path=join(dir,'synthetic.json'),bytes=Buffer.from(JSON.stringify(fixture));
  writeFileSync(path,bytes,{flag:'wx',mode:0o600});
  const digest=createHash('sha256').update(bytes).digest('hex');
  let granted=false,available=true,calls=0;
  const id=GAP_REVIEW_CONTRACT.capability;
  const adapter=createGapReviewFixtureAdapter({permit:()=>granted,privacyPermit:()=>true,securityPermit:()=>true,transport:()=>{
    calls++;if(!available)throw Error('unavailable');
    const r=spawnSync('/usr/bin/python3',['-I','-B','-c','import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_module("ucli",run_name="__main__")',source,'capability','review-gaps',path,digest],
      {cwd:dir,env:{HOME:dir,PATH:'/usr/bin:/bin',LANG:'C.UTF-8'},encoding:'utf8',timeout:5000,maxBuffer:2048});
    if(r.error||r.status!==0||r.stderr)throw Error('unavailable');
    return r.stdout;
  }});
  const h=createSyntheticHarness({manifest:{schema_version:CONTRACT_VERSION,environment:'synthetic-local-only',capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',sensitivity:'synthetic',evidence_status:'prototype'}]},adapters:{[id]:adapter},meshPermit:()=>true,timeoutMs:1000});
  const read=()=>h.read({actor:'fixture.reader',capabilityId:id});
  assert.equal((await read()).error.code,'denied');assert.equal(calls,0);
  granted=true;assert.equal((await read()).data.state,'ok');
  available=false;assert.equal((await read()).error.code,'unavailable');
  available=true;assert.equal((await read()).data.state,'ok');
  granted=false;assert.equal((await read()).error.code,'denied');assert.equal(calls,3);
  assert.deepEqual(readFileSync(path),bytes);
  console.log('PASS exact protected UCLI synthetic gap review, denial, outage and recovery; no private input or provider access');
}finally{rmSync(dir,{recursive:true,force:true});}
