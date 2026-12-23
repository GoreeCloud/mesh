// SPDX-License-Identifier: Apache-2.0
// Local synthetic HTTP reference profile. Never deploy as a production server.
import { createServer } from 'node:http';
import { timingSafeEqual } from 'node:crypto';
import { createFixtureHarness } from './fixtures.mjs';
import { createCapabilityApi } from './capability-api.mjs';

const prefix = '/nexus/0.1/capabilities';
const alpha = 'mesh__fixture_alpha_status__status_read';
const beta = 'mesh__fixture_beta_status__status_read';
const tokenPattern = /^[a-f0-9]{64}$/;
const capabilityPattern = /^[a-z][a-z0-9_]{1,100}$/;
const titles = {400:'Bad Request',401:'Unauthorized',404:'Not Found',405:'Method Not Allowed',413:'Content Too Large',503:'Service Unavailable'};
function respond(req, res, status, value, extra = {}) {
  const body = Buffer.from(JSON.stringify(value));
  res.writeHead(status, {
    'Content-Type': status === 200 ? 'application/json' : 'application/problem+json',
    'Content-Length': body.length, 'Cache-Control':'no-store',
    'X-Content-Type-Options':'nosniff', Connection:'close', ...extra,
  });
  res.end(req.method === 'HEAD' ? undefined : body);
}
function problem(req,res,status,extra) {
  respond(req,res,status,{type:'about:blank',title:titles[status],status},extra);
}
// Caller provides ephemeral test-only credentials; no defaults, no environment or disk reads.
export async function startCapabilityHttpFixture({alphaToken, betaToken} = {}) {
  if (typeof alphaToken !== 'string' || typeof betaToken !== 'string' ||
      !tokenPattern.test(alphaToken) || !tokenPattern.test(betaToken) || alphaToken === betaToken)
    throw new TypeError('Two distinct 32-byte hexadecimal fixture credentials required');
  const tokens = [Buffer.from(alphaToken,'hex'), Buffer.from(betaToken,'hex')];
  const harness = createFixtureHarness();
  const scopedApi = permitted => createCapabilityApi(harness, {
    resolveActor: ctx => ctx.actor,
    authorize: (actor,name) => actor === 'fixture.reader' && name === permitted,
  });
  const apis = [scopedApi(alpha), scopedApi(beta)];
  const server = createServer({
    maxHeaderSize:4096, requestTimeout:3000, headersTimeout:2000,
    connectionsCheckingInterval:250, keepAliveTimeout:500,
  }, async (req,res) => {
    try {
      const headers = req.headersDistinct;
      if (headers.host?.length !== 1 || headers.host[0] !== '127.0.0.1:' + server.address().port ||
          headers.origin || headers.forwarded || headers['x-forwarded-for'] ||
          headers['x-forwarded-host'] || headers['x-forwarded-proto'] ||
          headers['transfer-encoding'] || (headers['content-length'] &&
            (headers['content-length'].length !== 1 || headers['content-length'][0] !== '0')))
        return problem(req,res,400);
      const auth = headers.authorization;
      const match = auth?.length === 1 && /^Bearer ([a-f0-9]{64})$/.exec(auth[0]);
      if (!match) return problem(req,res,401,{'WWW-Authenticate':'Bearer'});
      const raw = Buffer.from(match[1],'hex');
      const a = timingSafeEqual(raw,tokens[0]), b = timingSafeEqual(raw,tokens[1]);
      if (!a && !b) return problem(req,res,401,{'WWW-Authenticate':'Bearer'});
      const permitted = a ? alpha : beta;
      const api = apis[a ? 0 : 1];
      const path = req.url;
      const id = path.startsWith(prefix+'/') ? path.slice(prefix.length+1) : null;
      if (path !== prefix && (!id || !capabilityPattern.test(id))) return problem(req,res,404);
      if (!['GET','HEAD'].includes(req.method)) return problem(req,res,405,{Allow:'GET, HEAD'});
      const ctx = {actor:'fixture.reader'};
      if (path === prefix) {
        const result = await api.request({version:'0.1',operation:'discover'},ctx);
        if (!result.ok) return problem(req,res,503);
        return respond(req,res,200,result);
      }
      // Unknown and unauthorized capability identifiers are indistinguishable.
      if (id !== permitted) return problem(req,res,404);
      const result = await api.request({version:'0.1',operation:'read',capability:id},ctx);
      if (!result.ok) return problem(req,res,404);
      return respond(req,res,200,result);
    } catch {
      if (!res.headersSent) problem(req,res,503);
      else res.destroy();
    }
  });
  // No upgrades, tunnels, wildcard binds or persistent connections.
  server.on('upgrade',(_req,socket)=>socket.destroy());
  server.on('connect',(_req,socket)=>socket.destroy());
  server.on('checkContinue',(req,res)=>problem(req,res,400));
  server.on('checkExpectation',(req,res)=>problem(req,res,400));
  server.maxConnections = 16;
  server.maxRequestsPerSocket = 1;
  server.setTimeout(3000,socket=>socket.destroy());
  await new Promise((resolve,reject)=>{
    server.once('error',reject);
    server.listen({host:'127.0.0.1',port:0,exclusive:true},()=>{
      server.off('error',reject); resolve();
    });
  });
  return Object.freeze({
    origin:'http://127.0.0.1:'+server.address().port,
    close:()=>new Promise((resolve,reject)=>{
      server.close(err=>err?reject(err):resolve()); server.closeAllConnections();
    }),
  });
}
