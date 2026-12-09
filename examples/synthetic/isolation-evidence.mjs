// Offline comparison of an operator-collected JSON snapshot against reviewed
// source pins. Not a collector, verifier of provenance, runtime gate or release authority.
import { readFileSync } from 'node:fs';
const pins = JSON.parse(readFileSync(new URL('./isolation-evidence-pins.json', import.meta.url), 'utf8')).pins;
export const MAX_BYTES = 65536;
const exact = (v, keys) => v !== null && typeof v === 'object' && !Array.isArray(v) &&
  Object.keys(v).length === keys.length && keys.every(k => Object.hasOwn(v, k));
const denied = reason => ({ matched: false, reason, productionReady: false });
const checkKeys = ['name', 'workflowName', 'status', 'conclusion', 'detailsUrl'];

export function evaluateEvidence(raw) {
  if (typeof raw !== 'string' || Buffer.byteLength(raw, 'utf8') > MAX_BYTES) return denied('invalid_input');
  let data;
  try { data = JSON.parse(raw); } catch { return denied('invalid_input'); }
  if (!Array.isArray(data) || data.length !== pins.length) return denied('incomplete_snapshot');
  const seen = new Set(), jobs = new Set();
  let matchedChecks = 0;
  for (const item of data) {
    if (!exact(item, ['repo', 'number', 'headRefOid', 'state', 'isDraft', 'checks']) ||
        typeof item.repo !== 'string' || seen.has(item.repo)) return denied('invalid_record');
    const pin = pins.find(p => p.repo === item.repo);
    if (!pin || item.number !== pin.pr || item.headRefOid !== pin.head ||
        item.state !== 'OPEN' || item.isDraft !== true) return denied('pin_mismatch');
    seen.add(item.repo);
    if (!Array.isArray(item.checks) || item.checks.length !== pin.checks.length) return denied('check_set_mismatch');
    const expected = [...pin.checks].sort();
    const actual = [];
    for (const c of item.checks) {
      if (!exact(c, checkKeys) || typeof c.name !== 'string' || typeof c.workflowName !== 'string' ||
          c.name.length > 160 || c.workflowName.length > 160 || c.status !== 'COMPLETED' ||
          c.conclusion !== 'SUCCESS' || typeof c.detailsUrl !== 'string' || c.detailsUrl.length > 300) {
        return denied('check_not_successful');
      }
      const prefix = 'https://github.com/GoreeCloud/' + pin.repo + '/actions/runs/';
      if (!c.detailsUrl.startsWith(prefix) || !/^[0-9]+\/job\/[0-9]+$/.test(c.detailsUrl.slice(prefix.length)) ||
          jobs.has(c.detailsUrl)) return denied('invalid_check_reference');
      jobs.add(c.detailsUrl);
      actual.push(c.workflowName + '|' + c.name);
    }
    actual.sort();
    if (actual.some((v,i) => v !== expected[i])) return denied('check_set_mismatch');
    matchedChecks += actual.length;
  }
  return { matched: true, reason: 'supplied_pinned_draft_checks_match', platforms: seen.size,
    checks: matchedChecks, productionReady: false };
}
