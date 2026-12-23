// SPDX-License-Identifier: Apache-2.0
import test from 'node:test';
import assert from 'node:assert/strict';
import { fingerprintManifest, matchesTrustedPin, MAX_MANIFEST_BYTES } from './passport.mjs';
const descriptor = Buffer.from('{"id":"fixture.alpha.status.read","version":"0.2","effect":"read-only"}');
test('standard SHA-256 vector and stable exact bytes', () => {
  assert.equal(fingerprintManifest(Buffer.from('abc')), 'sha256:ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad');
  assert.equal(matchesTrustedPin(Buffer.from(descriptor), fingerprintManifest(descriptor)), true);
});
test('effect or version change fails previous pin', () => {
  const pin = fingerprintManifest(descriptor);
  assert.equal(matchesTrustedPin(Buffer.from(descriptor.toString().replace('read-only','write')), pin), false);
  assert.equal(matchesTrustedPin(Buffer.from(descriptor.toString().replace('0.2','0.3')), pin), false);
});
test('serialization changes require explicit fresh trust', () => {
  assert.equal(matchesTrustedPin(Buffer.from(descriptor.toString()+'\n'), fingerprintManifest(descriptor)), false);
});
test('invalid and missing trusted pins fail closed', () => {
  for (const pin of [null, undefined, '', 'sha256:bad', fingerprintManifest(descriptor).toUpperCase(), {}])
    assert.equal(matchesTrustedPin(descriptor, pin), false);
});
test('bounded bytes only', () => {
  const pin = fingerprintManifest(descriptor);
  for (const bytes of [Buffer.alloc(0), Buffer.alloc(MAX_MANIFEST_BYTES+1), descriptor.toString(), {}]) {
    assert.throws(() => fingerprintManifest(bytes), TypeError);
    assert.equal(matchesTrustedPin(bytes,pin), false);
  }
  assert.equal(matchesTrustedPin(Buffer.alloc(MAX_MANIFEST_BYTES), fingerprintManifest(Buffer.alloc(MAX_MANIFEST_BYTES))), true);
});
