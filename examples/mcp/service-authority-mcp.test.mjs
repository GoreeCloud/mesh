import test from 'node:test';
import assert from 'node:assert/strict';
import {SERVICE_AUTHORITIES,createServiceAuthorityMcpFixture} from './service-authority-mcp.mjs';
const request=(id,method,params)=>({jsonrpc:'2.0',id,method,params});
const context=(scopes=SERVICE_AUTHORITIES.map(s=>s+'.status.read'))=>({actor:'fixture',tenant:'synthetic',authenticated:true,scopes});
const setup=(overrides={})=>createServiceAuthorityMcpFixture({context:context(),authorize:()=>true,permit:()=>true,transport:async()=>({state:'ok'}),...overrides});
async function boot(f){
 assert.equal((await f.handle(request(1,'initialize',{protocolVersion:'2025-06-18'}))).result.protocolVersion,'2025-06-18');
 await f.handle({jsonrpc:'2.0',method:'notifications/initialized'});return f;
}
const call=(f,s,args={})=>f.handle(request(3,'tools/call',{name:s+'.status@1.0.0',arguments:args}));
test('fifteen authorities register and return only synthetic status with exact owner routing',async()=>{
 assert.equal(SERVICE_AUTHORITIES.length,15);
 const observed=[];const f=await boot(setup({permit:(_a,r)=>r.operation==='status.read',transport:async(r)=>{observed.push(r.service);return {state:'ok'};}}));
 const tools=(await f.handle(request(2,'tools/list',{}))).result.tools;
 assert.deepEqual(tools.map(x=>x.name),SERVICE_AUTHORITIES.map(s=>s+'.status@1.0.0'));
 for(const s of SERVICE_AUTHORITIES){const r=(await call(f,s)).result;assert.equal(r.isError,false);assert.deepEqual(JSON.parse(r.content[0].text),{service:s,state:'ok',mode:'synthetic-only'});}
 assert.deepEqual(observed,SERVICE_AUTHORITIES);
});
test('service-specific scopes and Mesh authorization prevent cross-service calls',async()=>{
 let count=0;const f=await boot(setup({context:context(['plane.status.read','vikunja.status.read']),authorize:(_a,c)=>c.owner==='plane',transport:async()=>{count++;return {state:'ok'};}}));
 assert.deepEqual((await f.handle(request(2,'tools/list',{}))).result.tools.map(x=>x.name),['plane.status@1.0.0']);
 for(const s of SERVICE_AUTHORITIES.filter(s=>s!=='plane'))assert.equal((await call(f,s)).error.code,-32602);
 assert.equal(count,0);assert.equal((await call(f,'plane')).result.isError,false);assert.equal(count,1);
});
test('owner denial, error, or nonboolean permit blocks transport',async()=>{
 for(const permit of [()=>false,()=>1,()=>{throw new Error('private');}]){
  let count=0;const f=await boot(setup({permit,transport:async()=>{count++;return {state:'ok'};}}));
  const r=(await call(f,'opencloud')).result;assert.equal(r.isError,true);assert.equal(count,0);assert.equal(r.content[0].text,'Owner unavailable');
 }
});
test('unknown service, uninitialized request and caller-controlled parameters are rejected',async()=>{
 let count=0;const f=setup({transport:async()=>{count++;return {state:'ok'};}});
 assert.equal((await call(f,'opencloud')).error.code,-32000);await boot(f);
 assert.equal((await call(f,'unknown')).error.code,-32602);
 assert.equal((await call(f,'opencloud',{url:'https://example.test',method:'POST'})).error.code,-32602);
 assert.equal(count,0);
});
test('malformed and extra-field transport output fails closed without reading accessors',async()=>{
 let getter=0;const value={get state(){getter++;return 'ok';}};
 for(const body of [{state:'ok',secret:'do not expose'},{state:'unknown'},null,value]){
  const f=await boot(setup({transport:async()=>body}));
  const r=(await call(f,'docmost')).result;assert.equal(r.isError,true);assert.equal(r.content[0].text,'Owner unavailable');
 }
 assert.equal(getter,0);
});
test('revoked scope is rechecked at call time',async()=>{
 const actor=context(['mitra.status.read']);let count=0;const f=await boot(setup({context:actor,transport:async()=>{count++;return {state:'ok'};}}));
 assert.equal((await f.handle(request(2,'tools/list',{}))).result.tools.length,1);
 actor.scopes=['plane.status.read'];assert.equal((await call(f,'mitra')).error.code,-32602);assert.equal(count,0);
});
test('timed-out owner permit cannot start transport after cancellation',async()=>{
 let release,count=0;const f=await boot(setup({permit:()=>new Promise(r=>{release=r;}),transport:async()=>{count++;return {state:'ok'};}}));
 assert.equal((await call(f,'netbird')).result.isError,true);release(true);await new Promise(r=>setImmediate(r));assert.equal(count,0);
});
test('options reject unexpected keys and getters',()=>{
 let getter=0;assert.throws(()=>createServiceAuthorityMcpFixture({context:context(),authorize:()=>true,permit:()=>true,get transport(){getter++;return ()=>({state:'ok'});}}),TypeError);
 assert.throws(()=>setup({endpoint:'https://example.test'}),TypeError);assert.equal(getter,0);
});
