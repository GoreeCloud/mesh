// Disposable, single-principal, single-read-capability authority model.
// All mutators are trusted test-driver calls, never exposed over HTTP.
import { checkedEnrollment } from './read.mjs';

export function createLifecycle({ enrollment, now = Date.now }) {
  let binding = checkedEnrollment(enrollment);
  let revision = 0, grant = null, highWater = -1;
  const maximumLifetimeMs = 300_000;
  const retired = new Set();
  const time = () => {
    const value = now();
    if (!Number.isSafeInteger(value) || value < 0 || value < highWater) throw new Error('clock unavailable');
    highWater = value;
    return value;
  };
  const expect = expected => {
    if (expected !== revision) throw new Error('stale revision');
    if (revision === Number.MAX_SAFE_INTEGER) throw new Error('revision exhausted');
    return time();
  };
  const expiry = (value, start) => {
    if (!Number.isSafeInteger(value) || value <= start || value - start > maximumLifetimeMs) throw new Error('invalid lifetime');
  };
  const active = at => grant !== null && !grant.revoked && at >= grant.notBefore && at < grant.expires;
  const snapshot = () => { time(); return Object.freeze({enrollment:binding,grant}); };
  const issued = () => Object.freeze({revision,grant});
  return Object.freeze({
    snapshot,
    state() { time(); return Object.freeze({revision,enrollment:binding,grant}); },
    issue(expected, expires) {
      const at = expect(expected); expiry(expires,at);
      if (active(at)) throw new Error('active grant exists');
      grant = Object.freeze({...binding,audience:binding.owner,capability:'fixture.alpha.status.read',
        effect:'read',revoked:false,notBefore:at,expires});
      revision++; return issued();
    },
    renew(expected, expires) {
      const at = expect(expected); expiry(expires,at);
      if (!active(at) || expires <= grant.expires) throw new Error('renewal denied');
      grant = Object.freeze({...grant,expires}); revision++; return issued();
    },
    revoke(expected) {
      expect(expected);
      if (grant === null || grant.revoked) throw new Error('no revocable grant');
      grant = Object.freeze({...grant,revoked:true}); revision++; return issued();
    },
    rotate(expected, fingerprint) {
      expect(expected);
      const next = checkedEnrollment({...binding,fingerprint});
      if (retired.size >= 32) throw new Error('fixture rotation limit');
      if (next.fingerprint === binding.fingerprint || retired.has(next.fingerprint)) throw new Error('key reuse denied');
      retired.add(binding.fingerprint);
      binding = next; grant = null; revision++; return issued();
    }
  });
}
