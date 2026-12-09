import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {evaluateEvidence, MAX_BYTES} from './isolation-evidence.mjs';
const pins=JSON.parse(readFileSync(new URL('./isolation-evidence-pins.json',import.meta.url),'utf8')).pins;
function fixture() {
  let n=0;
  return pins.map(p=>({repo:p.repo,number:p.pr,headRefOid:p.head,state:'OPEN',isDraft:true,
    checks:p.checks.map(k=>{const [workflowName,name]=k.split('|');return {name,workflowName,
      status:'COMPLETED',conclusion:'SUCCESS',detailsUrl:'https://github.com/GoreeCloud/'+p.repo+'/actions/runs/1/job/'+(++n)};})}));
}
const evaluate=v=>evaluateEvidence(JSON.stringify(v));
test('exact six-source snapshot match is explicitly not production admission',()=>{
  const result=evaluate(fixture().reverse());
  assert.deepEqual(result,{matched:true,reason:'supplied_pinned_draft_checks_match',platforms:6,checks:23,productionReady:false});
});
test('missing, duplicate, stale or substituted records deny',()=>{
  for(const mutate of [
    s=>s.pop(),s=>s[1]=s[0],s=>s[0].headRefOid='0'.repeat(40),s=>s[0].number++,s=>s[0].repo='foreign',
    s=>s[0].isDraft=false,s=>s[0].state='MERGED',s=>s[0].payload='synthetic-private',
    s=>s[0].checks.pop(),s=>s[0].checks[0].name='wrong',
    s=>s[0].checks[0].workflowName='wrong',s=>s[0].checks[0].conclusion='SKIPPED',
    s=>s[0].checks[0].conclusion='FAILURE',s=>s[0].checks[0].status='IN_PROGRESS',
    s=>s[0].checks[0].detailsUrl='https://example.org/job/1',
    s=>s[0].checks[0].detailsUrl=s[0].checks[1].detailsUrl,
    s=>s[0].checks[0].token='synthetic-private',
  ]) {
    const s=fixture();mutate(s);const result=evaluate(s);
    assert.equal(result.matched,false);assert.equal(result.productionReady,false);
    assert.equal(JSON.stringify(result).includes('synthetic-private'),false);
  }
});
test('bounded input and fixed output on invalid data',()=>{
  for(const raw of [null,'{','null','[]',' '.repeat(MAX_BYTES+1)]) {
    const r=evaluateEvidence(raw);assert.equal(r.matched,false);assert.equal(r.productionReady,false);
  }
});
