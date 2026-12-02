import test from 'node:test';
import assert from 'node:assert/strict';
import {createSearchFixture} from './local-searxng-mcp.mjs';
const id='searxng.search@1.0.0';
const req=(i,method,params)=>({jsonrpc:'2.0',id:i,method,params});
async function boot(search){
 const f=createSearchFixture({allowed:['searxng.search'],search});
 await f.handle(req(1,'initialize',{protocolVersion:'2025-06-18'}));
 await f.handle({jsonrpc:'2.0',method:'notifications/initialized'});
 return f;
}
const call=(f,args,name=id)=>f.handle(req(3,'tools/call',{name,arguments:args}));
test('exact scope, discovery, consent and argument validation before upstream',async()=>{
 let calls=0;const f=await boot(async()=>{calls++;return {results:[]};});
 const t=(await f.handle(req(2,'tools/list',{}))).result.tools[0];
 assert.equal(t.name,id);assert.deepEqual(t.inputSchema.required,['query','confirm_upstream']);
 for(const args of [{query:'fixture'},{query:'fixture',confirm_upstream:false},{query:'fixture',confirm_upstream:'true'},{query:'fixture',confirm_upstream:true,path:'/api'},{query:' ',confirm_upstream:true},{query:'a'.repeat(401),confirm_upstream:true},{query:'bad\nquery',confirm_upstream:true},null])assert.equal((await call(f,args)).error.code,-32602);
 assert.equal((await call(f,{query:'fixture',confirm_upstream:true},'netbird.peers-summary@1.0.0')).error.code,-32602);
 assert.equal(calls,0);
 assert.throws(()=>createSearchFixture({allowed:['searxng.search','netbird.peers-summary'],search:()=>{}}));
});
test('bounded projection strips secrets, raw fields, fragments and unsafe schemes',async()=>{
 const f=await boot(async q=>{assert.equal(q,'fixture');return {query:'private fixture',results:[{title:'bad',url:'javascript:alert(1)'},{title:'bad',url:'https://user:secret@example.com/'},{title:'title\u0000',url:'https://example.com/#fragment',content:'private fixture'},{title:'duplicate',url:'https://example.com/'},...Array.from({length:12},(_,i)=>({title:'a'.repeat(300),url:'https://example.org/'+i}))]};});
 const r=await call(f,{query:' fixture ',confirm_upstream:true});assert.equal(r.result.isError,false);
 const x=JSON.parse(r.result.content[0].text);assert.equal(x.returned,8);assert.equal(x.untrusted_results,true);assert.deepEqual(x.results[0],{title:'title',url:'https://example.com/'});assert.equal(x.results[1].title.length,200);assert.doesNotMatch(JSON.stringify(x),/private fixture|secret|fragment|javascript/);
});
test('owner failure and malformed results fail closed',async()=>{
 for(const search of [async()=>{throw new Error('private query');},async()=>({results:'bad'}),async()=>({results:Array(1001).fill({})})]){
  const f=await boot(search);const r=await call(f,{query:'fixture',confirm_upstream:true});assert.equal(r.result.isError,true);assert.equal(r.result.content[0].text,'Owner unavailable');
 }
});
