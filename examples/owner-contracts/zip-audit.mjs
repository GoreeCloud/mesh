import {readHealthContext, healthSignalAborted} from './exact-health-fixture.mjs';

export const ZIP_AUDIT_CONTRACT = Object.freeze({
  capability: 'ucli.file.zip-audit',
  source: 'GoreeCloud/UCLI-tools',
  sourceRef: '367e34d36d9cba518da963677db0416d160b317e',
  sourceTree: '19d5559941463928c965961f1f105b8d280ff120',
  schema: 1,
  mode: 'synthetic-local-only',
  production_authorized: false,
});

const unavailable = () => new Error('ZIP metadata fixture unavailable');
const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
const exact = (o, keys) => o && Object.getPrototypeOf(o) === Object.prototype &&
  Reflect.ownKeys(o).length === keys.length && keys.every(k => own(o, k));
const bounded = (x, max) => Number.isSafeInteger(x) && x >= 0 && x <= max;
const maxEntries = 2048;
const maxInput = 8 * 1024 * 1024;
const maxDeclared = 128 * 1024 * 1024;
const kinds = new Set([
  'compression-ratio-limit', 'duplicate-entry', 'encrypted-entry', 'file-directory-conflict',
  'inconsistent-size', 'member-limit', 'member-size-limit', 'portable-name-collision',
  'total-size-limit', 'unsafe-path', 'unsupported-compression', 'unsupported-file-type',
]);
const keys = [
  'schema_version', 'kind', 'payload_verified', 'extraction_authorized', 'ok', 'member_count',
  'file_count', 'directory_count', 'declared_bytes', 'declared_compressed_bytes', 'findings',
];

export function projectZipAuditReceipt(raw) {
  try {
    if (typeof raw !== 'string' || Buffer.byteLength(raw, 'utf8') > 2048) throw unavailable();
    const receipt = JSON.parse(raw);
    if (!exact(receipt, keys) || receipt.schema_version !== 1 ||
        receipt.kind !== 'ucli-zip-metadata-audit' ||
        receipt.payload_verified !== false || receipt.extraction_authorized !== false ||
        typeof receipt.ok !== 'boolean' || !Array.isArray(receipt.findings) ||
        receipt.findings.length > kinds.size ||
        receipt.findings.some((x, i, a) => !kinds.has(x) || (i > 0 && a[i-1] >= x)) ||
        receipt.ok !== (receipt.findings.length === 0)) throw unavailable();
    if (receipt.findings.includes('member-limit')) {
      if (receipt.findings.length !== 1 || !bounded(receipt.member_count, Math.floor(maxInput / 46)) ||
          receipt.member_count <= maxEntries ||
          ['file_count', 'directory_count', 'declared_bytes', 'declared_compressed_bytes']
            .some(k => receipt[k] !== null)) throw unavailable();
    } else {
      if (![receipt.member_count, receipt.file_count, receipt.directory_count]
            .every(x => bounded(x, maxEntries)) ||
          receipt.file_count + receipt.directory_count !== receipt.member_count ||
          !bounded(receipt.declared_bytes, Number.MAX_SAFE_INTEGER) ||
          !bounded(receipt.declared_compressed_bytes, Number.MAX_SAFE_INTEGER) ||
          (receipt.ok && (receipt.declared_bytes > maxDeclared ||
                          receipt.declared_compressed_bytes > maxInput))) throw unavailable();
    }
    const canonical = Object.fromEntries(keys.map(k => [k, receipt[k]]));
    if (raw !== JSON.stringify(canonical, null, 2) + '\n') throw unavailable();
    return receipt.ok ? 'ok' : 'degraded';
  } catch {
    throw unavailable();
  }
}

// For the existing synthetic Mesh harness only. No default grants or transport.
export function createZipAuditFixtureAdapter(options) {
  if (!options || Object.getPrototypeOf(options) !== Object.prototype) throw unavailable();
  const fields = Object.create(null);
  for (const key of Reflect.ownKeys(options)) {
    const entry = Object.getOwnPropertyDescriptor(options, key);
    if (!['transport', 'permit', 'privacyPermit', 'securityPermit', 'clock'].includes(key) ||
        !entry || !own(entry, 'value') || typeof entry.value !== 'function') throw unavailable();
    fields[key] = entry.value;
  }
  if (!own(fields, 'transport')) throw unavailable();
  const {transport, permit=()=>false, privacyPermit=()=>false, securityPermit=()=>false,
    clock=()=>new Date().toISOString()} = fields;
  const privacy = Object.freeze({purpose:'fixed-ZIP-metadata-fixture',
    data:'status-time-only', retention:'no-raw-receipt-retention'});
  const security = Object.freeze({operation:ZIP_AUDIT_CONTRACT.capability,
    sourceRef:ZIP_AUDIT_CONTRACT.sourceRef, mode:'owner-synthetic-fixture'});
  return Object.freeze({
    async authorize(actor, capability, context) {
      const ctx = readHealthContext(context);
      if (!ctx || healthSignalAborted(ctx.signal) || capability?.id !== ZIP_AUDIT_CONTRACT.capability) return false;
      try {
        if (await permit(actor, capability, {signal:ctx.signal}) !== true || healthSignalAborted(ctx.signal)) return false;
        if (await privacyPermit(actor, privacy, {signal:ctx.signal}) !== true || healthSignalAborted(ctx.signal)) return false;
        return await securityPermit(actor, security, {signal:ctx.signal}) === true && !healthSignalAborted(ctx.signal);
      } catch {
        return false;
      }
    },
    async readStatus(context) {
      const ctx = readHealthContext(context);
      if (!ctx || healthSignalAborted(ctx.signal)) throw unavailable();
      try {
        const raw = await transport({tool:ZIP_AUDIT_CONTRACT.capability, signal:ctx.signal});
        if (healthSignalAborted(ctx.signal)) throw unavailable();
        const state = projectZipAuditReceipt(raw);
        const observed_at = clock();
        if (typeof observed_at !== 'string' || new Date(observed_at).toISOString() !== observed_at) throw unavailable();
        return {state, observed_at};
      } catch {
        throw unavailable();
      }
    },
  });
}
