import test from 'node:test';
import assert from 'node:assert/strict';
import { setTimeout as delay } from 'node:timers/promises';
import { createIsolatedSyntheticOwner } from './isolated-owner.mjs';
import { createSyntheticHarness } from './harness.mjs';
import { manifest } from './fixtures.mjs';

const ID = 'fixture.alpha.status';
const owner = (mode, opts = {}) => createIsolatedSyntheticOwner({
  mode, deadlineMs: 700, maxConcurrent: 1, permit: () => true, ...opts,
});
const harness = adapter => createSyntheticHarness({
  manifest,
  adapters: { [ID]: adapter },
  meshPermit: () => true,
  timeoutMs: 950,
});
const read = h => h.read({ actor: 'fixture.reader', capabilityId: ID });
const grant = async (adapter, signal) => {
  assert.equal(await adapter.authorize('fixture.reader', manifest.capabilities[0], { signal }), true);
  return signal;
};

test('fixed-code subprocess returns an exact synthetic status to Mesh', async () => {
  for (const mode of ['ok', 'degraded']) {
    const adapter = owner(mode);
    assert.equal(adapter.activeCount(), 0);
    const value = await read(harness(adapter));
    assert.equal(value.ok, true);
    assert.equal(value.evidence_status, 'prototype');
    assert.equal(value.data.state, mode);
    assert.equal(new Date(value.data.observed_at).toISOString(), value.data.observed_at);
    assert.equal(adapter.activeCount(), 0);
  }
});

test('owner authorization remains default deny unless explicit true is supplied', async () => {
  for (const permit of [
    () => false, () => 'true', () => { throw Error('private policy'); },
  ]) {
    const adapter = owner('ok', { permit });
    const result = await read(harness(adapter));
    assert.equal(result.error.code, 'denied');
    assert.equal(adapter.activeCount(), 0);
  }
});

test('worker crash and oversized output cannot become synthetic success', async () => {
  for (const mode of ['crash', 'oversize']) {
    const adapter = owner(mode);
    const value = await read(harness(adapter));
    assert.equal(value.error.code, 'unavailable');
    // An oversized child's caller fails before OS process close; the lease
    // deliberately persists until the actual child exit is observed.
    for (let i = 0; i < 30 && adapter.activeCount(); i++) await delay(10);
    assert.equal(adapter.activeCount(), 0);
    assert.doesNotMatch(JSON.stringify(value), /secret|private|stack|token/);
  }
});

test('kill a stalled subprocess at the real deadline and free its slot', async () => {
  const adapter = owner('hang', { deadlineMs: 120 });
  const firstSignal = await grant(adapter, new AbortController().signal);
  const first = adapter.readStatus({ signal: firstSignal });
  assert.equal(adapter.activeCount(), 1);
  const saturatedSignal = await grant(adapter, new AbortController().signal);
  await assert.rejects(
    adapter.readStatus({ signal: saturatedSignal }),
    /isolated fixture unavailable/,
  );
  await assert.rejects(first, /isolated fixture unavailable/);
  for (let i = 0; i < 25 && adapter.activeCount(); i++) await delay(10);
  assert.equal(adapter.activeCount(), 0, 'a killed subprocess must actually close');
  // A further authorized request is admitted (but fails on its own deadline).
  const nextSignal = await grant(adapter, new AbortController().signal);
  await assert.rejects(
    adapter.readStatus({ signal: nextSignal }),
    /isolated fixture unavailable/,
  );
});

test('cooperative caller abort kills subprocess and cannot reuse active slot early', async () => {
  const controller = new AbortController();
  const adapter = owner('hang', { deadlineMs: 700 });
  await grant(adapter, controller.signal);
  const running = adapter.readStatus({ signal: controller.signal });
  assert.equal(adapter.activeCount(), 1);
  controller.abort();
  await assert.rejects(running, /isolated fixture unavailable/);
  for (let i = 0; i < 30 && adapter.activeCount(); i++) await delay(10);
  assert.equal(adapter.activeCount(), 0);
  await assert.rejects(
    adapter.readStatus({ signal: controller.signal }),
    /isolated fixture unavailable/,
  );
  assert.equal(adapter.activeCount(), 0);
});

