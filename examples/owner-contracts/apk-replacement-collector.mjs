// SPDX-License-Identifier: Apache-2.0
// Owner-local offline development collector. No ADB, network, signing or installation.
import { createHash } from 'node:crypto';
import { constants, openSync, closeSync, readSync, fstatSync, lstatSync, realpathSync } from 'node:fs';
import { dirname, isAbsolute, join } from 'node:path';
import { spawnSync } from 'node:child_process';
const hex=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
const pkg=s=>typeof s==='string'&&s.length<=180&&/^com\.goreecloud\.[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)*$/.test(s);
const abis=new Set(['arm64-v8a','armeabi-v7a','x86','x86_64','riscv64']);
const require=(ok,code)=>{if(!ok)throw Error(code);};
const lines=(s,prefix)=>s.split(/\r?\n/).filter(l=>l.startsWith(prefix));
function one(s,prefix,pattern) {
 const a=lines(s,prefix);require(a.length===1,'ambiguous-sdk-metadata');
 const m=pattern.exec(a[0]);require(m,'invalid-sdk-metadata');return m;
}
export function parseApkObservation(badging,cert,manifest,digest) {
 require([badging,cert,manifest].every(x=>typeof x==='string'&&Buffer.byteLength(x)<=1048576)&&hex(digest),'invalid-observation');
 const p=one(badging,'package:',/^package: name='([^']+)' versionCode='([0-9]+)' versionName='([^']*)'(?: .*)?$/);
 require(pkg(p[1])&&Number.isSafeInteger(Number(p[2]))&&Number(p[2])>0&&Number(p[2])<=2100000000,'invalid-package-version');
 const m=one(badging,'sdkVersion:',/^sdkVersion:'([0-9]+)'$/);
 require(Number(m[1])>=1&&Number(m[1])<=1000,'invalid-min-sdk');
 // Conservative scope: explicit supported native ABI metadata only; no split sets.
 const native=one(badging,'native-code:',/^native-code:((?: '[A-Za-z0-9_-]+')+)\s*$/);
 const a=[...native[1].matchAll(/'([^']+)'/g)].map(x=>x[1]);
 require(a.length<=5&&a.every(x=>abis.has(x))&&new Set(a).size===a.length,'invalid-abi');
 require(/^Verifies$/m.test(cert)&&one(cert,'Number of signers:',/^Number of signers: (1)$/),'unverified-signature');
 // Count every certificate line, so a rotated (v3.1) or source-stamp signer blocks instead of being ignored.
 const signers=cert.split(/\r?\n/).filter(l=>/certificate SHA-256 digest:/i.test(l));
 require(signers.length===1&&/^Signer #1 certificate SHA-256 digest: [a-f0-9]{64}$/.test(signers[0]),'ambiguous-signer');
 require(/^Verified using v[23](?:\.1)? scheme .*: true$/m.test(cert),'unsupported-signature-scheme');
 require(/E: manifest\b/.test(manifest)&&/E: application\b/.test(manifest)&&/A: android:versionCode\(/.test(manifest),'invalid-manifest');
 require(!/\b(?:versionCodeMajor|isSplitRequired|requiredSplitTypes|splitTypes|uses-split|configForSplit|isFeatureSplit)\b|\bA: split(?:\(|=)/.test(manifest)&&!/(?:^| )split='/.test(p[0]),'unsupported-split-or-major-version');
 return {identity:{package:p[1],versionCode:Number(p[2]),sha256:digest,signer:signers[0].slice(-64)},minSdk:Number(m[1]),abis:a};
}
function privateDigest(path) {
 require(typeof path==='string'&&isAbsolute(path)&&realpathSync(path)===path,'noncanonical-path');
 const parent=lstatSync(dirname(path));
 require(parent.isDirectory()&&parent.uid===process.getuid()&&(parent.mode&0o077)===0,'nonprivate-staging');
 const fd=openSync(path,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);
 try {
  const pre=fstatSync(fd,{bigint:true});
  require(pre.isFile()&&pre.uid===BigInt(process.getuid())&&(pre.mode&0o077n)===0n&&pre.nlink===1n&&pre.size>0n&&pre.size<=134217728n,'invalid-staged-file');
  const hash=createHash('sha256'),b=Buffer.alloc(65536);let total=0,n;
  while((n=readSync(fd,b,0,b.length,null))>0){total+=n;require(total<=Number(pre.size),'file-changed');hash.update(b.subarray(0,n));}
  const post=fstatSync(fd,{bigint:true});
  require(total===Number(pre.size)&&['dev','ino','size','mtimeNs','ctimeNs'].every(k=>pre[k]===post[k]),'file-changed');
  return {sha256:hash.digest('hex'),stamp:['dev','ino','size','mtimeNs','ctimeNs'].map(k=>String(pre[k])).join(':')};
 } finally {closeSync(fd);}
}
export function inspectStagedApk(path, expectedSha, sdkTools) {
 require(hex(expectedSha),'invalid-digest-pin');
 require(typeof sdkTools==='string'&&isAbsolute(sdkTools)&&realpathSync(sdkTools)===sdkTools,'invalid-sdk-path');
 const before=privateDigest(path);require(before.sha256===expectedSha,'digest-mismatch');
 function run(name,args) {
  // Trusted, separately reviewed SDK installation; never execute files from an APK.
  const tool=join(sdkTools,name),st=lstatSync(tool);
  require(st.isFile()&&(st.uid===process.getuid()||st.uid===0)&&(st.mode&0o022)===0&&(st.mode&0o100)!==0,'untrusted-sdk-tool');
  const r=spawnSync(tool,args,{encoding:'utf8',timeout:30000,maxBuffer:1048576,stdio:['ignore','pipe','pipe']});
  require(!r.error&&r.status===0&&typeof r.stdout==='string','sdk-inspection-failed');return r.stdout;
 }
 const badging=run('aapt',['dump','badging',path]);
 const cert=run('apksigner',['verify','--verbose','--print-certs',path]);
 const manifest=run('aapt',['dump','xmltree',path,'AndroidManifest.xml']);
 const after=privateDigest(path);require(before.sha256===after.sha256&&before.stamp===after.stamp,'file-changed');
 return parseApkObservation(badging,cert,manifest,expectedSha);
}
export function compareObservedApks(baseline,candidate,expectedPackage,expectedSigner) {
 require(pkg(expectedPackage)&&hex(expectedSigner),'invalid-policy-pin');
 const b=baseline.identity,c=candidate.identity,reasons=[];
 if(b.package!==expectedPackage||c.package!==expectedPackage)reasons.push('package-mismatch');
 if(b.signer!==expectedSigner||c.signer!==expectedSigner)reasons.push('untrusted-signer');
 if(b.signer!==c.signer)reasons.push('signer-mismatch');
 if(c.versionCode<b.versionCode)reasons.push('downgrade');
 if(c.versionCode===b.versionCode&&c.sha256!==b.sha256)reasons.push('same-code-different-bytes');
 if(c.sha256===b.sha256&&c.versionCode!==b.versionCode)reasons.push('inconsistent-identity');
 return {schema:1,status:reasons.length?'blocked':c.sha256===b.sha256?'already-matched':'observed-review-required',reasons,baseline,candidate,execution:'none',writeEnabled:false,
 evidence:{deviceVerified:false,inventoryComplete:false,baselineVerified:false,artifactVerified:false,sourceQualified:false,securityReviewed:false,migrationReviewed:false,recoveryVerified:false}};
}
