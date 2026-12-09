// SPDX-License-Identifier: Apache-2.0
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,mkdirSync,writeFileSync,chmodSync,symlinkSync,linkSync,unlinkSync,rmSync,realpathSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import {verifySdkInspectionBundle as verify} from './apk-replacement-sdk-pins.mjs';
const names=['aapt','apksigner','lib/apksigner.jar','lib64/libc++.so'];
function fixture(fn){
 const d=realpathSync(mkdtempSync(join(tmpdir(),'gc-sdk-pins-')));
 try{
 for(const sub of ['lib','lib64'])mkdirSync(join(d,sub),{mode:0o700});
 const p={}; for(const n of names){writeFileSync(join(d,n),n,{mode:n.includes('/')?0o600:0o700});p[n]=createHash('sha256').update(n).digest('hex');}
 fn(d,p,()=>verify(d,JSON.stringify(p)));
 }finally{rmSync(d,{recursive:true,force:true});}
}
test('fixed four independently pinned components',()=>fixture((d,p,v)=>assert.deepEqual(Object.keys(v()),names)));
for(const n of names)test('modified '+n,()=>fixture((d,p,v)=>{writeFileSync(join(d,n),'changed');assert.throws(v,/sdk-pin-mismatch/);}));
test('group writable executable rejected',()=>fixture((d,p,v)=>{chmodSync(join(d,'aapt'),0o764);assert.throws(v,/invalid-sdk-file/);}));
test('group writable dependency directory rejected',()=>fixture((d,p,v)=>{chmodSync(join(d,'lib'),0o770);assert.throws(v,/nonprivate-sdk-directory/);}));
test('symlink rejected',()=>fixture((d,p,v)=>{unlinkSync(join(d,'aapt'));symlinkSync(join(d,'apksigner'),join(d,'aapt'));assert.throws(v,/noncanonical-sdk-file/);}));
test('hardlink rejected',()=>fixture((d,p,v)=>{linkSync(join(d,'aapt'),join(d,'extra'));assert.throws(v,/invalid-sdk-file/);}));
test('missing pin rejected',()=>fixture((d,p,v)=>{delete p.aapt;assert.throws(v,/invalid-sdk-pins/);}));
test('extra pin rejected',()=>fixture((d,p,v)=>{p.extra=p.aapt;assert.throws(v,/invalid-sdk-pins/);}));
test('duplicate pin field rejected',()=>fixture((d,p)=>{const s=JSON.stringify(p);assert.throws(()=>verify(d,s.replace('{"aapt":','{"aapt":"'+p.aapt+'","aapt":')),/invalid-sdk-pins/);}));
test('missing dependency rejected',()=>fixture((d,p,v)=>{unlinkSync(join(d,'lib/apksigner.jar'));assert.throws(v);}));
