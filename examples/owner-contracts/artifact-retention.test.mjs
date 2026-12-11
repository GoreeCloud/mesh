import test from 'node:test';
import assert from 'node:assert/strict';
import {planRetention,reviewAndroidAccessFlatInventory} from './artifact-retention.mjs';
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

test('Android Access alpha versions sort numerically without relabeling',()=>{
 const p=planRetention(input(Array.from({length:10},(_,i)=>build('0.1.0-alpha.'+(i+2)))));
 assert.deepEqual(p.selectedVersions,['0.1.0-alpha.11','0.1.0-alpha.10','0.1.0-alpha.9']);
 assert.equal(p.pruneCandidates.length,14);
});
test('stable outranks prerelease at equal core version',()=>{
 const p=planRetention(input(['1.0.0-alpha.11','1.0.0','1.0.0-rc.1','1.0.1-alpha.1'].map(v=>build(v))));
 assert.deepEqual(p.selectedVersions,['1.0.1-alpha.1','1.0.0','1.0.0-rc.1']);
});
test('numeric prerelease identifiers precede nonnumeric identifiers',()=>{
 const p=planRetention(input(['1.0.0-alpha.1','1.0.0-alpha.z','1.0.0-alpha.11','1.0.0-alpha'].map(v=>build(v))));
 assert.deepEqual(p.selectedVersions,['1.0.0-alpha.z','1.0.0-alpha.11','1.0.0-alpha.1']);
});
test('ASCII ordering is locale independent',()=>{
 const p=planRetention(input(['1.0.0-Z','1.0.0-a','1.0.0-A','1.0.0-0'].map((v,i)=>build(v,i+1))));
 assert.deepEqual(p.selectedVersions,['1.0.0-a','1.0.0-Z','1.0.0-A']);
});
test('noncanonical version aliases and build metadata rejected',()=>{
 for(const v of ['01.0.0','1.0.0-alpha.01','1.0.0+build.1','1.0.0-alpha.1+build.2','1.0.0-alpha..1','1.0.0-','1.0.0-alpha.1000000000','1.0.0-alpha.1\n']) assert.throws(()=>planRetention(input([build(v)])));
});
test('prerelease duplicates still share one retention slot',()=>{
 const p=planRetention(input([build('0.1.0-alpha.11',1),build('0.1.0-alpha.11',2),build('0.1.0-alpha.10'),build('0.1.0-alpha.9'),build('0.1.0-alpha.8')]));
 assert.equal(p.selectedVersions.length,3);
 assert.equal(p.keep.length,6);
 assert.equal(p.pruneCandidates.length,4);
});
test('actual alpha window stays blocked without writer/recovery evidence',()=>{
 const i=input(Array.from({length:10},(_,j)=>build('0.1.0-alpha.'+(j+2))));
 i.exclusiveWriterVerified=false;
 for(const b of i.builds){b.recoveryVerified=false;b.dependenciesClear=false;}
 const p=planRetention(i);
 assert.deepEqual(p.selectedVersions,['0.1.0-alpha.11','0.1.0-alpha.10','0.1.0-alpha.9']);
 assert.equal(p.pruneCandidates.length,0);
 assert.ok(p.blocked.some(x=>x.includes('Exclusive writer')));
 assert.equal(p.execution,'none');
});

const flat=n=>({version:'0.1.0-alpha.'+n,versionCode:n,source:'a'.repeat(40),
 path:'Android/Android-Access-0.1.0-alpha.'+n+'-aaaaaaa-debug.apk',bytes:123,sha256:'b'.repeat(64)});
test('flat review maps exact observed paths, never authorizes pruning',()=>{
 const p=reviewAndroidAccessFlatInventory(Array.from({length:10},(_,i)=>flat(i+2)));
 assert.deepEqual(p.selectedVersions,['0.1.0-alpha.11','0.1.0-alpha.10','0.1.0-alpha.9']);
 assert.equal(p.retainedReview[0].observedPath,flat(11).path);
 assert.equal(p.observedCount,10);assert.deepEqual(p.pruneCandidates,[]);assert.equal(p.execution,'none');
 assert.ok(p.blocked.some(x=>x.includes('exclusive writer')));
});
test('flat review rejects cross product and traversal',()=>{
 for(const path of ['Android/Dialer-0.1.0-alpha.9-aaaaaaa-debug.apk','Android/../Android-Access-0.1.0-alpha.9-aaaaaaa-debug.apk','Android/Android-Access-0.1.0-alpha.9-aaaaaaa-debug.apk\n','Android/android-access/Android-Access-0.1.0-alpha.9-aaaaaaa-debug.apk']) assert.throws(()=>reviewAndroidAccessFlatInventory([{...flat(9),path}]));
});
test('flat review rejects mismatched metadata',()=>{
 for(const row of [{...flat(9),versionCode:10},{...flat(9),version:'0.1.0-alpha.10'},{...flat(9),source:'b'.repeat(40)},{...flat(9),bytes:0},{...flat(9),sha256:'wrong'}]) assert.throws(()=>reviewAndroidAccessFlatInventory([row]));
});
test('flat review rejects duplicate versions, even different source',()=>{
 assert.throws(()=>reviewAndroidAccessFlatInventory([flat(9),{...flat(9),source:'b'.repeat(40),path:flat(9).path.replace('aaaaaaa','bbbbbbb')}]));
});
test('flat review cannot accept caller authorization flags',()=>{
 assert.throws(()=>reviewAndroidAccessFlatInventory([{...flat(9),recoveryVerified:true,exclusiveWriterVerified:true}]));
});
test('generic planner still rejects historical flat paths',()=>{
 const b=build('0.1.0-alpha.9');b.files[0].path=flat(9).path;
 assert.throws(()=>planRetention(input([b])));
});
