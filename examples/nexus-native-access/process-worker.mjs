// Private child-process fixture controlled only by its test parent's IPC.
// Not a service launcher or production configuration interface.
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {createPrivateKey,createPublicKey,sign} from 'node:crypto';
import {createReadFixture,fingerprint} from './read.mjs';
import {initialState} from './lifecycle.mjs';
import {openCheckpoint,checkpointOf} from './checkpoint.mjs';
import {openDurableLifecycle} from './durable.mjs';
import {createSnapshotIssuer,createVerifiedAccess} from './snapshot.mjs';
import {createIssuerServer,createIssuerExchange} from './issuer-channel.mjs';

const [role,dir,portText,mode]=process.argv.slice(2);
if(!process.send||!['issuer','owner'].includes(role)||!dir||!['init','recover'].includes(mode))throw new Error('fixture parent required');
const port=Number(portText);
if(!Number.isSafeInteger(port)||port<0||port>65535)throw new Error('invalid port');
const read=name=>readFileSync(join(dir,name));
const credentials=name=>({key:read(name+'.key'),cert:read(name+'.pem'),ca:read('ca.pem')});
const cfg=JSON.parse(read('config.json'));
const verificationKey=createPublicKey(read('signing-public.pem'));
const authorityId='fixture-process',audience='fixture-alpha';
// Deterministic grant time; real network timers still govern transport.
const now=()=>1000;
let server,authority,anchor;
let responseMode="normal",lastResponse;
let closing=false;
function close(code=0){
  if(closing)return;
  closing=true;
  if(server){server.close(()=>{});server.closeAllConnections();}
  authority?.close();anchor?.close();
  process.exit(code);
}
process.once('disconnect',()=>close());
process.once('SIGTERM',()=>close());
if(role==='issuer'){
  const signingKey=createPrivateKey(read('signing-private.pem'));
  const enrollment={issuer:'fixture-ca',subject:'fixture-alice',owner:audience,fingerprint:cfg.appFingerprint};
  const initialize=mode==='init';
  anchor=openCheckpoint({path:join(dir,'checkpoint.sqlite'),initialize,...(initialize?{initial:checkpointOf(initialState(enrollment,authorityId),verificationKey)}:{})});
  authority=openDurableLifecycle({path:join(dir,'issuer.sqlite'),signingKey,verificationKey,authorityId,checkpoint:anchor,initialize,now,...(initialize?{enrollment}:{})});
  // Complete the initial durable clock observation before advertising readiness.
  authority.state();
  const issuer=createSnapshotIssuer({authority,signingKey,authorityId,audience});
  server=createIssuerServer({...credentials('issuer'),ownerFingerprint:fingerprint(read('owner-client.pem')),issuer:request=>{
    if(responseMode==='replay')return lastResponse;
    const response=issuer(request);
    if(responseMode==='corrupt')return {...response,signature:'00'.repeat(64)};
    if(['wrong-audience','old-sequence','wrong-scope','future-grant'].includes(responseMode)){
      // Deliberately invalid but correctly signed projection, only via parent test IPC.
      const projection=JSON.parse(response.payload);
      if(responseMode==='wrong-audience')projection.audience='fixture-beta';
      if(responseMode==='old-sequence')projection.sequence=0;
      if(responseMode==='wrong-scope')projection.grant.capability='fixture.alpha.other.read';
      if(responseMode==='future-grant')projection.grant.notBefore=1001;
      const payload=JSON.stringify(projection);
      const domain=Buffer.concat([Buffer.from('Nexus fixture owner snapshot v1','ascii'),Buffer.from([0])]);
      return {payload,signature:sign(null,Buffer.concat([domain,Buffer.from(payload,'utf8')]),signingKey).toString('hex')};
    }
    lastResponse=response;return response;
  }});
}else{
  const exchange=createIssuerExchange({port:cfg.issuerPort,...credentials('owner-client'),issuerFingerprint:fingerprint(read('issuer.pem'))});
  const access=createVerifiedAccess({exchange,verificationKey,authorityId,audience,now,asynchronous:true});
  server=createReadFixture({...credentials('server'),currentAccessAsync:access});
}
server.on('error',()=>close(1));
server.listen(port,'127.0.0.1',()=>process.send({type:'ready',role,port:server.address().port,pid:process.pid}));
process.on('message',message=>{
  // No network mutation endpoint, arbitrary command execution or caller-supplied paths.
  if(message?.type==='close'){close();return;}
  if(role==='issuer'&&message?.type==='fixture-response'&&['normal','corrupt','replay','wrong-audience','old-sequence','wrong-scope','future-grant'].includes(message.mode)){responseMode=message.mode;process.send({type:'configured'});return;}
  if(role!=='issuer'||!['issue','revoke'].includes(message?.type)||!Number.isSafeInteger(message.revision)){
    process.send({type:'error'});return;
  }
  try{
    const result=message.type==='issue'?authority.issue(message.revision,121000):authority.revoke(message.revision);
    process.send({type:'committed',revision:result.revision});
  }catch{process.send({type:'error'});}
});
