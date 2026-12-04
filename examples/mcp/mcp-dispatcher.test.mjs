import test from 'node:test';
import assert from 'node:assert/strict';
import {CapabilityRegistry} from './capability-registry.mjs';
import {createMcpFixture} from './mcp-dispatcher.mjs';
const capability={id:'wardveil.status',version:'1.0.0',owner:'wardveil',kind:'tool',access:'read',scopes:['status.read'],classification:'internal',timeoutMs:1000,maxOutputBytes:128};
const actor={actor:'a',tenant:'t',authenticated:true,scopes:['status.read']};
const req=(id,method,params)=>({jsonrpc:'2.0',id,method,params});
const setup=(context=actor,authorize=()=>true,invoke=async()=>'{\"state\":\"ok\"}')=>{
 const registry=new CapabilityRegistry();registry.register(capability);
 return createMcpFixture({registry,context,authorize,invoke});
};
async function boot(handler) {
 assert.equal((await handler.handle(req(100,'initialize',{protocolVersion:'2025-06-18'}))).result.protocolVersion,'2025-06-18');
 assert.equal(await handler.handle({jsonrpc:'2.0',method:'notifications/initialized'}),null);
 return handler;
}
test('initialization negotiates supported protocol only',async()=>{
 const h=setup();
 assert.equal((await h.handle(req(1,'initialize',{protocolVersion:'2025-06-18'}))).result.protocolVersion,'2025-06-18');
 assert.equal((await h.handle(req(2,'initialize',{protocolVersion:'2024-11-05'}))).error.code,-32602);
 assert.equal((await h.handle(req(3,'tools/list',{}))).error.code,-32000);
 assert.equal(await h.handle({jsonrpc:'2.0',method:'notifications/initialized'}),null);
 assert.equal((await h.handle(req(4,'ping',{}))).result instanceof Object,true);
});
test('read-only authorized discovery and call',async()=>{
 const h=await boot(setup());
 assert.deepEqual((await h.handle(req(1,'tools/list',{}))).result.tools.map(x=>x.name),['wardveil.status@1.0.0']);
 assert.equal((await h.handle(req(2,'tools/call',{name:'wardveil.status@1.0.0',arguments:{}}))).result.content[0].text,'{\"state\":\"ok\"}');
});
test('unauthorized scope cannot discover or invoke',async()=>{
 let called=0;const h=await boot(setup({...actor,scopes:[]},()=>true,async()=>{called++;return 'oops';}));
 assert.deepEqual((await h.handle(req(1,'tools/list',{}))).result.tools,[]);
 assert.equal((await h.handle(req(2,'tools/call',{name:'wardveil.status@1.0.0'}))).error.code,-32602);
 assert.equal(called,0);
});
test('invalid calls and unknown methods do not reach owner',async()=>{
 let called=0;const h=await boot(setup(actor,()=>true,async()=>{called++;return 'ok';}));
 assert.equal((await h.handle(req(1,'tools/call',{name:'wardveil.status@1.0.0',arguments:{extra:1}}))).error.code,-32602);
 assert.equal((await h.handle(req(2,'resources/list',{}))).error.code,-32601);
 assert.equal((await h.handle({jsonrpc:'2.0',id:3,method:'tools/list',evil:true})).error.code,-32600);
 assert.equal(called,0);
});
test('owner errors and oversized output are contained',async()=>{
 for(const fn of [async()=>{throw Error('secret')},async()=> 'x'.repeat(129)]){
  const result=await (await boot(setup(actor,()=>true,fn))).handle(req(1,'tools/call',{name:'wardveil.status@1.0.0'}));
  assert.equal(result.result.isError,true);assert.equal(JSON.stringify(result).includes('secret'),false);
 }
});
test('timeout and concurrency admission remain bounded for uncooperative owners',async()=>{
 const registry=new CapabilityRegistry();registry.register({...capability,timeoutMs:25});
 let release, calls=0, signal;
 const invoke=(_item,_ctx,{signal:abortSignal})=>{calls++;signal=abortSignal;return new Promise(resolve=>{release=resolve;});};
 const h=await boot(createMcpFixture({registry,context:actor,authorize:()=>true,invoke,maxConcurrent:1}));
 const call=id=>h.handle(req(id,'tools/call',{name:'wardveil.status@1.0.0'}));
 const pending=call(1);
 await new Promise(resolve=>setTimeout(resolve,5));
 assert.equal((await call(2)).result.isError,true);assert.equal(calls,1);
 assert.equal((await pending).result.isError,true);
 assert.equal(signal.aborted,true);
 assert.equal((await call(3)).result.isError,true);assert.equal(calls,1);
 release('done');
 await new Promise(resolve=>setTimeout(resolve,5));
 const next=call(4);
 await new Promise(resolve=>setTimeout(resolve,5));
 assert.equal(calls,2);
 release('done');
 assert.equal((await next).result.isError,false);
});

test('separate MCP fixtures share eight owner slots and retain them through timeout',async()=>{
 const registry=new CapabilityRegistry();registry.register({...capability,timeoutMs:80});
 const release=[];let calls=0;
 const invoke=()=>{calls++;return new Promise(resolve=>release.push(resolve));};
 const handlers=await Promise.all(Array.from({length:9},()=>boot(createMcpFixture({
  registry,context:actor,authorize:()=>true,invoke,maxConcurrent:1}))));
 const call=(h,id)=>h.handle(req(id,'tools/call',{name:'wardveil.status@1.0.0'}));
 const pending=handlers.slice(0,8).map((h,i)=>call(h,i));
 await Promise.resolve();
 try {
  assert.equal(calls,8);
  assert.equal((await call(handlers[8],9)).result.isError,true);
  assert.equal(calls,8);
  assert.ok((await Promise.all(pending)).every(r=>r.result.isError));
  assert.equal((await call(handlers[8],10)).result.isError,true);
  assert.equal(calls,8);
 } finally {
  release.forEach(done=>done('late result'));
 }
 await new Promise(resolve=>setImmediate(resolve));
 const resumed=call(handlers[8],11);
 await Promise.resolve();
 assert.equal(calls,9);
 release[8]('ok');
 assert.equal((await resumed).result.isError,false);
});

test('scope revoked before deferred dispatch prevents owner invocation',async()=>{
 const context={...actor,scopes:[...actor.scopes]};let calls=0;
 const h=await boot(setup(context,()=>true,()=>{calls++;return 'ok';}));
 const pending=h.handle(req(1,'tools/call',{name:'wardveil.status@1.0.0'}));
 context.scopes.length=0;
 assert.equal((await pending).result.isError,true);
 assert.equal(calls,0);
});

test('scope, tenant or policy revoked during owner work suppresses result',async()=>{
 for(const [revoke,deny] of [[c=>{c.scopes.length=0;},false],[c=>{c.tenant='different';},false],[c=>{c.actor='different';},false],[()=>{},true]]){
  const context={...actor,scopes:[...actor.scopes]};let allowed=true,release;
  const h=await boot(setup(context,()=>allowed,()=>new Promise(resolve=>{release=resolve;})));
  const pending=h.handle(req(1,'tools/call',{name:'wardveil.status@1.0.0'}));
  await Promise.resolve();
  assert.equal(typeof release,'function');
  revoke(context);
  if(deny)allowed=false;
  release('private owner output');
  const reply=await pending;
  assert.equal(reply.result.isError,true);
  assert.doesNotMatch(JSON.stringify(reply),/private owner output/);
 }
});
