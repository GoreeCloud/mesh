import test from 'node:test';
import assert from 'node:assert/strict';
import {parseIdentityDecision,fixturePolicyRequest} from './documentor-identity-policy.mjs';
test('only exact explicit allow admits',()=>{
  assert.equal(parseIdentityDecision('{"allowed":true,"reason":"explicit_allow"}\n'),true);
  for(const raw of [
    '{"allowed":false,"reason":"explicit_deny"}\n',
    '{"allowed":false,"reason":"default_deny"}\n',
    '{"allowed":false,"reason":"inactive_subject"}\n',
    '{"allowed":true,"reason":"default_deny"}\n',
    '{"allowed":true,"allowed":true,"reason":"explicit_allow"}\n',
    '{"allowed":true,"reason":"explicit_allow","subject":"private"}\n',
    '{"allowed":1,"reason":"explicit_allow"}\n',
    '{"allowed":true,"reason":"explicit_allow"}',null,'x'.repeat(257)])
    assert.equal(parseIdentityDecision(raw),false);
});
test('trusted fixed fixture requests model deny precedence and withdrawal',()=>{
  const a=fixturePolicyRequest('allow');
  assert.equal(a.subject,'fixture.reader');
  assert.equal(a.resource,'documentor.metadata.status');
  assert.equal(a.action,'status.read');
  assert.deepEqual(a.grants,[{subject:a.subject,resource:a.resource,action:a.action,effect:'allow'}]);
  assert.equal(fixturePolicyRequest('denied').grants[1].effect,'deny');
  assert.equal(fixturePolicyRequest('inactive').active,false);
  assert.deepEqual(fixturePolicyRequest('revoked').grants,[]);
  assert.throws(()=>fixturePolicyRequest('arbitrary'));
});
