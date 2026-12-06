// Synthetic-only metadata projection; no runtime or release health assertion.
import {createHash} from 'node:crypto';
import {readHealthContext,healthSignalAborted} from './exact-health-fixture.mjs';
export const FLEET_SELECTION_CONTRACT=Object.freeze({
  capability:'ucli.fleet.selection',source:'GoreeCloud/UCLI-tools',
  sourceRef:'70270aeb501e1eee3c68d4e468a17517929aa31c',
  sourceTree:'3c64948fd802f3efa02add617aab99a5a74627fa',
  schema:1,mode:'synthetic-local-only',production_authorized:false
});
const unavailable=()=>new Error('fleet selection status unavailable');
const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
const exact=(o,keys)=>o&&Object.getPrototypeOf(o)===Object.prototype&&Object.keys(o).length===keys.length&&keys.every(k=>own(o,k));
const hex=(x,n)=>typeof x==='string'&&x.length===n&&/^[0-9a-f]+$/.test(x);
const ref=x=>exact(x,['approval_sha256','slot'])&&hex(x.approval_sha256,64)&&hex(x.slot,40);
const canonRef=x=>({approval_sha256:x.approval_sha256,slot:x.slot});
export function projectFleetReceipt(raw) {
  try {
    if(typeof raw!=='string'||Buffer.byteLength(raw,'utf8')>2048) throw unavailable();
    const x=JSON.parse(raw);
    if(!exact(x,['schema_version','kind','state_sha256','selection','applied','launcher_changed','activation_authorized','remote_execution_allowed'])||
      x.schema_version!==1||x.kind!=='ucli-fleet-selection'||
      ['applied','launcher_changed','activation_authorized','remote_execution_allowed'].some(k=>x[k]!==false)) throw unavailable();
    let selection=null;
    if(x.selection===null) {
      if(x.state_sha256!=='absent') throw unavailable();
    } else {
      const s=x.selection;
      if(!exact(s,['schema_version','active','previous'])||s.schema_version!==1||!ref(s.active)||
        (s.previous!==null&&(!ref(s.previous)||s.previous.slot===s.active.slot))) throw unavailable();
      selection={active:canonRef(s.active),previous:s.previous===null?null:canonRef(s.previous),schema_version:1};
      const digest=createHash('sha256').update(JSON.stringify(selection)+'\n').digest('hex');
      if(x.state_sha256!==digest) throw unavailable();
    }
    const canonical={schema_version:1,kind:'ucli-fleet-selection',state_sha256:x.state_sha256,selection,
      applied:false,launcher_changed:false,activation_authorized:false,remote_execution_allowed:false};
    if(raw!==JSON.stringify(canonical,null,2)+'\n') throw unavailable();
    // ok means canonical metadata contains two distinct selection refs; not
    // payload presence, launchability, runtime integrity or service health.
    return selection&&selection.previous!==null?'ok':'degraded';
  } catch {throw unavailable();}
}
export function createFleetSelectionFixtureAdapter(options) {
  const fields=Object.create(null);
  if(!options||Object.getPrototypeOf(options)!==Object.prototype) throw unavailable();
  for(const key of Reflect.ownKeys(options)) {
    const d=Object.getOwnPropertyDescriptor(options,key);
    if(!['transport','permit','privacyPermit','securityPermit','clock'].includes(key)||!d||!own(d,'value')||typeof d.value!=='function') throw unavailable();
    fields[key]=d.value;
  }
  if(!own(fields,'transport')) throw unavailable();
  const {transport,permit=()=>false,privacyPermit=()=>false,securityPermit=()=>false,clock=()=>new Date().toISOString()}=fields;
  const privacy=Object.freeze({purpose:'synthetic-fleet-selection-metadata',data:'aggregate-status-only',retention:'no-raw-receipt-retention'});
  const security=Object.freeze({operation:'ucli.fleet.selection',sourceRef:FLEET_SELECTION_CONTRACT.sourceRef,mode:'fixed-owner-synthetic-workspace'});
  return Object.freeze({
    async authorize(actor,capability,context) {
      const ctx=readHealthContext(context);
      if(!ctx||healthSignalAborted(ctx.signal)||capability?.id!==FLEET_SELECTION_CONTRACT.capability)return false;
      try {
        if(await permit(actor,capability,{signal:ctx.signal})!==true||healthSignalAborted(ctx.signal))return false;
        if(await privacyPermit(actor,privacy,{signal:ctx.signal})!==true||healthSignalAborted(ctx.signal))return false;
        return await securityPermit(actor,security,{signal:ctx.signal})===true&&!healthSignalAborted(ctx.signal);
      } catch{return false;}
    },
    async readStatus(context) {
      const ctx=readHealthContext(context);
      if(!ctx||healthSignalAborted(ctx.signal))throw unavailable();
      try {
        const raw=await transport({tool:'ucli.fleet.selection',signal:ctx.signal});
        if(healthSignalAborted(ctx.signal))throw unavailable();
        const state=projectFleetReceipt(raw),observed_at=clock();
        if(typeof observed_at!=='string'||new Date(observed_at).toISOString()!==observed_at)throw unavailable();
        return {state,observed_at};
      }catch{throw unavailable();}
    }
  });
}
