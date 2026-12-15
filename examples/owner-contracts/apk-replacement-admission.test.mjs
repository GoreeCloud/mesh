// SPDX-License-Identifier: Apache-2.0
import test from 'node:test';
import assert from 'node:assert/strict';
import { assessApkReplacement as assess } from './apk-replacement-admission.mjs';
const h=c=>c.repeat(64), s=c=>c.repeat(40);
function fixture() {
 return {schema:1,owner:'GoreeCloud',target:{deviceRef:'synthetic-phone',profile:0,sdk:37,abi:'arm64-v8a'},
 baseline:{package:'com.goreecloud.synthetic',versionCode:1,sha256:h('a'),signer:h('c')},
 candidate:{identity:{package:'com.goreecloud.synthetic',versionCode:2,sha256:h('b'),signer:h('c')},channel:'development',sourceCommit:s('d'),minSdk:26,abis:['arm64-v8a']},
 pins:{package:'com.goreecloud.synthetic',signer:h('c'),sha256:h('b'),sourceCommit:s('d'),deviceRef:'synthetic-phone',profile:0},
 evidence:{deviceVerified:true,inventoryComplete:true,baselineVerified:true,artifactVerified:true,sourceQualified:true,securityReviewed:true,migrationReviewed:true,recoveryVerified:true}};
}
function check(change, status, reason) {
 const f=fixture(); change(f); const r=assess(JSON.stringify(f));
 assert.equal(r.status,status); assert.equal(r.execution,'none'); assert.equal(r.writeEnabled,false);
 if(reason) assert.ok(r.reasons.includes(reason),JSON.stringify(r));
}
test('qualified metadata only yields review, never installation',()=>check(()=>{},'ready-for-review'));
for (const channel of ['alpha','beta','development','debug','rc','stable']) test('channel '+channel,()=>check(x=>x.candidate.channel=channel,'ready-for-review'));
for (const gate of Object.keys(fixture().evidence)) test('missing '+gate,()=>check(x=>x.evidence[gate]=false,'blocked','missing-'+gate));
test('wrong package',()=>check(x=>x.candidate.identity.package='com.goreecloud.other','blocked','package-mismatch'));
test('wrong signer',()=>check(x=>x.candidate.identity.signer=h('e'),'blocked','signer-mismatch'));
test('baseline signer not pinned',()=>check(x=>x.baseline.signer=h('e'),'blocked','untrusted-signer'));
test('downgrade',()=>check(x=>{x.baseline.versionCode=3},'blocked','downgrade'));
test('same-code changed artifact',()=>check(x=>x.candidate.identity.versionCode=1,'blocked','same-code-different-bytes'));
test('same exact artifact',()=>check(x=>{x.candidate.identity.versionCode=1;x.candidate.identity.sha256=h('a');x.pins.sha256=h('a')},'already-matched'));
test('same bytes but contradictory version',()=>check(x=>{x.candidate.identity.sha256=h('a');x.pins.sha256=h('a')},'blocked','inconsistent-identity'));
test('artifact pin mismatch',()=>check(x=>x.pins.sha256=h('e'),'blocked','artifact-pin-mismatch'));
test('source pin mismatch',()=>check(x=>x.pins.sourceCommit=s('e'),'blocked','source-pin-mismatch'));
test('profile mismatch',()=>check(x=>x.target.profile=10,'blocked','target-pin-mismatch'));
test('device mismatch',()=>check(x=>x.target.deviceRef='other','blocked','target-pin-mismatch'));
test('SDK mismatch',()=>check(x=>x.candidate.minSdk=38,'blocked','device-incompatible'));
test('ABI mismatch',()=>check(x=>x.candidate.abis=['x86'],'blocked','device-incompatible'));
test('no native libraries allowed',()=>check(x=>x.candidate.abis=[],'ready-for-review'));
test('absent package requires explicit separate review',()=>check(x=>x.baseline=null,'blocked','fresh-install-review-required'));
test('unknown channel',()=>check(x=>x.candidate.channel='nightly','blocked','invalid-schema'));
test('non-boolean evidence',()=>check(x=>x.evidence.securityReviewed='true','blocked','invalid-schema'));
test('extra command field rejected',()=>check(x=>x.command='adb install','blocked','invalid-schema'));
test('malformed digest rejected',()=>check(x=>x.pins.sha256='abc','blocked','invalid-schema'));
test('non-GoreeCloud package rejected',()=>check(x=>x.pins.package='com.other.app','blocked','invalid-schema'));
test('invalid version code',()=>check(x=>x.candidate.identity.versionCode=0,'blocked','invalid-schema'));
test('duplicate ABI',()=>check(x=>x.candidate.abis=['arm64-v8a','arm64-v8a'],'blocked','invalid-schema'));
test('malformed or oversized JSON and object inputs refused',()=>{
 for(const x of [null,{},'{',' '.repeat(16385)]) assert.deepEqual(assess(x),{schema:1,status:'blocked',reasons:['invalid-input'],execution:'none',writeEnabled:false});
});