test('noncooperative delayed child is killed before late synthetic status can arrive', async () => {
  const adapter = owner('late', { deadlineMs: 80 });
  const result = await read(harness(adapter));
  assert.ok(['unavailable', 'timed_out'].includes(result.error.code));
  for (let i = 0; i < 30 && adapter.activeCount(); i++) await delay(10);
  assert.equal(adapter.activeCount(), 0);
});

test('configuration and abort traps are rejected without executing getters', async () => {
  let touched = 0;
  const normal = { mode: 'ok', permit: () => true, deadlineMs: 100, maxConcurrent: 1 };
  const bad = Object.defineProperty({ ...normal }, 'mode', {
    get() { touched++; return 'ok'; },
  });
  for (const config of [
    bad, null, [], {}, { ...normal, mode: '/bin/sh' },
    { ...normal, maxConcurrent: 5 }, { ...normal, deadlineMs: 0 },
    { ...normal, shell: true },
    { ...normal, env: { TOKEN: 'private' } },
    new Proxy({}, { ownKeys() { throw Error('private'); } }),
  ]) assert.throws(() => createIsolatedSyntheticOwner(config), TypeError);
  assert.equal(touched, 0);
  const adapter = owner('ok');
  await assert.rejects(adapter.readStatus({ signal: null }), /isolated fixture unavailable/);
  assert.equal(adapter.activeCount(), 0);
});

test('untrusted direct worker contexts cannot execute getters or escape generic denial', async () => {
  let getterCalls = 0;
  let permitCalls = 0;
  const adapter = owner('ok', { permit: () => { permitCalls++; return true; } });
  const accessor = Object.defineProperty({}, 'signal', {
    get() { getterCalls++; throw new Error('private data'); },
  });
  const hostile = [
    accessor, null, [], { signal: null },
    { signal: new AbortController().signal, extra: 'unexpected' },
    new Proxy({}, { ownKeys() { throw new Error('private proxy data'); } }),
  ];
  for (const context of hostile) {
    assert.equal(await adapter.authorize('fixture.reader', manifest.capabilities[0], context), false);
    await assert.rejects(adapter.readStatus(context), /^Error: isolated fixture unavailable$/);
  }
  assert.equal(getterCalls, 0);
  assert.equal(permitCalls, 0);
  assert.equal(adapter.activeCount(), 0);
  assert.equal(adapter.launchesInWindow(), 0);
  assert.equal(await adapter.authorize('fixture.reader', manifest.capabilities[0],
    { signal: new AbortController().signal }), true);
  assert.equal(permitCalls, 1);
});

test('async owner policy sees an immutable checked descriptor after caller mutation', async () => {
  let continuePermit;
  let policyDescriptor;
  const adapter = owner('ok', {
    permit: (_actor, checked) => {
      policyDescriptor = checked;
      return new Promise(resolve => { continuePermit = resolve; });
    },
  });
  const callerOwned = { ...manifest.capabilities[0] };
  const signal = new AbortController().signal;
  const pending = adapter.authorize('fixture.reader', callerOwned, { signal });
  assert.equal(typeof continuePermit, 'function');
  assert.notEqual(policyDescriptor, callerOwned, 'policy must never see mutable input');
  assert.equal(Object.isFrozen(policyDescriptor), true);

  callerOwned.id = 'fixture.beta.status';
  callerOwned.owner = 'fixture.beta';
  callerOwned.sensitivity = 'personal';
  assert.equal(policyDescriptor.id, 'fixture.alpha.status');
  assert.equal(policyDescriptor.owner, 'fixture.alpha');
  assert.equal(policyDescriptor.sensitivity, 'synthetic');
  assert.deepEqual(Object.keys(policyDescriptor).sort(), [
    'evidence_status', 'id', 'operation', 'owner', 'sensitivity', 'version'
  ]);
  continuePermit(true);
  assert.equal(await pending, true);
  assert.equal((await adapter.readStatus({ signal })).state, 'ok');
  assert.equal(adapter.activeCount(), 0);
});

