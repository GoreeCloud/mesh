// SPDX-License-Identifier: Apache-2.0
// Synthetic, offline ownership preflight. Not an authorization or write API.
const OWNER = Object.freeze({
  project: 'plane', milestone: 'plane', requirement: 'plane',
  task: 'vikunja', recurring_task: 'vikunja',
});
const SERVICES = new Set(['plane', 'vikunja']);
const MAX_BYTES = 512 * 1024;
const MAX_RECORDS = 2000;
const has = (o, k) => Object.hasOwn(o, k);
const shape = (o, required, optional = []) =>
  o !== null && typeof o === 'object' && !Array.isArray(o) &&
  required.every(k => has(o, k)) &&
  Object.keys(o).every(k => required.includes(k) || optional.includes(k));
const validKey = k => typeof k === 'string' && /^[a-z0-9][a-z0-9._:-]{0,95}$/.test(k);
const normalize = t => t.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
const validTitle = t => typeof t === 'string' && t.length <= 240 &&
  !/[\u0000-\u001f\u007f-\u009f]/u.test(t) && normalize(t).length > 0;
const validRecord = r => shape(r, ['service', 'kind', 'key', 'title']) &&
  SERVICES.has(r.service) && typeof r.kind === 'string' && has(OWNER, r.kind) && validKey(r.key) && validTitle(r.title);
const result = (status, reason) => Object.freeze({ status, reason });

/**
 * Input is a JSON string supplied by the host, not model-provided proof.
 * The host must independently verify inventory scope, completeness, freshness,
 * caller authority and concurrency; this pure check does not perform I/O.
 * A distinct task may reference an existing Plane milestone, never mirror it.
 * All outputs are fixed reason codes, with no private record data.
 */
export function evaluateWorkOwnership(json) {
  if (typeof json !== 'string' || json.length > MAX_BYTES ||
      Buffer.byteLength(json, 'utf8') > MAX_BYTES) return result('blocked', 'invalid_input');
  let input;
  try { input = JSON.parse(json); } catch { return result('blocked', 'invalid_input'); }
  if (!shape(input, ['request', 'inventory']) ||
      !shape(input.inventory, ['complete', 'records']) ||
      input.inventory.complete !== true) return result('blocked', 'inventory_unverified');
  const rows = input.inventory.records;
  if (!Array.isArray(rows) || rows.length > MAX_RECORDS || !rows.every(validRecord))
    return result('blocked', 'invalid_inventory');
  const request = input.request;
  if (!shape(request, ['service', 'kind', 'key', 'title'], ['reference']))
    return result('blocked', 'invalid_request');
  const { service, kind, key, title } = request;
  if (!validRecord({ service, kind, key, title })) return result('blocked', 'invalid_request');
  if (OWNER[kind] !== service) return result('blocked', 'wrong_owner');
  const recordIds = new Set();
  for (const row of rows) {
    const id = row.service + ':' + row.key;
    if (recordIds.has(id)) return result('blocked', 'invalid_inventory');
    recordIds.add(id);
  }
  const byKey = rows.filter(row => row.key === key);
  const byTitle = rows.filter(row => normalize(row.title) === normalize(title));
  if ([...byKey, ...byTitle].some(row => row.service !== service))
    return result('blocked', 'cross_service_overlap');
  if (byKey.some(row => row.kind !== kind))
    return result('blocked', 'key_conflict');
  if (has(request, 'reference')) {
    const ref = request.reference;
    if (!shape(ref, ['service', 'key']) || !SERVICES.has(ref.service) ||
        !validKey(ref.key) || ref.service === service || ref.key === key)
      return result('blocked', 'invalid_reference');
    const target = rows.filter(row => row.service === ref.service && row.key === ref.key);
    if (target.length !== 1 || OWNER[target[0].kind] !== target[0].service)
      return result('blocked', 'reference_unverified');
  }
  if (byKey.length) return result('reuse', 'existing_key');
  if (byTitle.length) return result('blocked', 'title_overlap');
  return result('eligible', 'distinct_owner_record');
}
