import test from 'node:test';
import assert from 'node:assert/strict';
import { createInstanceRouteBinding } from './instance-route-binding.mjs';

function config(instanceId='fixture-a',origin='https://a.example',credentialRef='fixture-ref-a') {
  return {instanceId,origin,credentialBinding:{instanceId,origin,credentialRef}};
}
function intent(c) {
  return {instanceId:c.instanceId,origin:c.origin,credentialRef:c.credentialBinding.credentialRef,redirect:false};
}
const denied = {allowed:false,reason:'destination_binding_denied'};

test('independent instances and exact credential bindings',()=>{
  const a=config(), b=config('fixture-b','https://b.example:8443','fixture-ref-b');
  const gateA=createInstanceRouteBinding(a), gateB=createInstanceRouteBinding(b);
  assert.deepEqual(gateA.plan(intent(a)),{
    allowed:true,reason:'destination_binding_matches',
    destination:{instanceId:'fixture-a',origin:'https://a.example',credentialRef:'fixture-ref-a',redirect:'error'},
  });
  assert.equal(gateB.plan(intent(b)).allowed,true);
  assert.deepEqual(gateA.plan(intent(b)),denied);
  assert.deepEqual(gateB.plan(intent(a)),denied);
  for(const patch of [{instanceId:b.instanceId},{origin:b.origin},{credentialRef:b.credentialBinding.credentialRef},{redirect:true},{redirect:'error'}]){
    assert.deepEqual(gateA.plan({...intent(a),...patch}),denied);
  }
});

test('fail closed for missing, malformed or mismatched enrollment',()=>{
  for(const value of [null,{},config('','https://a.example'),config('fixture',''),config('fixture','http://a.example'),
    {...config(),credentialBinding:{...config().credentialBinding,instanceId:'fixture-b'}},
    {...config(),credentialBinding:{...config().credentialBinding,origin:'https://b.example'}},
    {...config(),credentialBinding:{...config().credentialBinding,credentialRef:'*'}},
    {...config(),credentialBinding:{...config().credentialBinding,token:'synthetic-only'}}]){
    assert.throws(()=>createInstanceRouteBinding(value),{message:'invalid instance destination configuration'});
  }
});

test('canonical HTTPS DNS origin, exact ports and invalid inputs',()=>{
  const c=config(), gate=createInstanceRouteBinding(c);
  assert.equal(gate.plan({...intent(c),origin:'https://A.example:443/'}).destination.origin,'https://a.example');
  for(const origin of ['', 'http://a.example','https://user:synthetic@a.example','https://a.example/path',
    'https://a.example?','https://a.example#','https://a.example:0','https://a.example:65536',
    'https://a.example:0443','https://a.example:','https://a.example.','https://a..example',
    'https://127.1','https://0x7f000001','https://127.0.0.1','https://[::1]',
    'https://a.example\n','https://a.example:8443','https://a.example.evil','https://%61.example',
    'https://a.example\\@evil.example','https://a.example/%2e']){
    assert.deepEqual(gate.plan({...intent(c),origin}),denied);
  }
});

test('snapshot protects enrolled metadata from later mutation and accessor fields',()=>{
  const c=config(), initial=intent(c), gate=createInstanceRouteBinding(c);
  c.origin='https://b.example';
  c.credentialBinding.origin=c.origin;
  c.credentialBinding.credentialRef='other-ref';
  assert.equal(gate.plan(initial).allowed,true);
  assert.deepEqual(gate.plan(intent(c)),denied);
  let calls=0;
  const unsafe={...initial};
  Object.defineProperty(unsafe,'origin',{get(){calls++;return 'https://a.example';},enumerable:true});
  assert.deepEqual(gate.plan(unsafe),denied);
  assert.equal(calls,0);
  for(const value of [null,{},[initial],{...initial,token:'synthetic-only'},{...initial,[Symbol('extra')]:true},Object.create(initial)]){
    assert.deepEqual(gate.plan(value),denied);
  }
  const plan=gate.plan(initial);
  assert.equal(Object.isFrozen(plan.destination),true);
  assert.throws(()=>{plan.destination.origin='https://b.example';},TypeError);
  assert.deepEqual(gate.plan({...initial,credentialRef:'private-fixture-ref'}),denied);
});


test('identifiers require a complete bounded ASCII value',()=>{
  for (const invalid of ['fixture-a\n','fixture-a\r','fixture-a\u2028','fixture-a\u2029','a'.repeat(129)]) {
    assert.throws(()=>createInstanceRouteBinding(config(invalid)), {message:'invalid instance destination configuration'});
    assert.throws(()=>createInstanceRouteBinding(config('fixture-a','https://a.example',invalid)), {message:'invalid instance destination configuration'});
  }
  const valid=config('a'.repeat(128),'https://a.example','b'.repeat(128));
  assert.equal(createInstanceRouteBinding(valid).plan(intent(valid)).allowed,true);
});
