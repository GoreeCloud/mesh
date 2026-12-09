// Synthetic-only projection of an already produced owner-local context receipt.
// No acquisition invocation, filesystem, network, raw records or real worker grant.
import {createHash,createPublicKey,verify} from 'node:crypto';
import {openReplayLedger,openAnchoredReplayLedger} from './context-replay-ledger.mjs';
import {readHealthContext, healthSignalAborted} from './exact-health-fixture.mjs';

export const CONTEXT_SOURCE_CONTRACT=Object.freeze({
  capability:'ucli.context.source.status',
  ucliRef:'f06f95443982cac75938152111fa7867d6727b1a',
  aiRef:'1b806f739c207ce3122e95539d17f7ca2e5ffeab',
  mode:'synthetic-local-only',schema:1
});
const id=CONTEXT_SOURCE_CONTRACT.capability;
const privacy=Object.freeze({purpose:'synthetic-context-status',data:'status-only',retention:'no-raw-receipt-retention'});
const security=Object.freeze({operation:id,mode:'precomputed-synthetic-receipt',ucliRef:CONTEXT_SOURCE_CONTRACT.ucliRef,aiRef:CONTEXT_SOURCE_CONTRACT.aiRef});
const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
const unavailable=()=>new Error('context status unavailable');
// Exact closed canonical encoding of the successful AI admission summary.
// Refusals, extra keys, duplicates, reordered keys, alternate encodings and
// contradictory authority flags are all unavailable, not healthy.
const clean=JSON.stringify({
  state:'verified-local-snapshot',root_records:6,discovery_records:2,records_verified:8,
  permissions_granted:false,provider_transmission_authorized:false,
  repository_instruction_review_complete:false
})+'\n';

export function projectContextReceipt(raw) {
  if(typeof raw!=='string'||raw.length>512||Buffer.byteLength(raw,'utf8')>512||raw!==clean) throw unavailable();
  return 'ok';
}

function fixtureAdapter(options,project) {
  const fields=Object.create(null);
  try {
    if(!options||Object.getPrototypeOf(options)!==Object.prototype) throw unavailable();
    for(const key of Reflect.ownKeys(options)) {
      const d=Object.getOwnPropertyDescriptor(options,key);
      if(!['transport','permit','privacyPermit','securityPermit','clock'].includes(key)||!d||!own(d,'value')||typeof d.value!=='function') throw unavailable();
      fields[key]=d.value;
    }
    if(!own(fields,'transport')) throw unavailable();
  } catch {throw unavailable();}
  const {transport,permit=()=>false,privacyPermit=()=>false,securityPermit=()=>false,clock=()=>new Date().toISOString()}=fields;
  return Object.freeze({
    async authorize(actor,capability,context) {
      const ctx=readHealthContext(context);
      if(!ctx||healthSignalAborted(ctx.signal)||capability?.id!==id) return false;
      try {
        if(await permit(actor,capability,{signal:ctx.signal})!==true||healthSignalAborted(ctx.signal)) return false;
        if(await privacyPermit(actor,privacy,{signal:ctx.signal})!==true||healthSignalAborted(ctx.signal)) return false;
        return await securityPermit(actor,security,{signal:ctx.signal})===true&&!healthSignalAborted(ctx.signal);
      } catch {return false;}
    },
    async readStatus(context) {
      const ctx=readHealthContext(context);
      if(!ctx||healthSignalAborted(ctx.signal)) throw unavailable();
      try {
        const raw=await transport({tool:id,signal:ctx.signal});
        if(healthSignalAborted(ctx.signal)) throw unavailable();
        const {state,observed_at}=project(raw,clock);
        if(typeof observed_at!=='string'||new Date(observed_at).toISOString()!==observed_at||healthSignalAborted(ctx.signal)) throw unavailable();
        return {state,observed_at};
      } catch {throw unavailable();}
    }
  });
}


export function createContextSourceFixtureAdapter(options) {
  // Legacy unsigned shape test only. Never a freshness or authenticity claim.
  return fixtureAdapter(options,(raw,clock)=>({state:projectContextReceipt(raw),observed_at:clock()}));
}

const MAX_AGE_MS=60_000, MAX_REPLAY_IDS=256;
const hex64=/^[0-9a-f]{64}$/;
const hex32=/^[0-9a-f]{32}$/;
const payloadKeys=['schema_version','domain','capability','ucli_ref','ai_ref','receipt_id','completed_at','receipt'];

