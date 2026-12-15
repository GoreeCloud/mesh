// Passive synthetic presentation; no storage, network, or authorization.
export const UI_SOURCE=Object.freeze({
  repository:'GoreeCloud/gc-ui',ref:'3e7b713f0dd8d0308dfaaae91b724f976db319d3',
});
const outcomes=Object.freeze({
  denied:['permission-denied','Metadata status withheld'],
  unavailable:['error','Metadata status unavailable'],
  timed_out:['timed-out','Metadata check timed out'],
  unsupported:['unknown','Metadata check unsupported'],
  invalid_response:['error','Metadata response invalid'],
});
function fields(value,keys) {
  if(!value||Object.getPrototypeOf(value)!==Object.prototype||
     Reflect.ownKeys(value).length!==keys.length) return null;
  const result=Object.create(null);
  for(const key of keys) {
    const d=Object.getOwnPropertyDescriptor(value,key);
    if(!d||!Object.hasOwn(d,'value')) return null;
    result[key]=d.value;
  }
  return result;
}
const unknown=()=>({state:'unknown',label:'Metadata status unknown'});
export function projectStatus(result,now) {
  try {
    if(!Number.isSafeInteger(now)||now<0) return unknown();
    const positive=fields(result,['ok','kind','capabilityId','evidence_status','data']);
    if(positive?.ok===true&&positive.kind==='synthetic_result'&&
       positive.capabilityId==='documentor.metadata.status'&&positive.evidence_status==='prototype') {
      const data=fields(positive.data,['state','observed_at']);
      if(!data||!['ok','degraded'].includes(data.state)||typeof data.observed_at!=='string') return unknown();
      const timestamp=Date.parse(data.observed_at);
      if(!Number.isFinite(timestamp)||new Date(timestamp).toISOString()!==data.observed_at||timestamp>now) return unknown();
      // A short, local display freshness policy, not a security evidence lifetime.
      if(now-timestamp>5000) return {state:'stale',label:'Metadata status stale — check again'};
      return data.state==='ok'
        ?{state:'healthy',label:'Synthetic metadata structure valid'}
        :{state:'degraded',label:'Synthetic metadata needs review'};
    }
    const negative=fields(result,['ok','error']);
    if(negative?.ok===false) {
      const error=fields(negative.error,['code']);
      if(error&&typeof error.code==='string'&&Object.hasOwn(outcomes,error.code)) {
        const [state,label]=outcomes[error.code];
        return {state,label};
      }
    }
    return unknown();
  } catch {return unknown();}
}
// Trusted consumer injects the reviewed GC UI module and a DOM; no UI actions.
export function renderDocumentorStatus(ui,doc,result,now) {
  const view=projectStatus(result,now);
  if(['healthy','degraded'].includes(view.state))
    return ui.createStatusIndicator(view,doc);
  return ui.createAsyncFeedback(view,doc);
}
