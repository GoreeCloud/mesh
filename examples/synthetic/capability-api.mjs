// SPDX-License-Identifier: Apache-2.0
// Isolated, in-process capability API experiment. No network or live owners.
import { createSyntheticMcpToolBridge } from './mcp-tool-bridge.mjs';

const denied = () => ({ ok: false, error: { code: 'unavailable' } });
function snapshotRequest(value) {
  if (!value || Object.getPrototypeOf(value) !== Object.prototype) return null;
  const fields = Object.getOwnPropertyDescriptors(value);
  const keys = Reflect.ownKeys(fields);
  if (!keys.every(k => typeof k === 'string' && ['version', 'operation', 'capability'].includes(k) &&
    'value' in fields[k] && fields[k].enumerable) || !keys.includes('version') || !keys.includes('operation')) return null;
  const snapshot = Object.create(null);
  for (const key of keys) snapshot[key] = fields[key].value;
  return snapshot;
}
export function createCapabilityApi(harness, { resolveActor, authorize }) {
  if (typeof resolveActor !== 'function' || typeof authorize !== 'function')
    throw new TypeError('Trusted host identity and policy required');
  const bridge = createSyntheticMcpToolBridge(harness, { resolveActor: ctx => ctx.actor });
  const names = bridge.listTools().map(t => t.name);
  function allowed(actor, name) {
    try {
      const decision = authorize(actor, name);
      if (decision && typeof decision.then === 'function') {
        Promise.resolve(decision).catch(() => {});
        return false;
      }
      return decision === true;
    } catch { return false; }
  }
  return Object.freeze({
    async request(input, trustedContext) {
      try {
        input = snapshotRequest(input);
        if (!input || input.version !== '0.1') return denied();
        const actor = resolveActor(trustedContext);
        if (actor && typeof actor.then === 'function') {
          Promise.resolve(actor).catch(() => {});
          return denied();
        }
        if (typeof actor !== 'string' || !/^[a-z][a-z0-9.-]{1,63}$/.test(actor)) return denied();
        if (input.operation === 'discover' && Object.keys(input).length === 2) {
          return { ok: true, version: '0.1', capabilities: names
            .filter(name => allowed(actor, name))
            .map(name => ({ id: name, operation: 'read', environment: 'synthetic-local-only' })) };
        }
        if (input.operation !== 'read' || Object.keys(input).length !== 3 ||
            !names.includes(input.capability) || !allowed(actor, input.capability)) return denied();
        const result = await bridge.callTool(input.capability, {}, { actor });
        if (result.isError) return denied();
        return { ok: true, version: '0.1', data: JSON.parse(result.content[0].text) };
      } catch { return denied(); }
    }
  });
}
