// Source-shaped synthetic qualification only. No subprocess or network access.
import { createHash } from 'node:crypto';
import { readHealthContext, healthSignalAborted } from './exact-health-fixture.mjs';

export const DOCUMENTOR_FORMATS_CONTRACT = Object.freeze({
  source: 'GoreeCloud/cli-documentor',
  source_ref: '716121b119eb6d19ab9a825c26e68ee65575b4e7',
  wheel_sha256: 'ee3edf7a4a3ca4493d95c2cde0ac6d51315f716257d9896bca35436f3572feab',
  version: '0.25.0',
  protocol: '2025-11-25',
  tool: 'document_formats',
  response_sha256: 'f34ecd3ba5be252a031118d16d1da73cee34e1e9ad17bc12398ee0700749b33e',
  mode: 'transport-injected-nonproduction',
});
// Proposed fixture-only purpose: not a registered GoreeShield Choices purpose.
export const DOCUMENTOR_PRIVACY_INTENT = Object.freeze({
  purpose: 'synthetic-documentor-formats-qualification',
  noticeVersion: '1-fixture',
  data: 'public-format-metadata',
  recipient: 'local-mesh-status-projection',
  retention: 'no-raw-metadata-retention',
});
// Proposed security policy input only; not a Wardveil scan request or verdict.
export const DOCUMENTOR_SECURITY_INTENT = Object.freeze({
  operation: 'documentor.formats.read',
  source: DOCUMENTOR_FORMATS_CONTRACT.source,
  sourceRef: DOCUMENTOR_FORMATS_CONTRACT.source_ref,
  transport: 'owner-local-synthetic-stdio',
  responseDigest: DOCUMENTOR_FORMATS_CONTRACT.response_sha256,
});
const unavailable = () => new Error('Documentor format metadata unavailable');
const own = (obj, key) => Object.prototype.hasOwnProperty.call(obj,key);

export function createDocumentorFormatsFixtureAdapter(options) {
  // Same inert-record discipline as the existing owner fixtures.
  const fields = Object.create(null);
  if (!options || Object.getPrototypeOf(options)!==Object.prototype) throw unavailable();
  for (const key of Reflect.ownKeys(options)) {
    const descriptor=Object.getOwnPropertyDescriptor(options,key);
    if (!['transport','permit','privacyPermit','securityPermit','clock'].includes(key) || !descriptor || !own(descriptor,'value') ||
        typeof descriptor.value!=='function') throw unavailable();
    fields[key]=descriptor.value;
  }
  if (!own(fields,'transport')) throw unavailable();
  const {transport,permit=()=>false,privacyPermit=()=>false,securityPermit=()=>false,clock=()=>new Date().toISOString()}=fields;
  return Object.freeze({
    async authorize(actor,capability,context) {
      const ctx=readHealthContext(context);
      if (!ctx || healthSignalAborted(ctx.signal)) return false;
      try {
        if ((await permit(actor,capability,{signal:ctx.signal}))!==true ||
            healthSignalAborted(ctx.signal)) return false;
        // Independent privacy decision; no bearer, document paths, or raw metadata.
        if ((await privacyPermit(actor,DOCUMENTOR_PRIVACY_INTENT,{signal:ctx.signal}))!==true ||
            healthSignalAborted(ctx.signal)) return false;
        // Independent security decision, not service health or scan cleanliness.
        return (await securityPermit(actor,DOCUMENTOR_SECURITY_INTENT,{signal:ctx.signal}))===true &&
          !healthSignalAborted(ctx.signal);
      } catch { return false; }
    },
    async readStatus(context) {
      const ctx=readHealthContext(context);
      if (!ctx || healthSignalAborted(ctx.signal)) throw unavailable();
      try {
        // No arguments or paths are selectable by the MCP client.
        const raw=await transport({tool:'document_formats',signal:ctx.signal});
        if (healthSignalAborted(ctx.signal) || typeof raw!=='string' ||
            raw.length>8192 || Buffer.byteLength(raw,'utf8')>8192 ||
            createHash('sha256').update(raw,'utf8').digest('hex')!==DOCUMENTOR_FORMATS_CONTRACT.response_sha256)
          throw unavailable();
        const observed_at=clock();
        if (typeof observed_at!=='string' || new Date(observed_at).toISOString()!==observed_at) throw unavailable();
        return {state:'ok',observed_at};
      } catch { throw unavailable(); }
    },
  });
}
