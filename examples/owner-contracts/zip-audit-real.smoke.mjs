// Connect the Mesh fixture adapter to the exact protected CLI in a private scratch.
import assert from 'node:assert/strict';
import {execFileSync, spawnSync} from 'node:child_process';
import {chmodSync, mkdtempSync, rmSync} from 'node:fs';
import {join, resolve} from 'node:path';
import {tmpdir} from 'node:os';
import {createSyntheticHarness, CONTRACT_VERSION} from '../synthetic/harness.mjs';
import {createZipAuditFixtureAdapter, ZIP_AUDIT_CONTRACT} from './zip-audit.mjs';

if (process.argv.length!==3 || process.getuid?.()===0) throw Error('nonroot reviewed UCLI checkout required');
const source=resolve(process.argv[2]);
const id=ZIP_AUDIT_CONTRACT.capability;
const git=(...args)=>execFileSync('/usr/bin/git',['-C',source,...args],{
  encoding:'utf8', timeout:10000, maxBuffer:8192, env:{PATH:'/usr/bin:/bin', LC_ALL:'C'},
}).trim();
assert.equal(git('rev-parse','HEAD'), ZIP_AUDIT_CONTRACT.sourceRef);
assert.equal(git('rev-parse','HEAD:ucli'), ZIP_AUDIT_CONTRACT.sourceTree);
assert.equal(git('status','--porcelain','--untracked-files=all','--ignored=matching','--','ucli'), '');
const root=mkdtempSync(join(tmpdir(),'ucli-zip-mesh-fixture-'));
chmodSync(root,0o700);
try {
  const env={PATH:'/usr/bin:/bin', LC_ALL:'C.UTF-8', HOME:root};
  const fixtures=['acceptable.zip','declared-warning.zip'];
  execFileSync('/usr/bin/python3',['-I','-B','-c',
    'import pathlib,sys,zipfile; p=pathlib.Path(sys.argv[1]); a,b=sys.argv[2:];\n'+
    'with zipfile.ZipFile(p/a,"w") as z: z.writestr("synthetic.txt", "test")\n'+
    'with zipfile.ZipFile(p/b,"w") as z: z.writestr("NUL.txt", "test")',
    root,...fixtures],{cwd:root,env,timeout:10000,maxBuffer:4096});
  const now='2026-12-07T19:00:00.000Z';
  for (const [index, state] of ['ok','degraded'].entries()) {
    const archive=join(root, fixtures[index]);  // Never gets a caller argument.
    let calls=0;
    const h=createSyntheticHarness({
      manifest:{schema_version:CONTRACT_VERSION, environment:'synthetic-local-only',
        capabilities:[{id,owner:'ucli',version:'0.0.1-fixture',operation:'status.read',
          sensitivity:'synthetic',evidence_status:'prototype'}]},
      adapters:{[id]: createZipAuditFixtureAdapter({
        transport:({tool})=>{
          assert.equal(tool,id);
          calls++;
          const r=spawnSync('/usr/bin/python3',['-I','-B','-c',
            'import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_module("ucli",run_name="__main__")',
            source,'file','zip-audit',archive],{cwd:root,env,encoding:'utf8',timeout:10000,maxBuffer:4096});
          if (r.error || r.status!==index || r.stderr) throw Error('fixed CLI fixture failed');
          return r.stdout;
        },
        permit:()=>true, privacyPermit:()=>true, securityPermit:()=>true, clock:()=>now,
      })},
      meshPermit:()=>true, timeoutMs:1000,
    });
    const result=await h.read({actor:'fixture.reader',capabilityId:id,operation:'status.read'});
    assert.deepEqual(result.data,{state,observed_at:now});
    assert.equal(calls,1);
  }
  console.log('PASS exact-source UCLI ZIP metadata fixtures through Mesh');
} finally {
  // Only removes the freshly created synthetic workspace.
  rmSync(root,{recursive:true,force:true});
}