test('fixed-code owner denies permits for unrelated or forged capability identities', async () => {
  let permits = 0;
  let getterCalls = 0;
  const adapter = owner('ok', { permit: () => { permits++; return true; } });
  const wrong = [
    manifest.capabilities[1],
    { ...manifest.capabilities[0], owner: 'fixture.beta' },
    { ...manifest.capabilities[0], id: 'fixture.beta.status' },
    { ...manifest.capabilities[0], operation: 'status.write' },
    { ...manifest.capabilities[0], sensitivity: 'personal' },
    { ...manifest.capabilities[0], extra: 'unexpected' },
    Object.defineProperty({ ...manifest.capabilities[0] }, 'id', {
      get() { getterCalls++; return 'fixture.alpha.status'; },
    }),
    new Proxy({}, { ownKeys() { throw Error('private descriptor'); } }),
  ];
  const signal = new AbortController().signal;
  for (const capability of wrong) {
    assert.equal(await adapter.authorize('fixture.reader', capability, { signal }), false);
    await assert.rejects(adapter.readStatus({ signal }), /^Error: isolated fixture unavailable$/);
  }
  assert.equal(await adapter.authorize('not a valid actor', manifest.capabilities[0], { signal }), false);
  assert.equal(getterCalls, 0);
  assert.equal(permits, 0, 'hostile/unrelated capability never reaches owner policy');
  assert.equal(adapter.launchesInWindow(), 0);

  await grant(adapter, signal);
  assert.equal(await adapter.authorize('fixture.reader', manifest.capabilities[1], { signal }), false);
  await assert.rejects(adapter.readStatus({ signal }), /^Error: isolated fixture unavailable$/);
  assert.equal(permits, 1, 'later mismatched capability revoked prior read ticket');
  assert.equal(adapter.launchesInWindow(), 0);
});

test('direct synthetic owner reads require a single-use successful authorization', async () => {
  let permitted = true;
  let policyCalls = 0;
  const adapter = owner('ok', { permit: () => { policyCalls++; return permitted; } });
  const signal = new AbortController().signal;
  await assert.rejects(adapter.readStatus({ signal }), /^Error: isolated fixture unavailable$/);
  assert.equal(adapter.launchesInWindow(), 0, 'bypass must not start a child');

  await grant(adapter, signal);
  const result = await adapter.readStatus({ signal });
  assert.equal(result.state, 'ok');
  assert.equal(adapter.activeCount(), 0);
  assert.equal(adapter.launchesInWindow(), 1);
  await assert.rejects(adapter.readStatus({ signal }), /^Error: isolated fixture unavailable$/);
  assert.equal(adapter.launchesInWindow(), 1, 'used grant cannot spawn twice');

  permitted = false;
  assert.equal(await adapter.authorize('fixture.reader', manifest.capabilities[0], { signal }), false);
  await assert.rejects(adapter.readStatus({ signal }), /^Error: isolated fixture unavailable$/);
  assert.equal(policyCalls, 2);
  assert.equal(adapter.launchesInWindow(), 1);
});

test('late owner policy approval cannot defeat a newer authorization denial', async () => {
  let resolveFirst;
  let requests = 0;
  const adapter = owner('ok', {
    permit: () => ++requests === 1
      ? new Promise(resolve => { resolveFirst = resolve; })
      : false,
  });
  const signal = new AbortController().signal;
  const pending = adapter.authorize('fixture.reader', manifest.capabilities[0], { signal });
  assert.equal(typeof resolveFirst, 'function');
  assert.equal(await adapter.authorize('fixture.reader', manifest.capabilities[0], { signal }), false);
  resolveFirst(true);
  assert.equal(await pending, false, 'stale policy approval must not issue a ticket');
  await assert.rejects(adapter.readStatus({ signal }), /^Error: isolated fixture unavailable$/);
  assert.equal(adapter.activeCount(), 0);
  assert.equal(adapter.launchesInWindow(), 0);
});

