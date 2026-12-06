// Synthetic-only Mesh contract for the bounded UCLI incident lifecycle validator.
import { readHealthContext, healthSignalAborted } from './exact-health-fixture.mjs';
export const INCIDENT_CONTRACT = Object.freeze({
  capability: 'ucli.incident.validate', source: 'GoreeCloud/UCLI-tools',
  sourceRef: '580c149c5f1b1eba514117e9d3e3fa6db2a7939d',
  schema: 1, mode: 'synthetic-local-only',
});
const privacy = Object.freeze({purpose:'synthetic-incident-validator-status', data:'aggregate-status-only', retention:'no-raw-receipt-retention'});
const security = Object.freeze({operation:'ucli.incident.validate', sourceRef:INCIDENT_CONTRACT.sourceRef, mode:'fixed-synthetic-record'});
const own = (obj,key) => Object.prototype.hasOwnProperty.call(obj,key);
const unavailable=()=>new Error('incident validation status unavailable');
const statuses=new Set(['open','investigating','blocked','workaround-validated','fixed-and-verified']);
const reasons=new Set(['root-schema','schema-version','reference','metadata','event-count','event-schema','event-kind','timestamp','chronology','exit-code','choice','field','event-after-resolution','observation-order','diagnosis-order','remediation-order','validation-order','resolution-order','unvalidated-resolution','resolution-mode','unconfirmed-cause','unreadable-or-invalid-json']);

// Only canonical bounded JSON emitted by the pinned CLI is accepted.
// Valid means structurally valid, not that the incident has been resolved.
export function projectIncidentReceipt(raw) {
  try {
    if(typeof raw!=='string' || Buffer.byteLength(raw,'utf8')>512) throw unavailable();
    const x=JSON.parse(raw);
    if(!x || Object.getPrototypeOf(x)!==Object.prototype || x.schema_version!==1 || typeof x.valid!=='boolean') throw unavailable();
    let canonical;
    if(x.valid) {
      if(!statuses.has(x.recorded_status) || !Number.isSafeInteger(x.events_checked) || x.events_checked<1 || x.events_checked>64) throw unavailable();
      const minimum={open:1,investigating:2,blocked:2,'workaround-validated':5,'fixed-and-verified':5}[x.recorded_status];
      if(x.events_checked<minimum || (x.recorded_status==='open' && x.events_checked!==1)) throw unavailable();
      canonical={schema_version:1,valid:true,recorded_status:x.recorded_status,events_checked:x.events_checked};
    } else {
      if(!reasons.has(x.reason)) throw unavailable();
      canonical={schema_version:1,valid:false,reason:x.reason};
    }
    if(raw!==JSON.stringify(canonical,null,2)+'\n') throw unavailable();
    return x.valid?'ok':'degraded';
  } catch { throw unavailable(); }
}

export function createIncidentFixtureAdapter(options) {
  const fields=Object.create(null);
  if(!options || Object.getPrototypeOf(options)!==Object.prototype) throw unavailable();
  for(const key of Reflect.ownKeys(options)) {
    const d=Object.getOwnPropertyDescriptor(options,key);
    if(!['transport','permit','privacyPermit','securityPermit','clock'].includes(key)||!d||!own(d,'value')||typeof d.value!=='function') throw unavailable();
    fields[key]=d.value;
  }
  if(!own(fields,'transport')) throw unavailable();
  const {transport,permit=()=>false,privacyPermit=()=>false,securityPermit=()=>false,clock=()=>new Date().toISOString()}=fields;
  return Object.freeze({
    async authorize(actor,capability,context) {
      const ctx=readHealthContext(context);
      if(!ctx || healthSignalAborted(ctx.signal) || capability?.id!==INCIDENT_CONTRACT.capability) return false;
      try {
        if(await permit(actor,capability,{signal:ctx.signal})!==true || healthSignalAborted(ctx.signal)) return false;
        if(await privacyPermit(actor,privacy,{signal:ctx.signal})!==true || healthSignalAborted(ctx.signal)) return false;
        return await securityPermit(actor,security,{signal:ctx.signal})===true && !healthSignalAborted(ctx.signal);
      } catch {return false;}
    },
    async readStatus(context) {
      const ctx=readHealthContext(context);
      if(!ctx || healthSignalAborted(ctx.signal)) throw unavailable();
      try {
        // Caller never selects the record, path, executable or command.
        const raw=await transport({tool:'ucli.incident.validate',signal:ctx.signal});
        if(healthSignalAborted(ctx.signal)) throw unavailable();
        const state=projectIncidentReceipt(raw), observed_at=clock();
        if(typeof observed_at!=='string'||new Date(observed_at).toISOString()!==observed_at) throw unavailable();
        return {state,observed_at};
      } catch {throw unavailable();}
    }
  });
}
