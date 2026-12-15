// SPDX-License-Identifier: Apache-2.0
import test from 'node:test';
import assert from 'node:assert/strict';
import { evaluateWorkOwnership as check } from './work-ownership.mjs';
const milestone = { service: 'plane', kind: 'milestone', key: 'fictional-release', title: 'Release readiness' };
const task = { service: 'vikunja', kind: 'task', key: 'fictional-recovery-check', title: 'Run isolated recovery check' };
const run = (request = task, records = [], complete = true) =>
  check(JSON.stringify({ request, inventory: { complete, records } }));
const reason = (r, expected) => assert.equal(r.reason, expected);
test('correct dedicated owner is eligible, never authorized', () => {
  assert.deepEqual(run(), { status: 'eligible', reason: 'distinct_owner_record' });
  assert.equal(run(milestone).status, 'eligible');
});
test('wrong owner and unknown kinds are refused', () => {
  reason(run({ ...task, service: 'plane' }), 'wrong_owner');
  reason(run({ ...milestone, service: 'vikunja' }), 'wrong_owner');
  reason(run({ ...task, kind: '__proto__' }), 'invalid_request');
});
test('missing or incomplete inventory cannot authorize creation', () => {
  reason(run(task, [], false), 'inventory_unverified');
  reason(check('{}'), 'inventory_unverified');
  reason(run(task, [], 'true'), 'inventory_unverified');
});
test('same owner key reuses rather than creating a duplicate', () => {
  assert.equal(run(task, [task]).status, 'reuse');
  reason(run({ ...task, kind: 'recurring_task' }, [task]), 'key_conflict');
});
test('cross-service same key and normalized title are blocked', () => {
  reason(run({ ...task, key: milestone.key }, [milestone]), 'cross_service_overlap');
  reason(run({ ...task, title: 'ＲＥＬＥＡＳＥ—readiness' }, [milestone]), 'cross_service_overlap');
});
test('same title with a different key needs review', () => {
  reason(run({ ...task, key: 'other' }, [task]), 'title_overlap');
});
test('distinct actionable work can reference a verified other owner', () => {
  assert.equal(run({ ...task, reference: { service: 'plane', key: milestone.key } }, [milestone]).status, 'eligible');
});
test('references cannot override cross-service overlap', () => {
  reason(run({ ...task, title: milestone.title, reference: { service: 'plane', key: milestone.key } }, [milestone]), 'cross_service_overlap');
});
test('missing, same-owner, misowned or self references are denied', () => {
  reason(run({ ...task, reference: { service: 'plane', key: milestone.key } }), 'reference_unverified');
  reason(run({ ...task, reference: { service: 'vikunja', key: task.key } }, [task]), 'invalid_reference');
  reason(run({ ...task, reference: { service: 'vikunja', key: 'other' } }), 'invalid_reference');
  reason(run({ ...task, reference: { service: 'plane', key: milestone.key } }, [{ ...milestone, kind: 'task' }]), 'reference_unverified');
});
test('strict data shape rejects mirrored descriptions and invalid inputs', () => {
  reason(run({ ...task, description: 'mirrored content' }), 'invalid_request');
  reason(run({ ...task, title: '   ' }), 'invalid_request');
  reason(run({ ...task, title: 'a\nb' }), 'invalid_request');
  reason(check('not json'), 'invalid_input');
  reason(check({}), 'invalid_input');
  reason(check('x'.repeat(524289)), 'invalid_input');
});
test('inventory bounds and duplicate IDs fail closed', () => {
  reason(run(task, [milestone, milestone]), 'invalid_inventory');
  reason(run(task, [{ ...milestone, extra: 'x' }]), 'invalid_inventory');
  reason(run(task, Array.from({ length: 2001 }, (_, i) => ({ ...milestone, key: 'id' + i }))), 'invalid_inventory');
});
test('fixed outcome contains no title, identity, description or link', () => {
  const output = run({ ...task, title: 'fictional private detail' }, []);
  assert.deepEqual(Object.keys(output).sort(), ['reason', 'status']);
  assert.doesNotMatch(JSON.stringify(output), /fictional|private|detail/);
  assert.ok(Object.isFrozen(output));
});

test('hostile JSON kind cannot throw during property key coercion', () => {
  reason(run({ ...task, kind: { toString: null } }), 'invalid_request');
  reason(run(task, [{ ...milestone, kind: { toString: null } }]), 'invalid_inventory');
});
