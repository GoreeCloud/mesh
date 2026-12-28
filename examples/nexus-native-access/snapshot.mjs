// Authenticated issuer response fixture, with explicit synchronous or asynchronous transport.
import { randomBytes, sign, verify } from 'node:crypto';
import { checkedEnrollment, checkedGrant } from './read.mjs';
const domain=Buffer.concat([Buffer.from('Nexus fixture owner snapshot v1','ascii'),Buffer.from([0])]);
const bytes=payload=>Buffer.concat([domain,Buffer.from(payload,'utf8')]);
const exact=(o,keys)=>o&&typeof o==='object'&&!Array.isArray(o)&&Object.keys(o).length===keys.length&&keys.every(k=>Object.hasOwn(o,k));
const int=n=>Number.isSafeInteger(n)&&n>=0;
const nonceValid=n=>typeof n==='string'&&n.length===64&&!/[^0-9a-f]/.test(n);
const validId=s=>typeof s==='string'&&/^[a-z][a-z0-9-]{0,63}$/.test(s)&&!/[^a-z0-9-]/.test(s);
const max=8192;
export function createSnapshotIssuer({authority,signingKey,authorityId,audience}){
  if(signingKey?.type!=='private'||signingKey.asymmetricKeyType!=='ed25519'||!validId(authorityId)||audience!=='fixture-alpha')throw new Error('invalid issuer');
  return request=>{
    if(!exact(request,['audience','nonce'])||request.audience!==audience||!nonceValid(request.nonce))throw new Error('invalid request');
    const state=authority.state();
    if(state.authorityId!==authorityId||state.enrollment.owner!==audience)throw new Error('wrong authority');
    const payload=JSON.stringify({version:1,authorityId,audience,nonce:request.nonce,sequence:state.sequence,epoch:state.epoch,
      checkedAt:state.highWater,enrollment:state.enrollment,grant:state.grant});
    if(Buffer.byteLength(payload)>max)throw new Error('oversized snapshot');
    return Object.freeze({payload,signature:sign(null,bytes(payload),signingKey).toString('hex')});
  };
}
export function createVerifiedAccess({exchange,verificationKey,authorityId,audience,now=Date.now,minimumSequence=0, asynchronous=false}){
  if(verificationKey?.type!=='public'||verificationKey.asymmetricKeyType!=='ed25519'||!validId(authorityId)||audience!=='fixture-alpha'||!int(minimumSequence))throw new Error('invalid owner verifier');
  let observed=minimumSequence, epoch=0, highWater=-1;
  const begin=()=>{
    const start=now();
    if(!int(start)||start<highWater)throw new Error('owner clock unavailable');
    highWater=start;
    const nonce=randomBytes(32).toString('hex');
    return {start,nonce,request:Object.freeze({audience,nonce})};
  };
  const finish=({start,nonce},response)=>{
    if(!exact(response,['payload','signature'])||typeof response.payload!=='string'||Buffer.byteLength(response.payload)>max||
       typeof response.signature!=='string'||response.signature.length!==128||/[^0-9a-f]/.test(response.signature)||
       !verify(null,bytes(response.payload),verificationKey,Buffer.from(response.signature,'hex')))throw new Error('invalid snapshot signature');
    const s=JSON.parse(response.payload);
    if(!exact(s,['version','authorityId','audience','nonce','sequence','epoch','checkedAt','enrollment','grant'])||
       s.version!==1||s.authorityId!==authorityId||s.audience!==audience||s.nonce!==nonce||
       !int(s.sequence)||s.sequence<observed||!int(s.epoch)||s.epoch<epoch||s.epoch>s.sequence||!int(s.checkedAt))throw new Error('invalid snapshot binding');
    const enrollment=checkedEnrollment(s.enrollment),grant=s.grant===null?null:checkedGrant(s.grant);
    if(enrollment.owner!==audience|| (grant!==null&&(grant.issuer!==enrollment.issuer||grant.subject!==enrollment.subject||
      grant.owner!==audience||grant.audience!==audience||grant.fingerprint!==enrollment.fingerprint||
      grant.capability!=='fixture.alpha.status.read'||grant.effect!=='read')))throw new Error('invalid snapshot scope');
    if(JSON.stringify({version:1,authorityId,audience,nonce,sequence:s.sequence,epoch:s.epoch,checkedAt:s.checkedAt,enrollment,grant})!==response.payload)throw new Error('noncanonical snapshot');
    const end=now();
    if(!int(end)||end<start||end<highWater||end-start>1000||Math.abs(end-s.checkedAt)>1000)throw new Error('stale snapshot');
    highWater=end;observed=s.sequence;epoch=s.epoch;
    // Never extend expiry by trusting the earlier of the two clocks.
    const checkedAt=Math.max(end,s.checkedAt);
    if(grant!==null&&grant.notBefore>Math.min(end,s.checkedAt))throw new Error('future grant');
    return Object.freeze({enrollment,grant,checkedAt});
  };
  if(!asynchronous)return ()=>{const context=begin();return finish(context,exchange(context.request));};
  return async ({signal}={})=>{
    const context=begin();
    const deadline=AbortSignal.timeout(750);
    const combined=signal?AbortSignal.any([signal,deadline]):deadline;
    combined.throwIfAborted();
    const response=await exchange(context.request,{signal:combined});
    combined.throwIfAborted();
    return finish(context,response);
  };
}
