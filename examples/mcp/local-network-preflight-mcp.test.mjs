import test from 'node:test';
import assert from 'node:assert/strict';
import {createPreflightFixture,command} from './local-network-preflight-mcp.mjs';
const NB='netbird.empty-group-preflight',AG='adguard.test-rewrite-preflight';
async function boot(allowed,validate){const f=createPreflightFixture({allowed,validate});await f.handle({jsonrpc:'2.0',id:1,method:'initialize',params:{protocolVersion:'2025-06-18'}});await f.handle({jsonrpc:'2.0',method:'notifications/initialized'});return f;}
const call=(f,id,args)=>f.handle({jsonrpc:'2.0',id:2,method:'tools/call',params:{name:id+'@1.0.0',arguments:args}});
test('fixed dry-run only commands and validated proposals',async()=>{
 const observed=[];const f=await boot([NB,AG],async(id,p)=>{observed.push([id,p]);return true;});
 for(const [id,a] of [[NB,{name:'gc-test-demo'}],[AG,{domain:'demo.test',answer:'192.0.2.1'}]]){const r=JSON.parse((await call(f,id,a)).result.content[0].text);assert.equal(r.applied,false);assert.equal(r.network_sent,false);assert.equal(r.server_schema_verified,false);assert.equal(r.apply_available,false);assert.match(r.payload_sha256,/^[a-f0-9]{64}$/);}
 assert.deepEqual(observed[0],[NB,{name:'gc-test-demo',peers:[]}]);
 assert.deepEqual(command(NB,'/fixture').args,['create','groups','--data-file','/fixture','--dry-run']);
 assert.deepEqual(command(AG,'/fixture').args,['api','adguard','POST','/control/rewrite/add','--data-file','/fixture','--dry-run']);
 assert.throws(()=>command('adguard.apply','/fixture'));
});
test('rejects real domains, arbitrary commands, peer assignment and approval fields',async()=>{
 let n=0;const f=await boot([NB,AG],async()=>{n++;return true;});
 for(const [id,args] of [[NB,{name:'All'}],[NB,{name:'gc-test-demo',peers:['peer']}],[NB,{name:'gc-test-demo',apply:true}],[AG,{domain:'example.com',answer:'192.0.2.1'}],[AG,{domain:'demo.test',answer:'127.0.0.1'}],[AG,{domain:'demo.test',answer:'192.0.2.1',confirm_write:true}],[AG,{domain:'demo.test',answer:'192.0.2.1',path:'/control/dns_config'}]])assert.equal((await call(f,id,args)).error.code,-32602);
 assert.equal(n,0);
});
test('scope and validation failure are fail-closed',async()=>{
 const f=await boot([NB],async()=>false);assert.equal((await call(f,AG,{domain:'demo.test',answer:'192.0.2.1'})).error.code,-32602);assert.equal((await call(f,NB,{name:'gc-test-demo'})).result.isError,true);assert.throws(()=>createPreflightFixture({allowed:[NB,NB],validate:()=>true}));
});
