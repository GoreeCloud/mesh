// Offline Identity owner-policy fixture. Not an authentication or grant authority.
export const IDENTITY_POLICY_SOURCE=Object.freeze({
  repository:'GoreeCloud/identity',ref:'a0362eab4c3aa4fa0e0e363479d268c9ef03fb20',
  operation:'evaluate',subject:'fixture.reader',resource:'documentor.metadata.status',action:'status.read',
});
const denyReasons=new Set(['explicit_deny','default_deny','inactive_subject']);
export function parseIdentityDecision(raw) {
  if(typeof raw!=='string'||Buffer.byteLength(raw,'utf8')>256) return false;
  try {
    const x=JSON.parse(raw);
    if(!x||Object.getPrototypeOf(x)!==Object.prototype||
       raw!==JSON.stringify({allowed:x.allowed,reason:x.reason})+'\n') return false;
    if(x.allowed===true&&x.reason==='explicit_allow') return true;
    if(x.allowed===false&&denyReasons.has(x.reason)) return false;
    return false;
  } catch {return false;}
}
export function fixturePolicyRequest(state) {
  const {subject,resource,action}=IDENTITY_POLICY_SOURCE;
  if(!['allow','denied','inactive','revoked'].includes(state)) throw Error('invalid fixture policy state');
  const grant={subject,resource,action,effect:'allow'};
  return {subject,resource,action,active:state!=='inactive',
    grants:state==='revoked'?[]:state==='denied'?[grant,{...grant,effect:'deny'}]:[grant]};
}