test('pre-aborted signal cannot hide cancellation with an own property', async () => {
  const controller = new AbortController();
  controller.abort();
  Object.defineProperty(controller.signal, 'aborted', { value: false });
  let permits = 0;
  const adapter = owner('ok', { permit: () => { permits++; return true; } });
  assert.equal(await adapter.authorize('fixture.reader', manifest.capabilities[0], { signal: controller.signal }), false);
  await assert.rejects(adapter.readStatus({ signal: controller.signal }), /isolated fixture unavailable/);
  assert.equal(permits, 0);
  assert.equal(adapter.launchesInWindow(), 0);
});

test('earlier abort listener cannot suppress worker cancellation', async () => {
  const controller = new AbortController();
  controller.signal.addEventListener('abort', event => event.stopImmediatePropagation());
  const adapter = owner('ok');
  await grant(adapter, controller.signal);
  const work = adapter.readStatus({ signal: controller.signal });
  controller.abort();
  await assert.rejects(work, /isolated fixture unavailable/);
  await adapter.shutdownAndWait();
  assert.equal(adapter.activeCount(), 0);
});

test('shadowed listener hooks are refused before policy or worker launch', async () => {
  const signal = new AbortController().signal;
  let hookCalls = 0;
  for (const key of ['addEventListener', 'removeEventListener']) {
    Object.defineProperty(signal, key, { value() { hookCalls++; throw new Error('private hook'); } });
  }
  let permits = 0;
  const adapter = owner('hang', { permit: () => { permits++; return true; } });
  assert.equal(await adapter.authorize('fixture.reader', manifest.capabilities[0], { signal }), false);
  await assert.rejects(adapter.readStatus({ signal }), /isolated fixture unavailable/);
  assert.equal(hookCalls, 0);
  assert.equal(permits, 0);
  assert.equal(adapter.activeCount(), 0);
  assert.equal(adapter.launchesInWindow(), 0);
});

test('shadowing after permit or during execution cannot yield a successful read', async () => {
  const first = new AbortController();
  let finishPermit;
  const adapter = owner('ok', { permit: () => new Promise(resolve => { finishPermit = resolve; }) });
  const pending = adapter.authorize('fixture.reader', manifest.capabilities[0], { signal: first.signal });
  Object.defineProperty(first.signal, 'aborted', { value: false });
  finishPermit(true);
  assert.equal(await pending, false);
  await assert.rejects(adapter.readStatus({ signal: first.signal }), /isolated fixture unavailable/);
  assert.equal(adapter.launchesInWindow(), 0);
  const second = new AbortController();
  const running = owner('ok');
  await grant(running, second.signal);
  const work = running.readStatus({ signal: second.signal });
  let hookCalls = 0;
  Object.defineProperty(second.signal, 'removeEventListener', { value() { hookCalls++; throw new Error('private hook'); } });
  second.abort();
  await assert.rejects(work, /isolated fixture unavailable/);
  await running.shutdownAndWait();
  assert.equal(hookCalls, 0);
  assert.equal(running.activeCount(), 0);
});

