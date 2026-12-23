// SPDX-License-Identifier: Apache-2.0
// Offline experimental exact-byte pinning primitive. No identity or execution.
import { createHash, timingSafeEqual } from 'node:crypto';

export const MAX_MANIFEST_BYTES = 65536;
export function fingerprintManifest(bytes) {
  if (!Buffer.isBuffer(bytes) || bytes.length === 0 || bytes.length > MAX_MANIFEST_BYTES)
    throw new TypeError('Invalid bounded manifest bytes');
  return 'sha256:' + createHash('sha256').update(bytes).digest('hex');
}

export function matchesTrustedPin(bytes, expected) {
  if (typeof expected !== 'string' || !/^sha256:[0-9a-f]{64}$/.test(expected))
    return false;
  try {
    const actual = fingerprintManifest(bytes);
    return timingSafeEqual(Buffer.from(actual, 'ascii'), Buffer.from(expected, 'ascii'));
  } catch {
    return false;
  }
}
