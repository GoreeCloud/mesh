// Nonproduction destination/credential binding fixture. No network, resolver,
// credentials, storage, redirects, or production authorization are implemented.
const identifier = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/;
const own = (value, key) => Object.prototype.hasOwnProperty.call(value, key);

function snapshot(value, keys) {
  try {
    if (value === null || typeof value !== 'object' || Array.isArray(value)) return null;
    const proto = Object.getPrototypeOf(value);
    if (proto !== Object.prototype && proto !== null) return null;
    const actual = Reflect.ownKeys(value);
    if (actual.length !== keys.length || !keys.every(key => actual.includes(key))) return null;
    const descriptors = Object.getOwnPropertyDescriptors(value);
    const result = Object.create(null);
    for (const key of keys) {
      if (!descriptors[key] || !own(descriptors[key], 'value')) return null;
      result[key] = descriptors[key].value;
    }
    return result;
  } catch { return null; }
}

function id(value) {
  return typeof value === 'string' && identifier.test(value);
}

// Deliberately narrow DNS HTTPS subset; reject IP literals, alternate numeric
// names, userinfo, arbitrary paths, query/fragment, and ambiguous port spelling.
function canonicalOrigin(value) {
  if (typeof value !== 'string' || value.length > 300) return null;
  const match = /^https:\/\/([A-Za-z0-9.-]{1,253})(?::([0-9]{1,5}))?\/?$/.exec(value);
  if (!match || match[0] !== value) return null;
  const host = match[1].toLowerCase();
  const labels = host.split('.');
  if (!labels.every(label => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label)) ||
      !/^[a-z][a-z0-9-]*$/.test(labels.at(-1)) || /^0x/i.test(labels.at(-1))) return null;
  const port = match[2] === undefined ? 443 : Number(match[2]);
  if (port < 1 || port > 65535 || (match[2] !== undefined && String(port) !== match[2])) return null;
  return 'https://' + host + (port === 443 ? '' : ':' + port);
}

const deny = () => Object.freeze({ allowed: false, reason: 'destination_binding_denied' });

// The host must supply trusted enrollment/configuration, not caller claims.
// The binding is snapshotted once; caller data never selects a new destination.
// This validates metadata only. Actual credentials must be resolved by the
// authorized owner-side store and rechecked against the trusted binding.
export function createInstanceRouteBinding(configuration) {
  const config = snapshot(configuration, ['instanceId', 'origin', 'credentialBinding']);
  const binding = snapshot(config?.credentialBinding, ['instanceId', 'origin', 'credentialRef']);
  const origin = canonicalOrigin(config?.origin);
  if (!config || !binding || !id(config.instanceId) || !origin ||
      !id(binding.credentialRef) || binding.instanceId !== config.instanceId ||
      canonicalOrigin(binding.origin) !== origin) {
    throw new TypeError('invalid instance destination configuration');
  }
  const fixed = Object.freeze({
    instanceId: config.instanceId, origin, credentialRef: binding.credentialRef,
  });
  return Object.freeze({
    // Only a qualified host transport may consume this local planning result.
    // No permit or Identity decision is implied by matching routing metadata.
    plan(intent) {
      const request = snapshot(intent, ['instanceId', 'origin', 'credentialRef', 'redirect']);
      if (!request || request.instanceId !== fixed.instanceId ||
          canonicalOrigin(request.origin) !== fixed.origin ||
          request.credentialRef !== fixed.credentialRef || request.redirect !== false) return deny();
      return Object.freeze({
        allowed: true, reason: 'destination_binding_matches',
        destination: Object.freeze({
          instanceId: fixed.instanceId,
          origin: fixed.origin,
          credentialRef: fixed.credentialRef,
          redirect: 'error',
        }),
      });
    },
  });
}