test('fixed-code owner budget blocks rapid successful restart churn without new children', async () => {
  const adapter = owner('ok', { deadlineMs: 700, maxConcurrent: 1 });
  const signal = new AbortController().signal;
  for (let i = 0; i < 16; i++) {
    await grant(adapter, signal);
    assert.equal((await adapter.readStatus({ signal })).state, 'ok');
    assert.equal(adapter.activeCount(), 0, 'successful child must close before slot release');
    assert.equal(adapter.launchesInWindow(), i + 1);
  }
  // More callers cannot trigger additional spawn attempts within the budget.
  for (let i = 0; i < 10; i++) {
    await grant(adapter, signal);
    await assert.rejects(
      adapter.readStatus({ signal }), /isolated fixture unavailable/
    );
    assert.equal(adapter.launchesInWindow(), 16);
    assert.equal(adapter.activeCount(), 0);
  }
});

test('over-capacity and invalid callers never consume the child launch budget', async () => {
  const adapter = owner('hang', { deadlineMs: 100, maxConcurrent: 1 });
  const ctrl = new AbortController();
  await grant(adapter, ctrl.signal);
  const first = adapter.readStatus({ signal: ctrl.signal });
  assert.equal(adapter.activeCount(), 1);
  assert.equal(adapter.launchesInWindow(), 1);
  const overCapacity = await grant(adapter, new AbortController().signal);
  await assert.rejects(
    adapter.readStatus({ signal: overCapacity }),
    /isolated fixture unavailable/
  );
  await assert.rejects(adapter.readStatus({ signal: null }),
    /isolated fixture unavailable/);
  assert.equal(adapter.launchesInWindow(), 1);
  ctrl.abort();
  await assert.rejects(first, /isolated fixture unavailable/);
  for (let i = 0; i < 40 && adapter.activeCount(); i++) await delay(10);
  assert.equal(adapter.activeCount(), 0);
});

test('multiple fixture instances cannot bypass the module-wide child cap', async () => {
  const attempts = [];
  for (let i = 0; i < 10; i++) {
    const adapter = owner('hang', { deadlineMs: 650, maxConcurrent: 1 });
    const signal = await grant(adapter, new AbortController().signal);
    // Attach rejection handlers immediately; rejected admission must not
    // generate an unhandled promise while later requests are submitted.
    const outcome = adapter.readStatus({ signal }).then(
      () => 'unexpected_success',
      () => 'unavailable',
    );
    attempts.push({ adapter, outcome });
  }
  assert.equal(
    attempts.filter(({ adapter }) => adapter.activeCount() === 1).length, 8,
    'only eight disposable owner children may coexist across instances',
  );
  assert.equal(
    attempts.reduce((sum, { adapter }) => sum + adapter.launchesInWindow(), 0), 8,
    'rejected global over-capacity reads cannot launch subprocesses',
  );
  assert.equal(attempts[8].adapter.activeCount(), 0);
  assert.equal(attempts[9].adapter.activeCount(), 0);
  assert.deepEqual(
    await Promise.all(attempts.map(({ outcome }) => outcome)),
    Array(10).fill('unavailable'),
  );
  for (let i = 0; i < 60 &&
       attempts.some(({ adapter }) => adapter.activeCount()); i++) {
    await delay(20);
  }
  assert.equal(
    attempts.reduce((sum, { adapter }) => sum + adapter.activeCount(), 0), 0,
    'all child-close leases must be released after timeout',
  );
  const recovered = owner('ok', { deadlineMs: 800 });
  assert.equal((await read(harness(recovered))).ok, true,
    'new isolated healthy owner must be admitted after dead children close');
});


test('POSIX owner deadline terminates entire owned group including pipe-holding descendant', {
  skip: process.platform === 'win32',
}, async()=>{
  const adapter = owner('tree-hang',{deadlineMs:250,maxConcurrent:1});
  const signal=await grant(adapter,new AbortController().signal);
  const work=adapter.readStatus({signal});
  assert.equal(adapter.activeCount(),1);
  await assert.rejects(work,/isolated fixture unavailable/);
  // The synthetic grandchild inherits stdout. Direct child kill alone would
  // leave its inherited pipe open and prevent the Node CLOSE lease release.
  for(let n=0;n<100 && adapter.activeCount();n++)await delay(10);
  assert.equal(adapter.activeCount(),0,
    'All descendants must close their inherited pipe before admission returns');
  assert.equal(adapter.launchesInWindow(),1);
});

