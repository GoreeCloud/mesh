// Process-local circuit for a fixed-code read-only owner. No retries or timers
// are scheduled: a new, separately authorized request may make one probe.
import { performance } from 'node:perf_hooks';

export function createWorkerCircuit(now = () => performance.now()) {
  let failures = 0, epoch = 0, openUntil = null, probe = false, backoff = 1000;
  const open = () => {
    openUntil = now() + backoff;
    backoff = Math.min(backoff * 2, 30000);
    probe = false;
    epoch++;
  };
  return Object.freeze({
    admit(active) {
      if (openUntil !== null) {
        if (now() < openUntil || probe || active !== 0) return null;
        probe = true;
      }
      const generation = epoch, isProbe = probe;
      let done = false;
      return ok => {
        if (done) return;
        done = true;
        // Old in-flight results cannot reset a circuit opened by later failures.
        if (generation !== epoch) return;
        if (isProbe) {
          if (ok === true) {
            openUntil = null; probe = false; failures = 0; backoff = 1000; epoch++;
          } else open();
        } else if (ok === true) failures = 0;
        else if (++failures >= 3) open();
      };
    },
    state() {
      return openUntil === null ? 'closed' : probe ? 'half-open' : 'open';
    },
  });
}
