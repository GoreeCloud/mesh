import test from 'node:test';
import assert from 'node:assert/strict';
import {parseSecurityDecision,SECURITY_POLICY_SOURCE} from './documentor-security-policy.mjs';
test('exact native synthetic security allow only',()=>{
  assert.equal(parseSecurityDecision('ALLOWED (synthetic Wardveil assessment only)\n'),true);
  for(const raw of ['DENIED (synthetic Wardveil assessment only)\n','ALLOWED','ALLOWED (synthetic Wardveil assessment only)\nDENIED\n','ALLOWED (synthetic Wardveil assessment only)\r\n',null,true,{}])
    assert.equal(parseSecurityDecision(raw),false);
  assert.equal(SECURITY_POLICY_SOURCE.operation,'documentor.metadata.status');
  assert.ok(Object.isFrozen(SECURITY_POLICY_SOURCE));
});