test('POSIX caller abort kills the owned descendant group without late success', {
  skip: process.platform === 'win32',
},async()=>{
  const controller=new AbortController();
  const adapter=owner('tree-hang',{deadlineMs:700,maxConcurrent:1});
  await grant(adapter,controller.signal);
  const work=adapter.readStatus({signal:controller.signal});
  assert.equal(adapter.activeCount(),1);
  // Allow the fixed code to begin its descendant phase before aborting.
  await delay(160);
  controller.abort();
  await assert.rejects(work,/isolated fixture unavailable/);
  for(let n=0;n<100 && adapter.activeCount();n++)await delay(10);
  assert.equal(adapter.activeCount(),0,
    'Abort must terminate all descendants holding inherited child resources');
  assert.equal(adapter.launchesInWindow(),1);
});


test('controlled shutdown rejects new admissions and reclaims two running fixed-code owners',async()=>{
  const adapter=owner('hang',{maxConcurrent:2,deadlineMs:750});
  const firstSignal=await grant(adapter,new AbortController().signal);
  const secondSignal=await grant(adapter,new AbortController().signal);
  const a=adapter.readStatus({signal:firstSignal});
  const b=adapter.readStatus({signal:secondSignal});
  assert.equal(adapter.activeCount(),2);
  assert.equal(adapter.shutdown(),true);
  assert.equal(adapter.shutdown(),false,'Shutdown must be idempotent');
  await assert.rejects(a,/isolated fixture unavailable/);
  await assert.rejects(b,/isolated fixture unavailable/);
  // Slots remain charged until real process CLOSE, never released merely
  // because shutdown completed or the caller received its generic denial.
  for(let n=0;n<100 && adapter.activeCount();n++)await delay(10);
  assert.equal(adapter.activeCount(),0,'Shutdown children must actually close');
  assert.equal(await adapter.authorize('fixture.reader',manifest.capabilities[0],{
    signal:new AbortController().signal,
  }),false);
  const refused=new AbortController().signal;
  await assert.rejects(adapter.readStatus({signal:refused}),
    /^Error: isolated fixture unavailable$/);
  assert.equal(adapter.launchesInWindow(),2,'Stopped owner cannot spawn more children');
});

test('shutdown invalidates an unresolved owner permit before it issues a read ticket',async()=>{
  let release;
  const adapter=owner('ok',{
    permit:()=>new Promise(resolve=>{release=resolve}),
  });
  const signal=new AbortController().signal;
  const pending=adapter.authorize('fixture.reader',manifest.capabilities[0],{signal});
  assert.equal(typeof release,'function');
  assert.equal(adapter.shutdown(),true);
  release(true);
  assert.equal(await pending,false,'Late policy approval cannot bypass shutdown');
  await assert.rejects(adapter.readStatus({signal}),/^Error: isolated fixture unavailable$/);
  assert.equal(adapter.launchesInWindow(),0);
  assert.equal(adapter.activeCount(),0);
});

test('controlled shutdown on a fresh adapter is idempotent and never spawns',async()=>{
  const adapter=owner('ok');
  assert.equal(adapter.shutdown(),true);
  assert.equal(adapter.shutdown(),false);
  assert.equal(adapter.activeCount(),0);
  assert.equal(adapter.launchesInWindow(),0);
  const signal=new AbortController().signal;
  assert.equal(await adapter.authorize('fixture.reader',manifest.capabilities[0],{signal}),false);
  await assert.rejects(adapter.readStatus({signal}),/^Error: isolated fixture unavailable$/);
});


