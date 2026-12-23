// SPDX-License-Identifier: Apache-2.0
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,writeFileSync,chmodSync,symlinkSync,rmSync,realpathSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import {parseApkObservation as parse,compareObservedApks as compare,inspectStagedApk as inspect} from './apk-replacement-collector.mjs';
const h=c=>c.repeat(64);
const b="package: name='com.goreecloud.fixture' versionCode='2' versionName='0.2'\nsdkVersion:'26'\nnative-code: 'arm64-v8a' 'x86_64'\n";
const c="Verifies\nVerified using v2 scheme (APK Signature Scheme v2): true\nNumber of signers: 1\nSigner #1 certificate SHA-256 digest: "+h('c')+"\n";
const m="E: manifest (line=1)\n A: android:versionCode(0x0101021b)=(type 0x10)0x2\n E: application (line=3)\n";
const obs=(v=2,d='b',s='c')=>parse(b.replace("versionCode='2'","versionCode='"+v+"'"),c.replace(h('c'),h(s)),m,h(d));
test('observed identity and SDK/ABI',()=>assert.deepEqual(obs(),{identity:{package:'com.goreecloud.fixture',versionCode:2,sha256:h('b'),signer:h('c')},minSdk:26,abis:['arm64-v8a','x86_64']}));
for(const [label,bad,cert,manifest] of [
 ['duplicate package',b+b,c,m],['non-gc package',b.replace('com.goreecloud','com.other'),c,m],['version zero',b.replace("Code='2'","Code='0'"),c,m],['invalid SDK',b.replace("'26'","'0'"),c,m],
 ['no ABI',b.replace(/native-code:.*/,'') ,c,m],['unknown ABI',b.replace('x86_64','unknown'),c,m],['duplicate ABI',b.replace('x86_64','arm64-v8a'),c,m],
 ['multiple signers',b,c.replace('signers: 1','signers: 2'),m],['duplicate signer',b,c+c,m],
 ['rotated signer beside the first',b,c+'Signer (minSdkVersion=33, maxSdkVersion=2147483647) certificate SHA-256 digest: '+h('d')+'\n',m],
 ['rotated signer only',b,c.replace('Signer #1','Signer (minSdkVersion=33, maxSdkVersion=2147483647)'),m],
 ['source stamp signer',b,c+'Source Stamp Signer certificate SHA-256 digest: '+h('d')+'\n',m],
 ['v1 only',b,c.replace('v2 scheme','v1 scheme'),m],['not verified',b,c.replace('Verifies','DOES NOT VERIFY'),m],
 ['split manifest',b,c,m+' A: split="config"'],['required split',b,c,m+' A: android:isSplitRequired(0x123)=true'],['major version',b,c,m+' A: android:versionCodeMajor(0x123)=1'],['missing manifest',b,c,''],['oversize',b+' '.repeat(1048577),c,m]
]) test(label,()=>assert.throws(()=>parse(bad,cert,manifest,h('b'))));
test('candidate remains review-only and no qualification flags invented',()=>{const r=compare(obs(1,'a'),obs(),'com.goreecloud.fixture',h('c'));assert.equal(r.status,'observed-review-required');assert.equal(r.writeEnabled,false);assert.ok(Object.values(r.evidence).every(x=>x===false));});
test('signer mismatch',()=>assert.ok(compare(obs(1,'a'),obs(2,'b','e'),'com.goreecloud.fixture',h('c')).reasons.includes('signer-mismatch')));
test('wrong package pin',()=>assert.ok(compare(obs(1,'a'),obs(),'com.goreecloud.other',h('c')).reasons.includes('package-mismatch')));
test('downgrade',()=>assert.ok(compare(obs(3,'a'),obs(),'com.goreecloud.fixture',h('c')).reasons.includes('downgrade')));
test('same code different bytes',()=>assert.ok(compare(obs(2,'a'),obs(),'com.goreecloud.fixture',h('c')).reasons.includes('same-code-different-bytes')));
test('same exact APK',()=>assert.equal(compare(obs(),obs(),'com.goreecloud.fixture',h('c')).status,'already-matched'));
test('staging checks fail before SDK invocation',()=>{const w=realpathSync(mkdtempSync(join(tmpdir(),'gc-apk-fixture-')));try{const p=join(w,'a.apk');writeFileSync(p,'fixture',{mode:0o600});const d=createHash('sha256').update('fixture').digest('hex');
 assert.throws(()=>inspect(p,h('a'),w),/digest-mismatch/);
 chmodSync(p,0o644);assert.throws(()=>inspect(p,d,w),/invalid-staged-file/);chmodSync(p,0o600);
 const q=join(w,'link.apk');symlinkSync(p,q);assert.throws(()=>inspect(q,d,w),/noncanonical-path/);
 chmodSync(w,0o755);assert.throws(()=>inspect(p,d,w),/nonprivate-staging/);chmodSync(w,0o700);
 }finally{rmSync(w,{recursive:true,force:true});}});
