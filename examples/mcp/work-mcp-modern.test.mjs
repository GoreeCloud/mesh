import test from 'node:test';
import assert from 'node:assert/strict';
import {modernFixture} from './work-mcp-modern.mjs';
const v='io.modelcontextprotocol/protocolVersion',c='io.modelcontextprotocol/clientCapabilities';
const meta={[v]:'2026-07-28',[c]:{}};
const req=(method,p={},m=meta,id=1)=>({jsonrpc:'2.0',id,method,params:{...p,_meta:m}});
const name='plane.projects-page-summary.v1';
const read=async()=>({results:[{private:'fixture'}],count:1,total_count:1,next_page_results:false});
test('independent tool call without discovery or handshake',async()=>{
 const r=await modernFixture(read).handle(req('tools/call',{name,arguments:{}}));assert.equal(r.result.resultType,'complete');assert.equal(r.result.isError,false);assert.doesNotMatch(r.result.content[0].text,/private|fixture/);
});
test('discovery and fixed catalog',async()=>{
 const f=modernFixture(read),d=await f.handle(req('server/discover'));assert.deepEqual(d.result.supportedVersions,['2026-07-28']);assert.deepEqual(d.result.capabilities,{tools:{}});assert.equal(d.result.resultType,'complete');
 const l=await f.handle(req('tools/list'));assert.equal(l.result.tools.length,3);assert.equal(l.result.ttlMs,0);assert.equal(l.result.cacheScope,'private');assert.equal(d.result.ttlMs,0);assert.equal(d.result.cacheScope,'private');assert.equal(l.result._meta['io.modelcontextprotocol/serverInfo'].name,'goreecloud-work-api-local');
});
test('metadata required anew on every request; unsupported version explicit',async()=>{
 let calls=0;const f=modernFixture(async()=>{calls++;return read()});await f.handle(req('server/discover'));
 for(const m of [{},{[v]:'2026-07-28'},{[v]:'2026-07-28',[c]:null}])assert.equal((await f.handle(req('tools/call',{name},m))).error.code,-32602);
 const e=await f.handle(req('tools/call',{name},{...meta,[v]:'2025-11-25'}));assert.equal(e.error.code,-32022);assert.deepEqual(e.error.data.supported,['2026-07-28']);assert.equal(calls,0);
});
test('reject arbitrary tools paths and identity claims',async()=>{
 let calls=0;const f=modernFixture(async()=>{calls++;return read()});
 for(const p of [{name:'plane.delete.v1'},{name,arguments:{path:'/private'}},{name,arguments:{actor:'admin'}},{name,actor:'admin'}])assert.equal((await f.handle(req('tools/call',p))).error.code,-32602);
 assert.equal((await f.handle(req('tools/call',{name},{...meta,actor:'admin'}))).error.code,-32602);assert.equal(calls,0);
});
test('client display identity never confers scope',async()=>{
 const f=modernFixture(read);assert.equal((await f.handle(req('tools/call',{name:'plane.delete.v1'},{...meta,'io.modelcontextprotocol/clientInfo':{name:'admin',version:'1'}}))).error.code,-32602);
});
test('owner failure sanitized; unsupported operations and notifications',async()=>{
 const f=modernFixture(async()=>{throw Error('private failure')});const r=await f.handle(req('tools/call',{name}));assert.equal(r.result.isError,true);assert.equal(r.result.content[0].text,'Owner unavailable');assert.equal((await f.handle(req('resources/list'))).error.code,-32601);assert.equal(await f.handle({jsonrpc:'2.0',method:'notifications/initialized'}),null);
});

test('concurrent listing does not release the owner call gate',async()=>{
 let release;const f=modernFixture(()=>new Promise(resolve=>{release=resolve}));
 const pending=f.handle(req('tools/call',{name}));
 while(!release)await new Promise(resolve=>setImmediate(resolve));
 assert.equal((await f.handle(req('tools/list'))).result.tools.length,3);
 const denied=await f.handle(req('tools/call',{name}));assert.equal(denied.result.isError,true);
 release({results:[],count:0,total_count:0,next_page_results:false});assert.equal((await pending).result.isError,false);
});