test('bounded shutdown acknowledgment waits for real child CLOSE across concurrent owners',async()=>{
  const adapter=owner('hang',{maxConcurrent:2,deadlineMs:750});
  const first=await grant(adapter,new AbortController().signal);
  const second=await grant(adapter,new AbortController().signal);
  const a=adapter.readStatus({signal:first}).then(()=>false,()=>true);
  const b=adapter.readStatus({signal:second}).then(()=>false,()=>true);
  assert.equal(adapter.activeCount(),2);
  const stopped=adapter.shutdownAndWait();
  const secondWaiter=adapter.shutdownAndWait();
  assert.equal(adapter.activeCount(),2,
    'Signaling shutdown must not report OS child closure synchronously');
  assert.deepEqual(await Promise.all([a,b]),[true,true]);
  assert.deepEqual(await Promise.all([stopped,secondWaiter]),[true,true]);
  assert.equal(adapter.activeCount(),0,
    'Acknowledgment must occur only after all child CLOSE leases are released');
  assert.equal(adapter.shutdown(),false);
  const unapproved=new AbortController().signal;
  assert.equal(await adapter.authorize('fixture.reader',manifest.capabilities[0],
    {signal:unapproved}),false);
  await assert.rejects(adapter.readStatus({signal:unapproved}),
    /^Error: isolated fixture unavailable$/);
});

test('shutdown acknowledgment validates its deadline before stopping the owner',async()=>{
  const adapter=owner('ok');
  for(const invalid of [0,-1,5001,Infinity,NaN,'100',null]) {
    assert.throws(()=>adapter.shutdownAndWait(invalid),RangeError);
  }
  const signal=new AbortController().signal;
  assert.equal(await adapter.authorize('fixture.reader',manifest.capabilities[0],
    {signal}),true,'Invalid shutdown arguments must not accidentally revoke an owner');
  assert.equal((await adapter.readStatus({signal})).state,'ok');
  assert.equal(await adapter.shutdownAndWait(50),true,
    'An already-idle synthetic owner acknowledges shutdown immediately');
  assert.equal(await adapter.shutdownAndWait(50),true,
    'Repeated acknowledged shutdown remains safe and idempotent');
  assert.equal(adapter.activeCount(),0);
});

test('shutdown acknowledgment holds for a POSIX pipe-owning descendant',{
  skip:process.platform==='win32',
},async()=>{
  const adapter=owner('tree-hang',{deadlineMs:750});
  const signal=await grant(adapter,new AbortController().signal);
  const work=adapter.readStatus({signal}).then(()=>false,()=>true);
  assert.equal(adapter.activeCount(),1);
  const acknowledged=adapter.shutdownAndWait(2000);
  assert.equal(await work,true);
  assert.equal(await acknowledged,true);
  assert.equal(adapter.activeCount(),0,
    'Owned process-group descendant must close before shutdown acknowledgment');
});

test('actual child crashes trip circuit, deny new starts, and admit one fresh recovery probe',async()=>{
 const adapter=owner('crash',{deadlineMs:700,maxConcurrent:1});
 const signal=new AbortController().signal;
 for(let i=0;i<3;i++){
  await grant(adapter,signal);
  await assert.rejects(adapter.readStatus({signal}),/isolated fixture unavailable/);
  assert.equal(adapter.activeCount(),0);
 }
 assert.equal(adapter.circuitState(),'open');
 await grant(adapter,signal);
 await assert.rejects(adapter.readStatus({signal}),/isolated fixture unavailable/);
 assert.equal(adapter.launchesInWindow(),3);
 await delay(1050);
 await grant(adapter,signal);
 const probe=adapter.readStatus({signal});
 assert.equal(adapter.circuitState(),'half-open');
 await assert.rejects(probe,/isolated fixture unavailable/);
 assert.equal(adapter.activeCount(),0);
 assert.equal(adapter.circuitState(),'open');
 assert.equal(adapter.launchesInWindow(),4);
 await grant(adapter,signal);
 await assert.rejects(adapter.readStatus({signal}),/isolated fixture unavailable/);
 assert.equal(adapter.launchesInWindow(),4);
});
