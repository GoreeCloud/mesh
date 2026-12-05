// SPDX-License-Identifier: Apache-2.0
import test from 'node:test';
import assert from 'node:assert/strict';
import {generateKeyPairSync,createHash,sign} from 'node:crypto';
import {createApkReceiptVerifier as create} from './apk-replacement-receipt.mjs';
const h=c=>c.repeat(64), sha=c=>c.repeat(40);
const keys=generateKeyPairSync('ed25519'), other=generateKeyPairSync('ed25519');
const pem=keys.publicKey.export({type:'spki',format:'pem'});
const domain='GoreeCloud.Mesh.ApkReplacementReceipt.v1\0';
function setup(){
 const c={keySha256:createHash('sha256').update(keys.publicKey.export({type:'spki',format:'der'})).digest('hex'),challenge:h('f'),deviceRef:'fixture-device',profile:0,package:'com.goreecloud.fixture',signer:h('c'),artifactSha256:h('b'),sourceCommit:sha('d'),baselineSha256:h('a')};
 const a={schema:1,owner:'GoreeCloud',target:{deviceRef:c.deviceRef,profile:0,sdk:37,abi:'arm64-v8a'},baseline:{package:c.package,versionCode:1,sha256:h('a'),signer:c.signer},candidate:{identity:{package:c.package,versionCode:2,sha256:h('b'),signer:c.signer},channel:'development',sourceCommit:c.sourceCommit,minSdk:26,abis:['arm64-v8a']},pins:{package:c.package,signer:c.signer,sha256:c.artifactSha256,sourceCommit:c.sourceCommit,deviceRef:c.deviceRef,profile:0},evidence:{deviceVerified:true,inventoryComplete:true,baselineVerified:true,artifactVerified:true,sourceQualified:true,securityReviewed:true,migrationReviewed:true,recoveryVerified:true}};
 let now=1000000;const r={schema:1,audience:'goreecloud.mesh.apk-review.v1',challenge:c.challenge,issuedAt:now,expiresAt:now+60000,admission:JSON.stringify(a)};
 const verifier=create(JSON.stringify(c),pem,()=>now);
 return {c,a,r,verifier,setTime:n=>now=n};
}
function envelope(payload,key=keys.privateKey){
 return JSON.stringify({payload,signature:sign(null,Buffer.from(domain+payload),key).toString('base64url')});
}
function checked(f,reason){const o=f.verifier.review(envelope(JSON.stringify(f.r)));assert.equal(o.status,'blocked');assert.ok(o.reasons.includes(reason),JSON.stringify(o));assert.equal(o.writeEnabled,false);}
test('valid signed receipt produces review only',()=>{let f=setup();assert.deepEqual(f.verifier.review(envelope(JSON.stringify(f.r))),{schema:1,status:'ready-for-review',reasons:[],execution:'none',writeEnabled:false});});
test('single challenge cannot be reused',()=>{let f=setup(),e=envelope(JSON.stringify(f.r));f.verifier.review(e);assert.deepEqual(f.verifier.review(e).reasons,['challenge-consumed']);});
test('blocked admission consumes valid challenge',()=>{let f=setup();f.a.evidence.migrationReviewed=false;f.r.admission=JSON.stringify(f.a);checked(f,'missing-migrationReviewed');checked(f,'challenge-consumed');});
test('wrong key signature rejected',()=>{let f=setup();assert.deepEqual(f.verifier.review(envelope(JSON.stringify(f.r),other.privateKey)).reasons,['invalid-signature']);});
test('tampered payload rejected',()=>{let f=setup(),e=JSON.parse(envelope(JSON.stringify(f.r)));e.payload=e.payload.replace('development','stable');assert.deepEqual(f.verifier.review(JSON.stringify(e)).reasons,['invalid-signature']);});
test('wrong configured key rejected at construction',()=>{let f=setup();assert.throws(()=>create(JSON.stringify(f.c),other.publicKey.export({type:'spki',format:'pem'})));});
test('non Ed25519 key refused',()=>{let f=setup(),k=generateKeyPairSync('ec',{namedCurve:'prime256v1'}).publicKey;f.c.keySha256=createHash('sha256').update(k.export({type:'spki',format:'der'})).digest('hex');assert.throws(()=>create(JSON.stringify(f.c),k.export({type:'spki',format:'pem'})));});
test('wrong audience',()=>{let f=setup();f.r.audience='other';checked(f,'receipt-scope-mismatch');});
test('wrong challenge',()=>{let f=setup();f.r.challenge=h('e');checked(f,'receipt-scope-mismatch');});
test('expired receipt at exact boundary',()=>{let f=setup();f.setTime(f.r.expiresAt);checked(f,'receipt-expired-or-invalid-time');});
test('future receipt',()=>{let f=setup();f.r.issuedAt++;checked(f,'receipt-expired-or-invalid-time');});
test('predates challenge',()=>{let f=setup();f.r.issuedAt--;checked(f,'receipt-expired-or-invalid-time');});
test('oversized lifetime',()=>{let f=setup();f.r.expiresAt+=120000;checked(f,'receipt-expired-or-invalid-time');});
test('challenge expires at 120 seconds',()=>{let f=setup();f.setTime(1120000);checked(f,'challenge-expired');});
test('clock rollback',()=>{let f=setup();f.setTime(999999);checked(f,'challenge-expired');});
for(const [field,value] of [['package','com.goreecloud.other'],['signer',h('e')],['sha256',h('e')],['sourceCommit',sha('e')],['deviceRef','other'],['profile',10]])test('external pin '+field,()=>{let f=setup();f.a.pins[field]=value;f.r.admission=JSON.stringify(f.a);checked(f,'independent-pin-mismatch');});
test('external baseline hash pin',()=>{let f=setup();f.a.baseline.sha256=h('e');f.r.admission=JSON.stringify(f.a);checked(f,'independent-pin-mismatch');});
test('signed duplicate field rejected',()=>{let f=setup();const r=JSON.stringify(f.r).replace('"schema":1','"schema":1,"schema":1');assert.deepEqual(f.verifier.review(envelope(r)).reasons,['invalid-receipt']);});
test('signed admission duplicate field rejected',()=>{let f=setup();f.r.admission=f.r.admission.replace('"schema":1','"schema":1,"schema":1');checked(f,'invalid-receipt');});
test('duplicate envelope key rejected',()=>{let f=setup();const e=envelope(JSON.stringify(f.r)).replace('{"payload":','{"signature":"duplicate","payload":');assert.deepEqual(f.verifier.review(e).reasons,['invalid-receipt']);});
test('noncanonical base64url rejected',()=>{let f=setup(),e=JSON.parse(envelope(JSON.stringify(f.r)));e.signature+='=';assert.deepEqual(f.verifier.review(JSON.stringify(e)).reasons,['invalid-envelope']);});
test('oversize and non-string inputs rejected',()=>{let f=setup();for(const e of [{},null,' '.repeat(32769)])assert.deepEqual(f.verifier.review(e).reasons,['invalid-receipt']);});
test('signed extra command field rejected',()=>{let f=setup();f.r.command='install';checked(f,'receipt-scope-mismatch');});
test('invalid signatures do not consume challenge',()=>{let f=setup();f.verifier.review(envelope(JSON.stringify(f.r),other.privateKey));assert.equal(f.verifier.review(envelope(JSON.stringify(f.r))).status,'ready-for-review');});
test('authentic but unqualified candidate still blocked',()=>{let f=setup();f.a.candidate.identity.signer=h('e');f.r.admission=JSON.stringify(f.a);checked(f,'signer-mismatch');});
test('expired challenge cannot revive after clock rollback',()=>{let f=setup();f.setTime(1120000);checked(f,'challenge-expired');f.setTime(1000000);checked(f,'challenge-expired');});
test('rollback within active challenge permanently expires it',()=>{let f=setup();f.setTime(1050000);f.verifier.review('invalid');f.setTime(1049999);checked(f,'challenge-expired');f.setTime(1050001);checked(f,'challenge-expired');});
