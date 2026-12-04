import test from 'node:test';
import assert from 'node:assert/strict';
import {planRetention} from './artifact-retention.mjs';
const file=(id,slot='apk',state='stored-verified')=>({slot,path:'Android/launcher/'+id+'/'+slot,sha256:'a'.repeat(64),size:123,state});
const build=(v,order=1,channel='preview',states=['stored-verified','stored-verified'])=>{
 const id=v+'-'+order+'-'+channel;
 return {id,version:v,order,channel,metadataVerified:true,recoveryVerified:true,dependenciesClear:true,files:[file(id,'apk',states[0]),file(id,'zip',states[1])]};
};
const input=builds=>({schema:1,owner:'GoreeCloud',platform:'Android',repository:'launcher',family:'application',inventoryComplete:true,exclusiveWriterVerified:true,requiredSlots:['apk','zip'],builds});
test('numeric ordering and paired formats',()=>{
 const p=planRetention(input(['1.2.0','1.10.0','2.0.0','1.9.0'].map(v=>build(v))));
 assert.deepEqual(p.selectedVersions,['2.0.0','1.10.0','1.9.0']);assert.equal(p.keep.length,6);assert.equal(p.pruneCandidates.length,2);
});
test('release preferred to newer preview of same version',()=>{
 const p=planRetention(input([build('1.2.0',1,'release'),build('1.2.0',9)]));
 assert.equal(p.keep.length,2);assert.equal(p.pruneCandidates.length,2);assert.ok(p.keep.every(x=>x.build.endsWith('release')));
});
test('never combine different builds to make complete bundle',()=>{
 const a=build('1.2.0',1,'release');a.files.pop();
 const p=planRetention(input([a,build('1.2.0',2)]));
 assert.equal(p.pruneCandidates.length,0);assert.ok(p.blocked.some(x=>x.includes('Missing required')));
});
test('new upload must be verified first',()=>{
 const p=planRetention(input([build('1.0.0'),build('1.1.0'),build('1.2.0'),build('1.3.0',1,'preview',['available','available'])]));
 assert.equal(p.fetch.length,2);assert.equal(p.pruneCandidates.length,0);
});
test('incomplete inventory blocks all prune',()=>{const i=input([build('1.0.0'),build('1.1.0'),build('1.2.0'),build('1.3.0')]);i.inventoryComplete=false;assert.equal(planRetention(i).pruneCandidates.length,0);});
test('exclusive writer missing blocks prune',()=>{const i=input([build('1.0.0'),build('1.1.0'),build('1.2.0'),build('1.3.0')]);i.exclusiveWriterVerified=false;assert.equal(planRetention(i).pruneCandidates.length,0);});
test('rollback dependency blocks prune',()=>{const b=build('1.0.0');b.dependenciesClear=false;assert.equal(planRetention(input([b,build('1.1.0'),build('1.2.0'),build('1.3.0')])).pruneCandidates.length,0);});
test('unverified recovery blocks prune',()=>{const b=build('1.0.0');b.recoveryVerified=false;assert.equal(planRetention(input([b,build('1.1.0'),build('1.2.0'),build('1.3.0')])).pruneCandidates.length,0);});
test('unknown source metadata blocks prune',()=>{const b=build('1.0.0');b.metadataVerified=false;assert.equal(planRetention(input([b,build('1.1.0'),build('1.2.0'),build('1.3.0')])).pruneCandidates.length,0);});
test('ambiguous version fails closed',()=>assert.throws(()=>planRetention(input([build('latest')]))));
test('path traversal denied',()=>{const b=build('1.0.0');b.files[0].path='Android/launcher/../private.apk';assert.throws(()=>planRetention(input([b])));});
test('cross-repository path denied',()=>{const b=build('1.0.0');b.files[0].path='Android/dialer/a.apk';assert.throws(()=>planRetention(input([b])));});
test('case-colliding paths denied',()=>{const b=build('1.0.0');b.files[1].path=b.files[0].path.toUpperCase().replace('ANDROID/LAUNCHER/','Android/launcher/');assert.throws(()=>planRetention(input([b])));});
test('same-ranked ambiguous builds block cleanup',()=>{const a=build('1.0.0'),b=build('1.0.0');b.id+='-other';b.files=b.files.map(f=>({...f,path:f.path+'-other'}));assert.equal(planRetention(input([a,b])).pruneCandidates.length,0);});
test('three versions with no duplicates require no deletion',()=>assert.equal(planRetention(input(['1.0.0','1.1.0','1.2.0'].map(v=>build(v)))).pruneCandidates.length,0));
test('unverified file blocks cleanup',()=>{const b=build('1.0.0');b.files[0].state='unverified';assert.ok(planRetention(input([b])).blocked.length);});
test('missing required variant blocks cleanup',()=>{const i=input([build('1.0.0')]);i.requiredSlots.push('arm64');assert.ok(planRetention(i).blocked.length);});
test('planner never grants execution authority',()=>assert.equal(planRetention(input([])).execution,'none'));
