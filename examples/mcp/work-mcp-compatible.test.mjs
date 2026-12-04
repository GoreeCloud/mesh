import test from 'node:test';
import assert from 'node:assert/strict';
import {compatibleFixture} from './work-mcp-compatible.mjs';
const names=['plane.projects-page-summary.v1','vikunja.projects-summary.v1','vikunja.projects-v2-summary.v1'];
const fixtureData={
 'plane.projects-page-summary':{results:[{private:'fixture'}],count:1,total_count:1,next_page_results:false},
 'vikunja.projects-summary':[{id:1,private:'fixture'},{id:-1}],
 'vikunja.projects-v2-summary':{items:[{id:1},{id:-1}],page:1,per_page:20,total:1,total_pages:1}
};
const req=(method,params,id=1)=>({jsonrpc:'2.0',id,method,params});
async function boot(read=async id=>fixtureData[id]){
 const f=compatibleFixture(read);
 assert.equal((await f.handle(req('initialize',{protocolVersion:'2025-06-18'}))).result.protocolVersion,'2025-06-18');
 await f.handle({jsonrpc:'2.0',method:'notifications/initialized'});
 return f;
}
test('compatible names are fixed and read only',async()=>{
 const f=await boot();const r=await f.handle(req('tools/list',{}));
 assert.deepEqual(r.result.tools.map(t=>t.name),names);
 for(const t of r.result.tools){
  assert.match(t.name,/^[A-Za-z0-9_.-]{1,128}$/);
  assert.equal(t.annotations.readOnlyHint,true);
  assert.equal(t.inputSchema.additionalProperties,false);
  const x=await f.handle(req('tools/call',{name:t.name,arguments:{}}));
  assert.equal(x.result.isError,false);assert.doesNotMatch(x.result.content[0].text,/private|fixture/);
 }
});
test('reject legacy aliases, arbitrary paths, extra arguments and caller actor claims',async()=>{
 let count=0;const f=await boot(async id=>{count++;return fixtureData[id]});
 for(const params of [{name:'plane.projects-page-summary@1.0.0',arguments:{}},{name:'plane.delete.v1',arguments:{}},{name:names[0],arguments:{path:'/private'}},{name:names[0],arguments:{actor:'admin'}},{name:names[0],arguments:{},_meta:{actor:'admin'}},{name:'constructor',arguments:{}}]){
  assert.equal((await f.handle(req('tools/call',params))).error.code,-32602);
 }
 assert.equal(count,0);
});
test('initialization and owner failure remain enforced',async()=>{
 const f=compatibleFixture(async()=>{throw Error('private failure')});
 assert.equal((await f.handle(req('tools/call',{name:names[0],arguments:{}}))).error.code,-32000);
 assert.equal((await f.handle(req('initialize',{protocolVersion:'invalid'}))).error.code,-32602);
 const g=await boot(async()=>{throw Error('private failure')});
 const r=await g.handle(req('tools/call',{name:names[0],arguments:{}}));
 assert.equal(r.result.isError,true);assert.equal(r.result.content[0].text,'Owner unavailable');
});

test('legacy version negotiation honors supported revisions and offers latest supported fallback',async()=>{
 for(const offered of ['2025-06-18','2025-11-25','2025-03-26','2026-07-28']){
  const f=compatibleFixture(async id=>fixtureData[id]);
  const reply=await f.handle(req('initialize',{protocolVersion:offered,clientInfo:{name:'client',version:'1'},capabilities:{}}));
  assert.equal(reply.result.protocolVersion,offered==='2025-06-18'?'2025-06-18':'2025-11-25');
  assert.deepEqual(reply.result.capabilities,{tools:{listChanged:false}});
  assert.equal((await f.handle(req('tools/list',{}))).error.code,-32000);
  await f.handle({jsonrpc:'2.0',method:'notifications/initialized'});
  assert.deepEqual((await f.handle(req('tools/list',{}))).result.tools.map(t=>t.name),names);
  assert.equal((await f.handle(req('initialize',{protocolVersion:'2025-06-18'}))).error.code,-32602);
 }
});
test('modern discovery does not claim unsupported stateless capabilities or execute owner calls',async()=>{
 let calls=0;const f=compatibleFixture(async()=>{calls++;return {}});
 const r=await f.handle(req('server/discover',{_meta:{'io.modelcontextprotocol/protocolVersion':'2026-07-28'}}));
 assert.ok(r.error);assert.notEqual(r.error.code,-32022);
 assert.equal((await f.handle(req('tools/call',{name:names[0],arguments:{},_meta:{actor:'admin'}}))).error.code,-32000);
 assert.equal(calls,0);
});
