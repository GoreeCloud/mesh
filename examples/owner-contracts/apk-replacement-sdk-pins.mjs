// SPDX-License-Identifier: Apache-2.0
// Owner-local development-only, fixed SDK inspection bundle verification.
// Hash pins must originate from independent trusted publisher verification.
import { createHash } from 'node:crypto';
import { constants,openSync,readSync,closeSync,fstatSync,lstatSync,realpathSync } from 'node:fs';
import { isAbsolute,join } from 'node:path';
import { inspectStagedApk } from './apk-replacement-collector.mjs';
const names=Object.freeze(['aapt','apksigner','lib/apksigner.jar','lib64/libc++.so']);
const hex=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
function require(ok,code){if(!ok)throw Error(code);}
function privateDir(p){
 const s=lstatSync(p);require(s.isDirectory()&&s.uid===process.getuid()&&(s.mode&0o077)===0,'nonprivate-sdk-directory');
}
function digest(p,executable){
 require(realpathSync(p)===p,'noncanonical-sdk-file');
 const fd=openSync(p,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);
 try{
  const pre=fstatSync(fd,{bigint:true});
  require(pre.isFile()&&pre.uid===BigInt(process.getuid())&&pre.nlink===1n&&(pre.mode&0o077n)===0n&&
   ((pre.mode&0o100n)!==0n)===executable&&pre.size>0n&&pre.size<=16777216n,'invalid-sdk-file');
  const hash=createHash('sha256'),buf=Buffer.alloc(65536);let total=0,n;
  while((n=readSync(fd,buf,0,buf.length,null))>0){total+=n;require(total<=Number(pre.size),'sdk-file-changed');hash.update(buf.subarray(0,n));}
  const post=fstatSync(fd,{bigint:true});
  require(total===Number(pre.size)&&['dev','ino','size','mtimeNs','ctimeNs'].every(k=>pre[k]===post[k]),'sdk-file-changed');
  return {sha256:hash.digest('hex'),stamp:['dev','ino','size','mtimeNs','ctimeNs'].map(k=>String(pre[k])).join(':')};
 }finally{closeSync(fd);}
}
export function verifySdkInspectionBundle(dir,canonicalPins){
 require(typeof dir==='string'&&isAbsolute(dir)&&realpathSync(dir)===dir,'noncanonical-sdk-directory');
 require(typeof canonicalPins==='string'&&Buffer.byteLength(canonicalPins)<=1024,'invalid-sdk-pins');
 let pins;try{pins=JSON.parse(canonicalPins);}catch{throw Error('invalid-sdk-pins');}
 require(pins!==null&&typeof pins==='object'&&!Array.isArray(pins)&&JSON.stringify(pins)===canonicalPins&&
  Object.keys(pins).length===names.length&&names.every(n=>Object.hasOwn(pins,n)&&hex(pins[n])),'invalid-sdk-pins');
 for(const p of [dir,join(dir,'lib'),join(dir,'lib64')])privateDir(p);
 const result={};
 for(const n of names){const obs=digest(join(dir,n),!n.includes('/'));require(obs.sha256===pins[n],'sdk-pin-mismatch');result[n]=obs;}
 return result;
}
export function inspectPinnedSdkApk(path,expectedSha,dir,canonicalPins){
 const before=verifySdkInspectionBundle(dir,canonicalPins);
 const observed=inspectStagedApk(path,expectedSha,dir);
 const after=verifySdkInspectionBundle(dir,canonicalPins);
 require(JSON.stringify(before)===JSON.stringify(after),'sdk-bundle-changed');
 return observed;
}