// Trusted owner fixture configuration, never an MCP/caller input. Only a
// canonical SPKI DER Ed25519 public key and independently approved digest.
// No signer, private key, enrollment, network or persistent replay database.
function receiptVerifier(config,durable=false,anchored=false) {
  let key,now,ledger;
  try {
    if(!config||Object.getPrototypeOf(config)!==Object.prototype) throw unavailable();
    const allowed=['publicKeyDer','keySha256','now',...(durable?['ledgerDirectory','ledgerGeneration']:[]),...(anchored?['anchorDirectory','anchorGeneration']:[])];
    const fields=Object.create(null);
    for(const k of Reflect.ownKeys(config)) {
      const d=Object.getOwnPropertyDescriptor(config,k);
      if(!allowed.includes(k)||!d||!own(d,'value')) throw unavailable();
      fields[k]=d.value;
    }
    if(typeof fields.publicKeyDer!=='string'||fields.publicKeyDer.length>128||
       typeof fields.keySha256!=='string'||!hex64.test(fields.keySha256)||
       (own(fields,'now')&&typeof fields.now!=='function')) throw unavailable();
    const der=Buffer.from(fields.publicKeyDer,'base64url');
    if(der.toString('base64url')!==fields.publicKeyDer||
       createHash('sha256').update(der).digest('hex')!==fields.keySha256) throw unavailable();
    key=createPublicKey({key:der,format:'der',type:'spki'});
    if(key.asymmetricKeyType!=='ed25519'||!key.export({format:'der',type:'spki'}).equals(der)) throw unavailable();
    now=fields.now??Date.now;
    if(anchored) ledger=openAnchoredReplayLedger(fields.ledgerDirectory,fields.ledgerGeneration,fields.keySha256,fields.anchorDirectory,fields.anchorGeneration);
    else if(durable) ledger=openReplayLedger(fields.ledgerDirectory,fields.ledgerGeneration,fields.keySha256);
  } catch {throw unavailable();}
  const seen=new Map();
  let highWater=-1;
  return Object.freeze({
    project(raw) {
      try {
        if(typeof raw!=='string'||raw.length>2048||Buffer.byteLength(raw,'utf8')>2048) throw unavailable();
        const envelope=JSON.parse(raw);
        if(!envelope||typeof envelope.payload!=='string'||typeof envelope.signature!=='string'||
           envelope.payload.length>1024||envelope.signature.length!==86||
           raw!==JSON.stringify({payload:envelope.payload,signature:envelope.signature})+'\n') throw unavailable();
        const signature=Buffer.from(envelope.signature,'base64url');
        if(signature.length!==64||signature.toString('base64url')!==envelope.signature||
           !verify(null,Buffer.from(envelope.payload,'utf8'),key,signature)) throw unavailable();
        const p=JSON.parse(envelope.payload);
        if(!p||typeof p!=='object'||Array.isArray(p)||
           !payloadKeys.every(k=>own(p,k))||
           envelope.payload!==JSON.stringify(Object.fromEntries(payloadKeys.map(k=>[k,p[k]])))||
           p.schema_version!==1||p.domain!=='goreecloud.synthetic.context-receipt.v1'||
           p.capability!==id||p.ucli_ref!==CONTEXT_SOURCE_CONTRACT.ucliRef||p.ai_ref!==CONTEXT_SOURCE_CONTRACT.aiRef||
           typeof p.receipt_id!=='string'||!hex32.test(p.receipt_id)||typeof p.completed_at!=='string') throw unavailable();
        projectContextReceipt(p.receipt);
        const completed=Date.parse(p.completed_at), current=now();
        if(!Number.isFinite(completed)||new Date(completed).toISOString()!==p.completed_at||
           !Number.isSafeInteger(current)||current<0||current<highWater) throw unavailable();
        if(durable) {
          // The transaction independently checks time, key scope and replay.
          // Commit must finish before the status becomes visible.
          if(!ledger.consume(p.receipt_id,completed,current)) throw unavailable();
          return {state:'ok',observed_at:p.completed_at};
        }
        highWater=current;
        if(completed>current||current-completed>=MAX_AGE_MS) throw unavailable();
        for(const [id,expires] of seen) if(expires<=current) seen.delete(id);
        if(seen.has(p.receipt_id)||seen.size>=MAX_REPLAY_IDS) throw unavailable();
        // Synchronous check-and-consume: no await before the replay ID is
        // reserved. Do not retain raw receipts or evict still-live IDs.
        seen.set(p.receipt_id,completed+MAX_AGE_MS);
        return {state:'ok',observed_at:p.completed_at};
      } catch {throw unavailable();}
    }
  });
}

export function createContextReceiptVerifier(config) {
  return receiptVerifier(config,false);
}

export function createDurableContextReceiptVerifier(config) {
  return receiptVerifier(config,true);
}

export function createDurableAuthenticatedContextSourceFixtureAdapter(options,ownerConfig) {
  const verifier=createDurableContextReceiptVerifier(ownerConfig);
  return fixtureAdapter(options,raw=>verifier.project(raw));
}

// Same independent grants and no-argument bridge as the unsigned fixture.
// Authenticated path has no unsigned fallback and exposes the signed
// acquisition completion time, not projection time.
export function createAuthenticatedContextSourceFixtureAdapter(options,ownerConfig) {
  const verifier=createContextReceiptVerifier(ownerConfig);
  return fixtureAdapter(options,raw=>verifier.project(raw));
}

// Explicit anchored mode: no fallback to the unanchored verifier.
export function createAnchoredContextReceiptVerifier(config) {
  return receiptVerifier(config,true,true);
}
export function createAnchoredAuthenticatedContextSourceFixtureAdapter(options,ownerConfig) {
  const verifier=createAnchoredContextReceiptVerifier(ownerConfig);
  return fixtureAdapter(options,raw=>verifier.project(raw));
}
