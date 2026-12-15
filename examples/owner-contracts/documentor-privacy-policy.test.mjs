import test from 'node:test';
import assert from 'node:assert/strict';
import {parseChoicesDecision,PRIVACY_POLICY_SOURCE} from './documentor-privacy-policy.mjs';
test('exact Choices grant only, all other responses deny',()=>{
  assert.equal(parseChoicesDecision('GRANTED (local demonstration only)\n'),true);
  for(const raw of ['DENIED (default or withdrawn)\n','GRANTED','GRANTED (local demonstration only)','GRANTED (local demonstration only)\nDENIED\n','GRANTED (local demonstration only)\r\n',' GRANTED (local demonstration only)\n',null,true,{},'x'.repeat(256)])
    assert.equal(parseChoicesDecision(raw),false);
});
test('fixed purpose and notice match native Choices declaration',()=>{
  assert.equal(PRIVACY_POLICY_SOURCE.purpose,'synthetic-documentor-metadata-status');
  assert.equal(PRIVACY_POLICY_SOURCE.noticeVersion,'1');
  assert.ok(Object.isFrozen(PRIVACY_POLICY_SOURCE));
});
