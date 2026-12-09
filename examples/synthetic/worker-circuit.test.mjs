import test from 'node:test';
import assert from 'node:assert/strict';
import { createWorkerCircuit } from './worker-circuit.mjs';

test('three failures open circuit; one fresh probe can recover after cooldown',()=>{
 let t=0;const c=createWorkerCircuit(()=>t);
 for(let i=0;i<3;i++) c.admit(0)(false);
 assert.equal(c.state(),'open');assert.equal(c.admit(0),null);
 t=1000;assert.equal(c.admit(1),null);
 const probe=c.admit(0);assert.equal(c.state(),'half-open');
 assert.equal(c.admit(0),null);probe(true);
 assert.equal(c.state(),'closed');assert.equal(typeof c.admit(0),'function');
});

test('failed probes exponentially back off, with a bounded 30-second ceiling',()=>{
 let t=0;const c=createWorkerCircuit(()=>t);
 for(let i=0;i<3;i++) c.admit(0)(false);
 for(const delay of [1000,2000,4000,8000,16000,30000,30000]){
  t+=delay-1;assert.equal(c.admit(0),null);
  t++;const probe=c.admit(0);assert.equal(typeof probe,'function');probe(false);
 }
 assert.equal(c.state(),'open');
});

test('late successes from an older generation cannot close a tripped circuit',()=>{
 let t=0;const c=createWorkerCircuit(()=>t);
 const old=c.admit(0);
 for(let i=0;i<3;i++) c.admit(0)(false);
 old(true);assert.equal(c.state(),'open');
 t=1000;const probe=c.admit(0);probe(true);probe(false);
 assert.equal(c.state(),'closed');
});

test('successful settlement resets consecutive failure count',()=>{
 const c=createWorkerCircuit(()=>0);
 c.admit(0)(false);c.admit(0)(false);c.admit(0)(true);
 c.admit(0)(false);c.admit(0)(false);
 assert.equal(c.state(),'closed');c.admit(0)(false);assert.equal(c.state(),'open');
});
