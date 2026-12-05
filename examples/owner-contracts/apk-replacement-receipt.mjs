// SPDX-License-Identifier: Apache-2.0
// Development-only receipt verifier. Trusted host configuration, never caller-supplied.
// An attestation authenticates assertions; it does not independently inspect an APK.
import { createPublicKey, createHash, verify } from 'node:crypto';
import { assessApkReplacement } from './apk-replacement-admission.mjs';
const domain = 'GoreeCloud.Mesh.ApkReplacementReceipt.v1\0';
const hex = s => typeof s==='string' && /^[a-f0-9]{64}$/.test(s);
const commit = s => typeof s==='string' && /^[a-f0-9]{40}$/.test(s);
const packageId = s => typeof s==='string' && s.length<=180 && /^com\.goreecloud\.[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z][a-zA-Z0-9_]*)*$/.test(s);
const shape = (o,keys) => o!==null && typeof o==='object' && !Array.isArray(o) &&
  Object.keys(o).length===keys.length && keys.every(k=>Object.hasOwn(o,k));
const blocked = reason => ({schema:1,status:'blocked',reasons:[reason],execution:'none',writeEnabled:false});
function canonical(raw,limit) {
  if(typeof raw!=='string' || Buffer.byteLength(raw,'utf8')>limit) throw Error('invalid JSON');
  const x=JSON.parse(raw);
  // Exact serialization rejects duplicate keys, alternate encodings and trailing data.
  if(JSON.stringify(x)!==raw) throw Error('noncanonical JSON');
  return x;
}
export function createApkReceiptVerifier(trustedConfigJson, publicKeyPem, clock=Date.now) {
  // Clock injection is strictly for the trusted local host and deterministic tests.
  const c=canonical(trustedConfigJson,4096);
  if(!shape(c,['keySha256','challenge','deviceRef','profile','package','signer','artifactSha256','sourceCommit','baselineSha256']) ||
    !hex(c.keySha256)||!hex(c.challenge)||!hex(c.signer)||!hex(c.artifactSha256)||!commit(c.sourceCommit)||
    !(c.baselineSha256===null||hex(c.baselineSha256))||!packageId(c.package)||
    typeof c.deviceRef!=='string'||!/^[A-Za-z0-9_-]{1,64}$/.test(c.deviceRef)||
    !Number.isSafeInteger(c.profile)||c.profile<0||c.profile>1000000||
    typeof publicKeyPem!=='string'||publicKeyPem.length>1024||!publicKeyPem.startsWith('-----BEGIN PUBLIC KEY-----')||
    typeof clock!=='function') throw Error('invalid trusted configuration');
  const key=createPublicKey(publicKeyPem);
  if(key.asymmetricKeyType!=='ed25519'||
    createHash('sha256').update(key.export({type:'spki',format:'der'})).digest('hex')!==c.keySha256)
    throw Error('untrusted receipt key');
  const started=clock();
  if(!Number.isSafeInteger(started)||started<0||started>Number.MAX_SAFE_INTEGER-120000)throw Error('invalid clock');
  let consumed=false, expired=false, lastClock=started;
  return Object.freeze({review(raw){
    if(consumed)return blocked('challenge-consumed');
    if(expired)return blocked('challenge-expired');
    try {
      let now;
      try { now=clock(); } catch { expired=true; return blocked('challenge-expired'); }
      if(!Number.isSafeInteger(now)||now<lastClock||now-started>=120000){expired=true;return blocked('challenge-expired');}
      lastClock=now;
      const envelope=canonical(raw,32768);
      if(!shape(envelope,['payload','signature'])||typeof envelope.payload!=='string'||
        typeof envelope.signature!=='string'||!/^[A-Za-z0-9_-]{86}$/.test(envelope.signature))
        return blocked('invalid-envelope');
      const sig=Buffer.from(envelope.signature,'base64url');
      if(sig.length!==64||sig.toString('base64url')!==envelope.signature)return blocked('invalid-envelope');
      if(!verify(null,Buffer.from(domain+envelope.payload,'utf8'),key,sig))return blocked('invalid-signature');
      const r=canonical(envelope.payload,16384);
      if(!shape(r,['schema','audience','challenge','issuedAt','expiresAt','admission'])||
        r.schema!==1||r.audience!=='goreecloud.mesh.apk-review.v1'||r.challenge!==c.challenge)
        return blocked('receipt-scope-mismatch');
      if(!Number.isSafeInteger(r.issuedAt)||!Number.isSafeInteger(r.expiresAt)||
        r.issuedAt<started||r.issuedAt>now||r.expiresAt<=now||
        r.expiresAt-r.issuedAt>120000||r.expiresAt>started+120000)
        return blocked('receipt-expired-or-invalid-time');
      const a=canonical(r.admission,16384);
      const p=a?.pins;
      if(!p||p.package!==c.package||p.signer!==c.signer||p.sha256!==c.artifactSha256||
        p.sourceCommit!==c.sourceCommit||p.deviceRef!==c.deviceRef||p.profile!==c.profile||
        (a.baseline===null?null:a.baseline?.sha256)!==c.baselineSha256)
        return blocked('independent-pin-mismatch');
      const outcome=assessApkReplacement(r.admission);
      // A valid, in-scope signed review consumes this single-instance challenge,
      // even when admission is blocked. No installation or persistent replay state.
      consumed=true;
      return outcome;
    } catch { return blocked('invalid-receipt'); }
  }});
}
