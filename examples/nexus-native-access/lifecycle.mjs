// Disposable single-principal authority; no network mutators.
import { checkedEnrollment, checkedGrant } from './read.mjs';
const MAX_LIFETIME = 300_000;
const integer = n => Number.isSafeInteger(n) && n >= 0;
const exact = (o, keys) => o && typeof o === 'object' && !Array.isArray(o) &&
  Object.keys(o).length === keys.length && keys.every(k => Object.hasOwn(o,k));
const id = s => typeof s === 'string' && s.length <= 64 && /^[a-z][a-z0-9-]*$/.test(s) && !/[^a-z0-9-]/.test(s);
export function initialState(enrollment, authorityId = 'fixture-authority') {
  return validateState({version:1,authorityId,sequence:0,revision:0,epoch:0,highWater:-1,
    enrollment:checkedEnrollment(enrollment),grantId:null,grant:null,retired:[]});
}
export function validateState(s) {
  if (!exact(s,['version','authorityId','sequence','revision','epoch','highWater','enrollment','grantId','grant','retired']) ||
      s.version !== 1 || !id(s.authorityId) || !integer(s.sequence) || !integer(s.revision) ||
      !integer(s.epoch) || s.epoch > s.revision || s.revision > s.sequence ||
      !(s.highWater === -1 ? s.sequence === 0 : integer(s.highWater))) throw new Error('invalid lifecycle state');
  const enrollment=checkedEnrollment(s.enrollment);
  if (!Array.isArray(s.retired) || s.retired.length > 32 || s.retired.length > s.epoch ||
      new Set(s.retired).size !== s.retired.length || s.retired.includes(enrollment.fingerprint)) throw new Error('invalid retired keys');
  for(const fingerprint of s.retired) checkedEnrollment({...enrollment,fingerprint});
  const grant=s.grant===null?null:checkedGrant(s.grant);
  if (grant===null ? s.grantId!==null : (!integer(s.grantId) || s.grantId<1 || s.grantId>s.revision ||
      grant.issuer!==enrollment.issuer || grant.subject!==enrollment.subject || grant.owner!==enrollment.owner ||
      grant.fingerprint!==enrollment.fingerprint || grant.audience!==enrollment.owner ||
      grant.capability!=='fixture.alpha.status.read' || grant.effect!=='read' || grant.notBefore>s.highWater)) throw new Error('invalid stored grant');
  return Object.freeze({version:1,authorityId:s.authorityId,sequence:s.sequence,revision:s.revision,epoch:s.epoch,
    highWater:s.highWater,enrollment,grantId:s.grantId,grant,retired:Object.freeze([...s.retired])});
}
export function advance(s, now, action='read', expected, value) {
  const at=now();
  if(!integer(at)||at<s.highWater) throw new Error('clock unavailable');
  if(action!=='read' && expected!==s.revision) throw new Error('stale revision');
  if(action==='read' && at===s.highWater) return s;
  if(s.sequence===Number.MAX_SAFE_INTEGER || (action!=='read' && s.revision===Number.MAX_SAFE_INTEGER)) throw new Error('revision exhausted');
  const next={...s,sequence:s.sequence+1,highWater:at};
  const active=s.grant!==null&&!s.grant.revoked&&at>=s.grant.notBefore&&at<s.grant.expires;
  const expiry=()=>{if(!integer(value)||value<=at||value-at>MAX_LIFETIME)throw new Error('invalid lifetime');};
  if(action!=='read') next.revision++;
  switch(action){
    case 'read':break;
    case 'issue':
      expiry();if(active)throw new Error('active grant exists');
      next.grantId=next.revision;
      next.grant={...s.enrollment,audience:s.enrollment.owner,capability:'fixture.alpha.status.read',effect:'read',revoked:false,notBefore:at,expires:value};
      break;
    case 'renew':
      expiry();if(!active||value<=s.grant.expires)throw new Error('renewal denied');
      next.grant={...s.grant,expires:value};break;
    case 'revoke':
      if(s.grant===null||s.grant.revoked)throw new Error('no revocable grant');
      next.grant={...s.grant,revoked:true};next.epoch++;break;
    case 'rotate': {
      const enrollment=checkedEnrollment({...s.enrollment,fingerprint:value});
      if(s.retired.length>=32||value===s.enrollment.fingerprint||s.retired.includes(value))throw new Error('key reuse or rotation limit');
      next.enrollment=enrollment;next.retired=[...s.retired,s.enrollment.fingerprint];
      next.grant=null;next.grantId=null;next.epoch++;break;
    }
    default:throw new Error('unknown lifecycle action');
  }
  return validateState(next);
}
export function lifecycleMethods(apply) {
  const change=(action,expected,value)=>{const s=apply(action,expected,value);return Object.freeze({revision:s.revision,grant:s.grant});};
  return Object.freeze({
    snapshot(){const s=apply('read');return Object.freeze({enrollment:s.enrollment,grant:s.grant,checkedAt:s.highWater});},
    state(){return apply('read');},
    issue:(expected,expires)=>change('issue',expected,expires),
    renew:(expected,expires)=>change('renew',expected,expires),
    revoke:expected=>change('revoke',expected),
    rotate:(expected,fingerprint)=>change('rotate',expected,fingerprint)
  });
}
export function createLifecycle({enrollment,now=Date.now}) {
  let state=initialState(enrollment);
  return lifecycleMethods((action,expected,value)=>state=advance(state,now,action,expected,value));
}
