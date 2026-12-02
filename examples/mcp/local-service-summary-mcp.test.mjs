import test from 'node:test';
import assert from 'node:assert/strict';
import {createSummaryFixture,ownerCommand} from './local-service-summary-mcp.mjs';
const req=(id,method,params)=>({jsonrpc:'2.0',id,method,params});
const ids=['plane.projects-summary','vikunja.projects-summary','kopia.snapshots-summary','radicale.collections-summary','ntfy.latest-summary','authentik.account-check'];
const data={
 [ids[0]]:{results:[{name:'private fixture',id:'secret'}],total_count:10},
 [ids[1]]:[{title:'private fixture'}],
 [ids[2]]:'PASS kopia snapshot-summary: 7 entries returned (at most one per source, not total snapshots); source details suppressed\n',
 [ids[3]]:{check:'scoped-dav-collections',state:'passed',calendars:2,addressbooks:1},
 [ids[4]]:{check:'protected-topic-read',state:'passed',latest_message_available:false},
 [ids[5]]:{check:'authenticated-service-account',state:'passed'}
};
async function boot(allowed,read){
 const f=createSummaryFixture({allowed,read});await f.handle(req(1,'initialize',{protocolVersion:'2025-06-18'}));await f.handle({jsonrpc:'2.0',method:'notifications/initialized'});return f;
}
const call=(f,id,args={})=>f.handle(req(3,'tools/call',{name:id+'@1.0.0',arguments:args}));
test('six exact operations project only approved counts/booleans; no raw record fields',async()=>{
 const f=await boot(ids,async id=>data[id]);
 const out=[];
 for(const id of ids){const r=await call(f,id);assert.equal(r.result.isError,false);out.push(JSON.parse(r.result.content[0].text));}
 assert.deepEqual(out.map(x=>x.operation),ids);assert.equal(out[0].returned,1);assert.equal(out[1].returned,1);assert.equal(out[2].returned,7);assert.equal(out[3].calendars,2);assert.equal(out[4].latest_message_available,false);assert.equal(out[5].authenticated_service_account,true);
 assert.doesNotMatch(JSON.stringify(out),/private fixture|secret|total_count/);
});
test('exact per-operation scope, no caller arguments or cross-owner invocation',async()=>{
 let calls=0;const f=await boot([ids[0]],async id=>{calls++;return data[id];});
 assert.deepEqual((await f.handle(req(2,'tools/list',{}))).result.tools.map(x=>x.name),[ids[0]+'@1.0.0']);
 assert.equal((await call(f,ids[1])).error.code,-32602);assert.equal((await call(f,ids[0],{path:'/secret'})).error.code,-32602);assert.equal(calls,0);
 assert.equal((await call(f,ids[0])).result.isError,false);assert.equal(calls,1);
});
test('malformed response, secret fields in summary, missing auth and invalid shapes fail closed',async()=>{
 for(const [id,bad] of [[ids[0],{results:'invalid'}],[ids[1],Array(21).fill({})],[ids[2],'secret output'],[ids[3],{...data[ids[3]],secret:'fixture'}],[ids[4],{...data[ids[4]],latest_message_available:'false'}],[ids[5],{check:'authenticated-service-account',state:'not_verified'}]]){
  const f=await boot([id],async()=>bad);const r=await call(f,id);assert.equal(r.result.isError,true);assert.equal(r.result.content[0].text,'Owner unavailable');
 }
 const f=await boot([ids[3]],async()=>{throw new Error('private credential missing');});assert.equal((await call(f,ids[3])).result.content[0].text,'Owner unavailable');
});
test('fixed read-only CLI operations and rejected scopes',()=>{
 assert.deepEqual(ownerCommand(ids[0]),{args:['api','plane','GET','/api/v1/workspaces/goreecloud/projects/'],file:true});
 assert.deepEqual(ownerCommand(ids[1]),{args:['api','vikunja','GET','/api/v1/projects?per_page=20&page=1'],file:true});
 assert.deepEqual(ownerCommand(ids[2]),{args:['service','native','kopia','snapshot-summary'],file:false});
 assert.deepEqual(ownerCommand(ids[3]).args,['scoped-read','radicale','collections']);
 assert.deepEqual(ownerCommand(ids[4]).args,['scoped-read','ntfy','latest-summary']);
 assert.deepEqual(ownerCommand(ids[5]).args,['auth-check','authentik']);
 for(const allowed of [[],[ids[0],ids[0]],['__proto__'],['plane.delete']])assert.throws(()=>createSummaryFixture({allowed,read:()=>{}}));
 assert.throws(()=>ownerCommand('constructor'));
});
