// SPDX-License-Identifier: Apache-2.0
// Synthetic metadata-only decision contract. No device, filesystem, network or write access.
// A receipt is NOT self-authenticating; a future trusted adapter must verify every field.
const hex = s => typeof s === 'string' && /^[a-f0-9]{64}$/.test(s);
const commit = s => typeof s === 'string' && /^[a-f0-9]{40}$/.test(s);
const pkg = s => typeof s === 'string' && /^com\.goreecloud\.[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z][a-zA-Z0-9_]*)*$/.test(s) && s.length <= 180;
const code = n => Number.isSafeInteger(n) && n > 0 && n <= 2100000000;
const sdk = n => Number.isSafeInteger(n) && n >= 1 && n <= 1000;
const abis = new Set(['arm64-v8a','armeabi-v7a','x86','x86_64','riscv64']);
const channels = new Set(['alpha','beta','development','debug','rc','stable']);
function shape(o, fields) {
  return o !== null && typeof o === 'object' && !Array.isArray(o) &&
    Object.keys(o).length === fields.length && fields.every(k => Object.hasOwn(o,k));
}
function result(status, reasons) {
  return {schema:1,status,reasons,execution:'none',writeEnabled:false};
}
function identity(o) {
  return shape(o,['package','versionCode','sha256','signer']) &&
    pkg(o.package) && code(o.versionCode) && hex(o.sha256) && hex(o.signer);
}
export function assessApkReplacement(json) {
  // Accept only bounded JSON strings, never caller-owned getters, proxies or executable objects.
  if (typeof json !== 'string' || json.length > 16384) return result('blocked',['invalid-input']);
  let x;
  try { x=JSON.parse(json); } catch { return result('blocked',['invalid-input']); }
  if (!shape(x,['schema','owner','target','baseline','candidate','pins','evidence']) ||
      x.schema!==1 || x.owner!=='GoreeCloud' ||
      !shape(x.target,['deviceRef','profile','sdk','abi']) ||
      typeof x.target.deviceRef!=='string' || !/^[a-zA-Z0-9_-]{1,64}$/.test(x.target.deviceRef) ||
      !Number.isSafeInteger(x.target.profile) || x.target.profile<0 || x.target.profile>1000000 ||
      !sdk(x.target.sdk) || !abis.has(x.target.abi) ||
      !(x.baseline===null || identity(x.baseline)) ||
      !shape(x.candidate,['identity','channel','sourceCommit','minSdk','abis']) ||
      !identity(x.candidate.identity) || !channels.has(x.candidate.channel) ||
      !commit(x.candidate.sourceCommit) || !sdk(x.candidate.minSdk) ||
      !Array.isArray(x.candidate.abis) || x.candidate.abis.length>5 ||
      !x.candidate.abis.every(a=>abis.has(a)) || new Set(x.candidate.abis).size!==x.candidate.abis.length ||
      !shape(x.pins,['package','signer','sha256','sourceCommit','deviceRef','profile']) ||
      !pkg(x.pins.package) || !hex(x.pins.signer) || !hex(x.pins.sha256) ||
      !commit(x.pins.sourceCommit) || typeof x.pins.deviceRef!=='string' ||
      !Number.isSafeInteger(x.pins.profile) ||
      !shape(x.evidence,['deviceVerified','inventoryComplete','baselineVerified','artifactVerified','sourceQualified','securityReviewed','migrationReviewed','recoveryVerified']) ||
      !Object.values(x.evidence).every(v=>typeof v==='boolean'))
    return result('blocked',['invalid-schema']);
  const {target:t, baseline:b, candidate:c, pins:p, evidence:e}=x;
  const a=c.identity, reasons=[];
  if (t.deviceRef!==p.deviceRef || t.profile!==p.profile) reasons.push('target-pin-mismatch');
  for (const [key,value] of Object.entries(e)) if (!value) reasons.push('missing-'+key);
  if (a.package!==p.package || (b && b.package!==p.package)) reasons.push('package-mismatch');
  if (a.signer!==p.signer || (b && b.signer!==p.signer)) reasons.push('untrusted-signer');
  if (b && a.signer!==b.signer) reasons.push('signer-mismatch');
  if (a.sha256!==p.sha256) reasons.push('artifact-pin-mismatch');
  if (c.sourceCommit!==p.sourceCommit) reasons.push('source-pin-mismatch');
  if (c.minSdk>t.sdk || (c.abis.length && !c.abis.includes(t.abi))) reasons.push('device-incompatible');
  if (!b) reasons.push('fresh-install-review-required');
  else {
    if (a.versionCode<b.versionCode) reasons.push('downgrade');
    if (a.sha256===b.sha256 && a.versionCode!==b.versionCode) reasons.push('inconsistent-identity');
    if (a.versionCode===b.versionCode && a.sha256!==b.sha256) reasons.push('same-code-different-bytes');
  }
  if (reasons.length) return result('blocked',reasons);
  if (a.versionCode===b.versionCode && a.sha256===b.sha256) return result('already-matched',[]);
  return result('ready-for-review',[]);
}
