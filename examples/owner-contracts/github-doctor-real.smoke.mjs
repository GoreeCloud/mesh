// Exact draft doctor schema smoke; fixed synthetic metadata only.
import {execFileSync} from 'node:child_process';
import {readFileSync,mkdtempSync,rmSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {tmpdir} from 'node:os';
import {resolve,join} from 'node:path';
import assert from 'node:assert/strict';
import {GITHUB_DOCTOR_CONTRACT,projectGithubDoctorReceipt} from './github-doctor.mjs';
if(process.argv.length!==3)throw Error('Reviewed github.py required');
const path=resolve(process.argv[2]),raw=readFileSync(path);
assert.equal(createHash('sha1').update('blob '+raw.length+'\0').update(raw).digest('hex'),GITHUB_DOCTOR_CONTRACT.sourceBlob);
const dir=mkdtempSync(join(tmpdir(),'ucli-github-doctor-fixture-'));
try {
 const code="import sys,runpy,json,stat\nfrom unittest.mock import patch\nfrom types import SimpleNamespace\nm=runpy.run_path(sys.argv[1]); f=m['doctor']; g=f.__globals__\nready=sys.argv[2]=='true'\nwith patch.object(g['sys'],'platform','linux' if ready else 'unsupported'), patch.object(g['Path'],'lstat',lambda p: SimpleNamespace(st_mode=(stat.S_IFREG if str(p)=='/usr/bin/gh' else stat.S_IFDIR)|0o755,st_uid=0)), patch.object(g['os'],'access',return_value=True):\n print(json.dumps(f(),indent=2))";
 for(const ready of [true,false]){
  const result=execFileSync('/usr/bin/python3',['-I','-B','-c',code,path,String(ready)],
    {encoding:'utf8',timeout:5000,maxBuffer:512,cwd:dir,env:{PATH:'/usr/bin:/bin',LC_ALL:'C.UTF-8',HOME:dir}});
  assert.equal(projectGithubDoctorReceipt(result),ready?'ok':'degraded');
 }
 console.log('PASS exact pinned draft doctor synthetic ready/not-ready schema');
}finally{rmSync(dir,{recursive:true,force:true});}
