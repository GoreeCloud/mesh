import https from 'node:https';
import { X509Certificate } from 'node:crypto';

const capability = 'fixture.alpha.status.read';
const prefix = '/nexus/0.3/capabilities';
const owner = 'fixture-alpha';
// Trusted fixture provider must return an inert, exact-shape record. No getters,
// inherited fields, extra authority fields, async results or type coercion.
const enrollmentKeys = ['issuer','subject','owner','fingerprint'];
const grantKeys = [...enrollmentKeys,'audience','capability','effect','revoked','notBefore','expires'];
function record(value, keys) {
  if (value === null || typeof value !== 'object' ||
      ![Object.prototype, null].includes(Object.getPrototypeOf(value))) throw new TypeError('invalid record');
  const descriptors = Object.getOwnPropertyDescriptors(value);
  const names = Reflect.ownKeys(descriptors);
  if (names.length !== keys.length || names.some(name => !keys.includes(name))) throw new TypeError('invalid fields');
  const result = Object.create(null);
  for (const name of keys) {
    const d = descriptors[name];
    if (!d || !d.enumerable || !Object.hasOwn(d, 'value')) throw new TypeError('invalid field');
    result[name] = d.value;
  }
  return Object.freeze(result);
}
const identifier = value => typeof value === 'string' && /^[a-z][a-z0-9-]{0,63}$/.test(value) && !/[^a-z0-9-]/.test(value);
function validBinding(value) {
  return identifier(value.issuer) && identifier(value.subject) && identifier(value.owner) &&
    typeof value.fingerprint === 'string' && value.fingerprint.length === 95 && /^(?:[0-9A-F]{2}:){31}[0-9A-F]{2}$/.test(value.fingerprint);
}
function validGrant(value) {
  return validBinding(value) && identifier(value.audience) &&
    typeof value.capability === 'string' && value.capability.length <= 100 && !/[^a-z0-9.-]/.test(value.capability) &&
    /^[a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*){2,}$/.test(value.capability) &&
    value.capability.split('.').every(part => !part.endsWith('-')) &&
    ['read','write'].includes(value.effect) && typeof value.revoked === 'boolean' &&
    Number.isSafeInteger(value.notBefore) && Number.isSafeInteger(value.expires) &&
    value.notBefore >= 0 && value.expires > value.notBefore;
}
export const fingerprint = cert => new X509Certificate(cert).fingerprint256;
export function checkedGrant(value) {
  const grant=record(value,grantKeys);
  if(!validGrant(grant))throw new TypeError("invalid grant");
  return grant;
}
export function checkedEnrollment(enrollment) {
  const binding = record(enrollment, enrollmentKeys);
  if (!validBinding(binding) || binding.owner !== owner) throw new TypeError('invalid enrollment');
  return binding;
}
export function createReadFixture({ key, cert, ca, enrollment, currentGrant, currentAccess, currentAccessAsync, now = Date.now }) {
  if(currentAccessAsync!==undefined&&(typeof currentAccessAsync!=='function'||currentAccess!==undefined||enrollment!==undefined||currentGrant!==undefined))throw new TypeError('ambiguous async authority');
  if (currentAccess !== undefined && (typeof currentAccess !== 'function' || enrollment !== undefined || currentGrant !== undefined)) throw new TypeError('ambiguous authority');
  const fixedBinding = currentAccess === undefined && currentAccessAsync === undefined ? checkedEnrollment(enrollment) : null;
  if (currentAccess === undefined && currentAccessAsync === undefined && typeof currentGrant !== 'function') throw new TypeError('missing grant provider');
  const descriptor = { id: capability, operation: 'read', effect: 'read-only' };
  const server = https.createServer({
    key, cert, ca, requestCert: true, rejectUnauthorized: true,
    minVersion: 'TLSv1.3', maxVersion: 'TLSv1.3', maxHeaderSize: 4096, handshakeTimeout: 3000,
  }, async (req, res) => {
    const reply = (status, data) => {
      if(res.destroyed||res.writableEnded)return;
      res.writeHead(status, {'content-type': 'application/json', 'cache-control': 'no-store', connection: 'close'});
      res.end(JSON.stringify(data));
    };
    const denied = () => reply(404, {title:'Not found', status:404});
    const unavailable = () => reply(503, {title:'Unavailable', status:503});
    const hosts = req.rawHeaders.filter((_, index) => index % 2 === 0).filter(name => name.toLowerCase() === 'host');
    if (hosts.length !== 1 || req.method !== 'GET' || req.headers.host !== '127.0.0.1:' + server.address().port ||
        req.headers.authorization !== undefined || Object.keys(req.headers).some(name => name.startsWith('x-forwarded-')) || req.headers['x-actor'] !== undefined ||
        req.headers.forwarded !== undefined || req.headers['transfer-encoding'] !== undefined ||
        req.headers['content-length'] !== undefined) return denied();
    if (req.url !== prefix && req.url !== prefix + '/' + capability) return denied();
    const peer = req.socket.getPeerCertificate();
    let binding, grant, time;
    try {
      let access;
      if(currentAccessAsync!==undefined){
        const controller=new AbortController();
        const closed=()=>controller.abort();
        res.once('close',closed);
        try{access=record(await currentAccessAsync({signal:controller.signal}),['enrollment','grant','checkedAt']);}
        finally{res.removeListener('close',closed);}
      }else access=currentAccess===undefined?{enrollment:fixedBinding,grant:currentGrant()}:record(currentAccess(),['enrollment','grant','checkedAt']);
      binding = checkedEnrollment(access.enrollment);
      const value = access.grant;
      grant = value === null ? null : record(value, grantKeys);
      if (grant !== null && !validGrant(grant)) return unavailable();
      time = currentAccess === undefined && currentAccessAsync === undefined ? now() : access.checkedAt;
      if (!Number.isSafeInteger(time) || time < 0) return unavailable();
    } catch { return unavailable(); }
    const enrolled = req.socket.authorized && peer.fingerprint256 === binding.fingerprint;
    const allowed = enrolled && grant !== null &&
      grant.issuer === binding.issuer && grant.subject === binding.subject &&
      grant.fingerprint === binding.fingerprint && grant.owner === owner &&
      grant.audience === owner && grant.capability === capability && grant.effect === 'read' &&
      grant.revoked === false && Number.isSafeInteger(grant.notBefore) &&
      Number.isSafeInteger(grant.expires) && Number.isSafeInteger(time) &&
      grant.notBefore <= time && time < grant.expires;
    if (req.url === prefix) return reply(200, {ok:true,version:'0.3',capabilities:allowed ? [descriptor] : []});
    if (!allowed) return denied();
    return reply(200, {ok:true,version:'0.3',data:{status:'synthetic-ready'}});
  });
  server.on('upgrade', (_req, socket) => socket.destroy());
  server.on('connect', (_req, socket) => socket.destroy());
  server.maxConnections = 16;
  server.maxRequestsPerSocket = 1;
  server.requestTimeout = 3000;
  server.headersTimeout = 3000;
  server.keepAliveTimeout = 1;
  server.setTimeout(3000, socket => socket.destroy());
  return server;
}
