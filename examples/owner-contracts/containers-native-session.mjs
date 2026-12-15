// Nonproduction in-process owner adapter; never a network transport or
// authenticated enrollment authority. Only reviewed fixture functions.
// Reuse existing context/AbortSignal checks; no URLs, shell or receipt input.
import { readHealthContext, healthSignalAborted } from './exact-health-fixture.mjs';

export const CONTAINERS_SOURCE = '34b56dc3dfaf32031bd9ce2b69fc8c55df5a3825';
const ID = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;
const deny = () => new Error('Containers session observation unavailable');
const fields = (value, keys) => {
  try {
    if (!value || typeof value !== 'object' || Array.isArray(value) ||
        ![Object.prototype, null].includes(Object.getPrototypeOf(value))) return null;
    const actual = Reflect.ownKeys(value);
    if (actual.length !== keys.length || !keys.every(k => actual.includes(k))) return null;
    const data = Object.getOwnPropertyDescriptors(value), out = Object.create(null);
    for (const key of keys) {
      if (!Object.hasOwn(data[key], 'value')) return null;
      out[key] = data[key].value;
    }
    return Object.freeze(out);
  } catch { return null; }
};
const id = v => typeof v === 'string' && ID.exec(v)?.[0] === v;
// Accept exact source Go encoder order/shape, including final newline.
// No permissive JSON parser: duplicate/extra keys and policy flag changes refuse.
const wire = /^\{"scope":"native-receipt-bound-development-preview","readOnly":true,"expected":([123]),"running":([0-3]),"stopped":([0-3]),"bindingsObserved":true,"atomicSnapshot":false,"identityIntegrationVerified":false,"deploymentAuthorized":false\}\n$/;
function projection(body) {
  if (typeof body !== 'string' || body.length > 2048 || Buffer.byteLength(body) > 2048) throw deny();
  const match = wire.exec(body);
  if (!match || match[0] !== body) throw deny();
  const [expected, running, stopped] = match.slice(1).map(Number);
  if (running + stopped !== expected) throw deny();
  return Object.freeze({ scope: 'native-receipt-bound-development-preview', expected, running, stopped });
}

// Host/resource pair is registered by a trusted fixture configurator, not
// supplied as an arbitrary address or command. Multiple immutable routes
// can coexist; no fallback, host-wide inventory or alternate source.
export function createContainersSessionFixture(options) {
  const o = fields(options, ['routes','identity','mesh','privacy','security','owner']);
  if (!o || !Array.isArray(o.routes) || Object.getPrototypeOf(o.routes) !== Array.prototype ||
      !['identity','mesh','privacy','security','owner'].every(k => typeof o[k] === 'function')) throw deny();
  const length = Object.getOwnPropertyDescriptor(o.routes,'length')?.value;
  if (!Number.isInteger(length) || length < 1 || length > 16 ||
      Reflect.ownKeys(o.routes).length !== length + 1) throw deny();
  const routes = new Map();
  for (let i=0;i<length;i++) {
    const entry = Object.getOwnPropertyDescriptor(o.routes,String(i));
    if (!entry || !Object.hasOwn(entry,'value')) throw deny();
    const r = fields(entry.value,['host','resource','sourceRef','read']);
    if (!r || !id(r.host) || !id(r.resource) || r.sourceRef !== CONTAINERS_SOURCE || typeof r.read !== 'function') throw deny();
    const key = r.host+'\0'+r.resource;
    if (routes.has(key)) throw deny();
    routes.set(key,r.read);
  }
  let active = false;
  return Object.freeze({
    async read(binding, context) {
      const b = fields(binding,['session','host','kind','resource','request','expiresAt']);
      const inspected = readHealthContext(context);
      const ctx = inspected && Object.freeze(inspected);
      if (!b || !ctx || healthSignalAborted(ctx.signal) || b.kind !== 'native-session' ||
          !['session','host','resource','request'].every(k => id(b[k])) ||
          !Number.isSafeInteger(b.expiresAt) || b.expiresAt <= Date.now() || active) throw deny();
      const read = routes.get(b.host+'\0'+b.resource);
      if (!read) throw deny();
      // One admitted read per fixture; remains charged until callbacks settle.
      // No hard timeout or OS isolation. Existing Mesh #34 remains required.
      active = true;
      const alive = () => !healthSignalAborted(ctx.signal) && b.expiresAt > Date.now();
      const permitted = async () => {
        for (const key of ['identity','mesh','privacy','security','owner']) {
          if (!alive() || await o[key](b,ctx) !== true || !alive()) return false;
        }
        return true;
      };
      try {
        if (!await permitted()) throw deny();
        const result = fields(await read(b,ctx),['host','resource','request','sourceRef','body']);
        if (!alive() || !result || result.host !== b.host || result.resource !== b.resource ||
            result.request !== b.request || result.sourceRef !== CONTAINERS_SOURCE) throw deny();
        const report = projection(result.body);
        if (!await permitted()) throw deny();
        return Object.freeze({host:b.host,resource:b.resource,request:b.request,report});
      } catch { throw deny(); }
      finally { active = false; }
    },
  });
}
