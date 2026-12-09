// Fixed fictional security assessment; not an authoritative evidence provider.
export const SECURITY_POLICY_SOURCE=Object.freeze({
  repository:'GoreeCloud/wardveil',
  ref:'ce615e99bc06801374eed74f4fcc7888ba898c43',
  operation:'documentor.metadata.status',
});
export function parseSecurityDecision(raw) {
  return typeof raw==='string'&&raw==='ALLOWED (synthetic Wardveil assessment only)\n';
}
