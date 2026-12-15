// Offline planner only. Verification assertions must be supplied by a trusted owner adapter.
// No credentials, network, filesystem mutation, or deletion authority.
const platforms = new Set(['Android','Linux','Windows','MacOS','iOS','Web','Cross-Platform']);
const valid = (ok, message) => { if (!ok) throw new Error(message); };
const component = s => typeof s === 'string' && /^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$/.test(s) && !s.endsWith('.') && !s.includes('..');
const digest = s => typeof s === 'string' && /^[a-f0-9]{64}$/.test(s);
const integer = n => Number.isSafeInteger(n) && n >= 0;
// Canonical bounded SemVer precedence; build metadata belongs to the separate build ID.
function versionParts(s) {
  valid(typeof s === 'string' && s.length <= 128, 'Unrecognized canonical version');
  const match = /^(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$/.exec(s);
  valid(match && match[0] === s, 'Unrecognized canonical version');
  const pre = match[4] === undefined ? null : match[4].split('.');
  if (pre) {
    valid(pre.length <= 16 && pre.every(x => !/^\d+$/.test(x) || /^(0|[1-9][0-9]{0,8})$/.test(x)), 'Invalid numeric prerelease identifier');
  }
  return { core: match.slice(1,4).map(Number), pre };
}
function compare(a,b) {
  const x=versionParts(a), y=versionParts(b);
  for(let i=0;i<3;i++) if(x.core[i]!==y.core[i]) return x.core[i]-y.core[i];
  if(x.pre===null || y.pre===null) return Number(x.pre===null)-Number(y.pre===null);
  for(let i=0;i<Math.min(x.pre.length,y.pre.length);i++){
    const left=x.pre[i], right=y.pre[i];
    if(left===right) continue;
    const ln=/^\d+$/.test(left), rn=/^\d+$/.test(right);
    if(ln && rn) return Number(left)-Number(right);
    if(ln!==rn) return ln ? -1 : 1;
    return left<right ? -1 : 1;
  }
  return x.pre.length-y.pre.length;
}
export function planRetention(input) {
  valid(input && input.schema===1 && input.owner==='GoreeCloud', 'Unknown schema or owner');
  valid(platforms.has(input.platform) && component(input.repository) && component(input.family), 'Invalid family identity');
  valid(Array.isArray(input.requiredSlots) && input.requiredSlots.length>0 && input.requiredSlots.length<=32 && input.requiredSlots.every(component) && new Set(input.requiredSlots).size===input.requiredSlots.length, 'Invalid required format/variant slots');
  valid(Array.isArray(input.builds) && input.builds.length<=10000, 'Invalid inventory size');
  const groups=new Map(), paths=new Set(), ids=new Set(), slots=new Set(input.requiredSlots);
  const base=input.platform+'/'+input.repository+'/';
  for(const b of input.builds) {
    valid(b && component(b.id) && !ids.has(b.id), 'Duplicate or invalid build ID'); ids.add(b.id);
    versionParts(b.version);
    valid(integer(b.order) && ['release','preview'].includes(b.channel), 'Missing verified build order/channel');
    valid(typeof b.metadataVerified==='boolean' && typeof b.dependenciesClear==='boolean' && typeof b.recoveryVerified==='boolean', 'Missing owner verification flags');
    valid(Array.isArray(b.files) && b.files.length>0 && b.files.length<=64, 'Invalid build files');
    const seen=new Set();
    for(const f of b.files) {
      valid(f && component(f.slot) && !seen.has(f.slot), 'Duplicate or invalid slot'); seen.add(f.slot);
      valid(typeof f.path==='string' && f.path.startsWith(base) && f.path.length<=1024 && f.path.split('/').every(component), 'Path outside family or ambiguous');
      const key=f.path.toLowerCase(); valid(!paths.has(key), 'Duplicate or case-colliding path'); paths.add(key);
      valid(digest(f.sha256) && integer(f.size), 'Invalid digest or size');
      valid(['stored-verified','available','unverified'].includes(f.state), 'Unknown file state');
    }
    const g=groups.get(b.version)||[]; g.push(b); groups.set(b.version,g);
  }
  const versions=[...groups.keys()].sort((a,b)=>compare(b,a));
  const selected=versions.slice(0,3), keep=[], fetch=[], prune=[], blocked=[];
  if(input.inventoryComplete!==true) blocked.push('Incomplete inventory');
  if(input.exclusiveWriterVerified!==true) blocked.push('Exclusive writer not verified');
  for(const b of input.builds) if(!b.metadataVerified || b.files.some(f=>f.state==='unverified')) blocked.push('Unverified metadata or file: '+b.id);
  const chosen=new Set();
  for(const version of selected) {
    const builds=groups.get(version).slice().sort((a,b)=>Number(b.channel==='release')-Number(a.channel==='release') || b.order-a.order);
    const b=builds[0];
    if(builds.length>1 && builds[1].channel===b.channel && builds[1].order===b.order) blocked.push('Ambiguous preferred build: '+version);
    chosen.add(b.id);
    const provided=new Set(b.files.map(f=>f.slot));
    if([...slots].some(s=>!provided.has(s))) blocked.push('Missing required format/variant: '+version);
    for(const f of b.files) {
      const item={version,build:b.id,slot:f.slot,path:f.path,sha256:f.sha256,size:f.size};
      if(f.state==='stored-verified') keep.push(item);
      else if(f.state==='available') fetch.push(item);
    }
    if(!b.recoveryVerified) blocked.push('Retained recovery unverified: '+version);
  }
  if(fetch.length) blocked.push('Selected files not yet stored and verified');
  for(const b of input.builds) {
    if(chosen.has(b.id)) continue;
    const stored=b.files.filter(f=>f.state==='stored-verified');
    if(!stored.length) continue;
    if(!b.dependenciesClear || !b.recoveryVerified) {
      blocked.push('Superseded build still needed or recovery unverified: '+b.id); continue;
    }
    for(const f of stored) prune.push({version:b.version,build:b.id,slot:f.slot,path:f.path,sha256:f.sha256,size:f.size,reason:selected.includes(b.version)?'superseded-build':'outside-three-version-window'});
  }
  return {schema:1,owner:input.owner,repository:input.repository,platform:input.platform,family:input.family,selectedVersions:selected,keep,fetch,pruneCandidates:blocked.length?[]:prune,blocked,execution:'none'};
}

// Explicit review adapter for the historical Android Access flat artifact layout.
// Logical planner paths are NOT storage locators. No caller can turn this into a prune plan.
export function reviewAndroidAccessFlatInventory(rows) {
  valid(Array.isArray(rows) && rows.length>0 && rows.length<=1000, 'Invalid flat review inventory');
  const observed=new Map(), versions=new Set();
  const builds=rows.map(row=>{
    valid(row && Object.keys(row).sort().join(',')==='bytes,path,sha256,source,version,versionCode', 'Invalid flat review row');
    const m=typeof row.path==='string' && /^Android\/Android-Access-(0\.1\.0-alpha\.([1-9][0-9]{0,8}))-([a-f0-9]{7})-debug\.apk$/.exec(row.path);
    valid(m && m[0]===row.path, 'Unexpected flat Android Access path');
    valid(row.version===m[1] && row.versionCode===Number(m[2]), 'Version evidence mismatch');
    valid(typeof row.source==='string' && /^[a-f0-9]{40}$/.test(row.source) && row.source.startsWith(m[3]), 'Source evidence mismatch');
    valid(digest(row.sha256) && integer(row.bytes) && row.bytes>0, 'Invalid flat review digest or size');
    valid(!observed.has(row.path) && !versions.has(row.version), 'Ambiguous flat review version or path');
    versions.add(row.version);
    observed.set(row.path,row);
    return {id:'alpha-'+row.versionCode,version:row.version,order:row.versionCode,channel:'preview',
      metadataVerified:false,dependenciesClear:false,recoveryVerified:false,
      files:[{slot:'apk',path:'Android/android-access/alpha-'+row.versionCode+'/app-debug.apk',
        sha256:row.sha256,size:row.bytes,state:'unverified'}]};
  });
  const plan=planRetention({schema:1,owner:'GoreeCloud',repository:'android-access',platform:'Android',
    family:'application',requiredSlots:['apk'],inventoryComplete:false,exclusiveWriterVerified:false,builds});
  const keep=new Set(plan.selectedVersions);
  const review=rows.filter(r=>keep.has(r.version)).map(r=>({version:r.version,observedPath:r.path,bytes:r.bytes,sha256:r.sha256}));
  review.sort((a,b)=>compare(b.version,a.version));
  return {schema:1,scope:'android-access-flat-review',selectedVersions:plan.selectedVersions,
    retainedReview:review,observedCount:rows.length,pruneCandidates:[],
    blocked:['Read-only mapping; verify live identity, complete inventory, exclusive writer and recovery separately',...plan.blocked],
    execution:'none'};
}
