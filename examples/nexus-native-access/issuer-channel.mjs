// Disposable loopback service channel; no production endpoints or credentials.
import https from 'node:https';
import { checkServerIdentity } from 'node:tls';
const path='/nexus/issuer/1/snapshot';
const limit=16384;
const canonicalRequest=r=>JSON.stringify({audience:r.audience,nonce:r.nonce});
const validRequest=r=>r && r.audience==='fixture-alpha' && typeof r.nonce==='string' &&
  r.nonce.length===64 && !/[^0-9a-f]/.test(r.nonce);
const pin=v=>typeof v==='string'&&v.length===95&&/^(?:[0-9A-F]{2}:){31}[0-9A-F]{2}$/.test(v);
export function createIssuerServer({key,cert,ca,ownerFingerprint,issuer}){
  if(!pin(ownerFingerprint)||typeof issuer!=='function')throw new Error('invalid issuer admission');
  const server=https.createServer({key,cert,ca,requestCert:true,rejectUnauthorized:true,
    minVersion:'TLSv1.3',maxVersion:'TLSv1.3',handshakeTimeout:1000,maxHeaderSize:4096},(req,res)=>{
    const finish=(status,value)=>{
      if(res.destroyed||res.writableEnded)return;
      const body=JSON.stringify(value);
      res.writeHead(status,{'content-type':'application/json','content-length':Buffer.byteLength(body),
        'cache-control':'no-store',connection:'close'});res.end(body);
    };
    const deny=()=>finish(404,{status:404});
    const count=name=>req.rawHeaders.filter((_,i)=>i%2===0).filter(v=>v.toLowerCase()===name).length;
    const length=Number(req.headers['content-length']);
    if(!req.socket.authorized||req.socket.getPeerCertificate().fingerprint256!==ownerFingerprint||
       req.method!=='POST'||req.url!==path||count('host')!==1||req.headers.host!=='127.0.0.1:'+server.address().port||
       count('content-length')!==1||!Number.isSafeInteger(length)||length<1||length>256||
       req.headers['content-type']!=='application/json'||req.headers['transfer-encoding']!==undefined||
       req.headers.authorization!==undefined||req.headers.forwarded!==undefined||req.headers['x-actor']!==undefined||
       Object.keys(req.headers).some(k=>k.startsWith('x-forwarded-')))return deny();
    let size=0;const chunks=[];
    const timer=setTimeout(()=>req.destroy(),1000);
    res.once('close',()=>clearTimeout(timer));
    req.on('error',()=>res.destroy());
    req.on('data',chunk=>{size+=chunk.length;if(size>length||size>256)req.destroy();else chunks.push(chunk);});
    req.on('end',()=>{
      if(req.destroyed||size!==length)return deny();
      let request;
      try{
        const raw=new TextDecoder('utf-8',{fatal:true}).decode(Buffer.concat(chunks));request=JSON.parse(raw);
        if(!validRequest(request)||canonicalRequest(request)!==raw)return deny();
      }catch{return deny();}
      try{const response=issuer(request);if(Buffer.byteLength(JSON.stringify(response))>limit)throw new Error('oversized');finish(200,response);}
      catch{finish(503,{status:503});}
    });
  });
  server.on('upgrade',(_,socket)=>socket.destroy());
  server.on('connect',(_,socket)=>socket.destroy());
  server.on('checkContinue',(_,res)=>{res.writeHead(417,{connection:'close'});res.end();});
  server.maxConnections=16;server.maxRequestsPerSocket=1;server.requestTimeout=1000;
  server.headersTimeout=1000;server.keepAliveTimeout=1;server.setTimeout(1000,s=>s.destroy());
  return server;
}
export function createIssuerExchange({port,key,cert,ca,issuerFingerprint}){
  if(!Number.isInteger(port)||port<1||port>65535||!pin(issuerFingerprint))throw new Error('invalid endpoint');
  return (request,{signal}={})=>new Promise((resolve,reject)=>{
    if(!validRequest(request))return reject(new Error('invalid request'));
    const body=canonicalRequest(request);
    const req=https.request({host:'127.0.0.1',port,path,method:'POST',key,cert,ca,agent:false,
      minVersion:'TLSv1.3',maxVersion:'TLSv1.3',signal,
      checkServerIdentity:(host,peer)=>checkServerIdentity('127.0.0.1',peer)||
        (peer.fingerprint256===issuerFingerprint?undefined:new Error('issuer certificate mismatch')),
      headers:{'content-type':'application/json','content-length':Buffer.byteLength(body),connection:'close'}},res=>{
        if(res.statusCode!==200||res.headers['content-type']!=='application/json'||res.headers['cache-control']!=='no-store'){
          res.destroy();return reject(new Error('issuer unavailable'));
        }
        let size=0;const chunks=[];
        res.on('data',chunk=>{size+=chunk.length;if(size>limit)res.destroy(new Error('oversized response'));else chunks.push(chunk);});
        res.on('error',reject);res.on('aborted',()=>reject(new Error('incomplete response')));
        res.on('end',()=>{try{
          const raw=new TextDecoder('utf-8',{fatal:true}).decode(Buffer.concat(chunks));
          const value=JSON.parse(raw);
          if(!value||typeof value.payload!=='string'||typeof value.signature!=='string'||JSON.stringify({payload:value.payload,signature:value.signature})!==raw)throw new Error('invalid envelope');
          resolve(value);
        }catch(error){reject(error);}});
    });
    const timer=setTimeout(()=>req.destroy(new Error('issuer deadline')),750);
    req.on('error',reject);req.on('close',()=>clearTimeout(timer));req.end(body);
  });
}
