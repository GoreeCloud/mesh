import test from 'node:test';
import assert from 'node:assert/strict';
import {createSummaryFixture,ownerCommand} from './local-service-summary-mcp.mjs';
const req=(id,method,params)=>({jsonrpc:'2.0',id,method,params});
const ids=['plane.projects-summary','vikunja.projects-summary','kopia.snapshots-summary','radicale.collections-summary','ntfy.latest-summary','authentik.account-check'];
const data={
 [ids[0]]:{results:[{name:'private fixture',id:'secret'}],total_count:10},
 [ids[1]]:[{id:1,title:'private fixture'}],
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

test('NetBird and AdGuard summaries expose only bounded counts and flags',async()=>{
 const peers='netbird.peers-summary',dns='adguard.protection-summary';
 const f=await boot([peers,dns],async id=>id===peers?[{connected:true,name:'private fixture',ip:'private address'},{connected:false}]:{protection_enabled:true,running:true,secret:'private fixture'});
 const p=JSON.parse((await call(f,peers)).result.content[0].text);
 const a=JSON.parse((await call(f,dns)).result.content[0].text);
 assert.deepEqual(p,{service:'netbird',operation:peers,mode:'owner-local',returned:2,connected:1,coverage:'returned-peers-only'});
 assert.deepEqual(a,{service:'adguard',operation:dns,mode:'owner-local',protection_enabled:true,running:true});
 assert.deepEqual(ownerCommand(peers),{args:['list','peers'],file:true,exe:'gc-netbird'});
 assert.deepEqual(ownerCommand(dns),{args:['api','adguard','GET','/control/status'],file:true});
 assert.equal((await call(f,peers,{path:'/api/setup-keys'})).error.code,-32602);
 const limited=await boot([dns],async()=>({protection_enabled:true,running:true}));
 assert.equal((await call(limited,peers)).error.code,-32602);
});
test('new summaries fail closed on malformed or overlarge data',async()=>{
 for(const [id,bad] of [['netbird.peers-summary',[{connected:'true'}]],['netbird.peers-summary',Array(1001).fill({connected:true})],['adguard.protection-summary',{running:true,protection_enabled:'true'}]]){
  const f=await boot([id],async()=>bad);
  assert.equal((await call(f,id)).result.isError,true);
 }
});

test('network and DNS aggregate operations preserve privacy and exact scope',async()=>{
 const fixtures={
 'netbird.groups-summary':[{name:'private fixture'}],
 'netbird.networks-summary':[],
 'netbird.policies-summary':[{enabled:true,name:'private fixture'},{enabled:false}],
 'netbird.dns-zones-summary':[{enabled:true,domain:'private fixture'}],
 'adguard.rewrites-summary':[{domain:'private fixture'}],
 'adguard.filtering-summary':{enabled:true,filters:[{enabled:true,url:'private fixture'},{enabled:false}],user_rules:['private fixture']},
 'adguard.statistics-summary':{num_dns_queries:10,num_blocked_filtering:2,time_units:'hours',top_clients:['private fixture']}
 };
 const ids=Object.keys(fixtures),f=await boot(ids,async id=>fixtures[id]);
 for(const id of ids){const r=await call(f,id);assert.equal(r.result.isError,false,id);assert.doesNotMatch(r.result.content[0].text,/private fixture/);}
 assert.equal(JSON.parse((await call(f,ids[2])).result.content[0].text).enabled,1);
 assert.equal(JSON.parse((await call(f,ids[5])).result.content[0].text).enabled_filters,1);
 assert.equal(JSON.parse((await call(f,ids[6])).result.content[0].text).dns_queries,10);
 assert.deepEqual(ownerCommand(ids[3]),{args:['list','dns-zones'],file:true,exe:'gc-netbird'});
 assert.deepEqual(ownerCommand(ids[6]),{args:['api','adguard','GET','/control/stats'],file:true});
 assert.equal((await call(f,ids[0],{path:'/api/setup-keys'})).error.code,-32602);
 const narrow=await boot([ids[0]],async()=>[]);assert.equal((await call(narrow,ids[6])).error.code,-32602);
});
test('aggregate validation refuses malformed responses',async()=>{
 for(const [id,bad] of [['netbird.groups-summary',Array(1001).fill({})],['netbird.policies-summary',[{enabled:'true'}]],['adguard.rewrites-summary',[null]],['adguard.filtering-summary',{enabled:true,filters:[{}],user_rules:[]}],['adguard.statistics-summary',{num_dns_queries:1,num_blocked_filtering:2,time_units:'hours'}]]){
  const f=await boot([id],async()=>bad);assert.equal((await call(f,id)).result.isError,true,id);
 }
});

test('version-specific project pagination is minimal and preserves provider discrepancy',async()=>{
 const p='plane.projects-page-summary',v='vikunja.projects-v2-summary';
 const f=await boot([p,v],async id=>id===p?{results:[{name:'private project'}],count:1,total_count:2,next_cursor:'private cursor',next_page_results:true}:{items:[{id:1,name:'private project'},{id:-2,name:'private filter'}],page:1,per_page:20,total:1,total_pages:1});
 const a=JSON.parse((await call(f,p)).result.content[0].text);
 const b=JSON.parse((await call(f,v)).result.content[0].text);
 assert.deepEqual(a,{service:'plane',operation:p,mode:'owner-local',returned:1,reported_total:2,has_next:true,coverage:'first-page-at-most-20'});
 assert.deepEqual(b,{service:'vikunja',operation:v,mode:'owner-local',returned:2,projects:1,saved_filters:1,reported_total:1,reported_pages:1,count_mismatch:false,coverage:'first-project-page-at-most-20-plus-saved-filters'});
 assert.doesNotMatch(JSON.stringify([a,b]),/private project|private cursor/);
 assert.equal((await call(f,p,{path:'/unapproved'})).error.code,-32602);
 const limited=await boot([v],async()=>({}));
 assert.equal((await call(limited,p)).error.code,-32602);
});
test('pagination contracts reject malformed pages and do not use cursor presence as next-page evidence',async()=>{
 const p='plane.projects-page-summary',v='vikunja.projects-v2-summary';
 const terminal={results:[{}],count:1,total_count:1,next_cursor:'opaque',next_page_results:false};
 const f=await boot([p],async()=>terminal);
 assert.equal(JSON.parse((await call(f,p)).result.content[0].text).has_next,false);
 for(const [id,value] of [[p,{...terminal,count:2}],[p,{...terminal,next_page_results:true}],[v,{items:[],page:2,per_page:20,total:0,total_pages:0}],[v,{items:Array.from({length:21},(_,i)=>({id:i+1})),page:1,per_page:20,total:21,total_pages:2}]]){
  const invalid=await boot([id],async()=>value);
  assert.equal((await call(invalid,id)).result.isError,true);
 }
});
test('scoped owner outage fails closed then recovers without reinitialization',async()=>{
 const id='plane.projects-page-summary';let tries=0;
 const f=await boot([id],async()=>{if(++tries===1)throw new Error('private upstream outage');return {results:[{}],count:1,total_count:1,next_page_results:false};});
 const down=await call(f,id);assert.equal(down.result.isError,true);assert.equal(down.result.content[0].text,'Owner unavailable');
 const up=await call(f,id);assert.equal(up.result.isError,false);assert.equal(tries,2);
});

test('saved filters do not consume project page capacity or create false count alarms',async()=>{
 const id='vikunja.projects-v2-summary';
 const rows=Array.from({length:20},(_,i)=>({id:i+1})).concat([{id:-7},{id:-8}]);
 const f=await boot([id],async()=>({items:rows,page:1,per_page:20,total:21,total_pages:2}));
 const x=JSON.parse((await call(f,id)).result.content[0].text);
 assert.equal(x.projects,20);assert.equal(x.saved_filters,2);assert.equal(x.returned,22);assert.equal(x.count_mismatch,false);
 const empty=await boot([id],async()=>({items:[{id:-7}],page:1,per_page:20,total:0,total_pages:0}));
 const e=JSON.parse((await call(empty,id)).result.content[0].text);assert.equal(e.projects,0);assert.equal(e.saved_filters,1);assert.equal(e.count_mismatch,false);
});
test('unexpected positive project counts and duplicate or invalid identities are not concealed',async()=>{
 const id='vikunja.projects-v2-summary';
 const f=await boot([id],async()=>({items:[{id:1},{id:-7}],page:1,per_page:20,total:2,total_pages:1}));
 assert.equal(JSON.parse((await call(f,id)).result.content[0].text).count_mismatch,true);
 for(const items of [[{id:1},{id:1}],[{id:-7},{id:-7}],[{id:0}],[{id:'1'}],[{}]]){
  const f=await boot([id],async()=>({items,page:1,per_page:20,total:1,total_pages:1}));
  assert.equal((await call(f,id)).result.isError,true);
 }
});

test('v1 project summary also separates appended saved filters from paginated projects',async()=>{
 const id='vikunja.projects-summary';
 const rows=Array.from({length:20},(_,i)=>({id:i+1})).concat([{id:-1,name:'private filter'}]);
 const f=await boot([id],async()=>rows);
 const r=await call(f,id);assert.equal(r.result.isError,false);
 assert.deepEqual(JSON.parse(r.result.content[0].text),{service:'vikunja',operation:id,mode:'owner-local',returned:21,projects:20,saved_filters:1,coverage:'first-project-page-at-most-20-plus-saved-filters'});
 assert.doesNotMatch(r.result.content[0].text,/private filter/);
 for(const bad of [[{id:1},{id:1}],[{id:-1},{id:-1}],Array.from({length:21},(_,i)=>({id:i+1})),[{id:0}]]){
  const f=await boot([id],async()=>bad);assert.equal((await call(f,id)).result.isError,true);
 }
});
