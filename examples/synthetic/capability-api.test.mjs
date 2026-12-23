// SPDX-License-Identifier: Apache-2.0
import test from 'node:test';
import assert from 'node:assert/strict';
import { createCapabilityApi } from './capability-api.mjs';
import { createFixtureHarness } from './fixtures.mjs';

const id = 'mesh__fixture_alpha_status__status_read';
const ctx = { actor: 'fixture.reader' };
const options = { resolveActor: c => c?.actor,
  authorize: (actor, name) => actor === 'fixture.reader' && name === id };
const make = (settings = options) => createCapabilityApi(createFixtureHarness(), settings);
const discover = { version: '0.1', operation: 'discover' };
const read = { version: '0.1', operation: 'read', capability: id };

test('discovery only returns scoped capabilities', async () => {
  const api = make();
  assert.deepEqual((await api.request(discover, ctx)).capabilities.map(x=>x.id), [id]);
  assert.deepEqual((await api.request(discover, {actor:'fixture.stranger'})).capabilities, []);
  assert.equal((await api.request(discover, {})).ok, false);
});
test('read delegates to existing synthetic owner and projects status', async () => {
  const result = await make().request(read, ctx);
  assert.equal(result.ok, true);
  assert.equal(result.data.environment, 'synthetic-local-only');
});
test('unknown operations, version, actor spoofing and undeclared parameters fail closed', async () => {
  const api = make();
  for (const input of [{...read,actor:'fixture.reader'}, {...read,operation:'write'},
    {...read,version:'0.2'}, {...read,capability:'unknown'}, {...discover,capability:id},
    null, [], Object.defineProperty({...read}, 'extra', {get(){throw Error('getter');}})]) {
    assert.equal((await api.request(input,ctx)).ok,false);
  }
  assert.equal((await api.request(read,{actor:'fixture.stranger'})).ok,false);
});
test('policy exceptions and async decisions deny', async () => {
  for (const authorize of [()=>{throw Error('private');}, ()=>Promise.reject(Error('private')), ()=>Promise.resolve(true)]) {
    assert.deepEqual((await make({...options,authorize}).request(discover,ctx)).capabilities,[]);
    assert.equal((await make({...options,authorize}).request(read,ctx)).ok,false);
  }
});
