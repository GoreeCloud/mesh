import https from 'node:https';
import { X509Certificate } from 'node:crypto';

const capability = 'fixture.alpha.status.read';
const prefix = '/nexus/0.3/capabilities';
const owner = 'fixture-alpha';
export const fingerprint = cert => new X509Certificate(cert).fingerprint256;
export function createReadFixture({ key, cert, ca, enrollment, currentGrant, now = Date.now }) {
  const binding = Object.freeze({ ...enrollment });
  const descriptor = { id: capability, operation: 'read', effect: 'read-only' };
  const server = https.createServer({
    key, cert, ca, requestCert: true, rejectUnauthorized: true,
    minVersion: 'TLSv1.3', maxVersion: 'TLSv1.3', maxHeaderSize: 4096, handshakeTimeout: 3000,
  }, (req, res) => {
    const reply = (status, data) => {
      res.writeHead(status, {'content-type': 'application/json', 'cache-control': 'no-store', connection: 'close'});
      res.end(JSON.stringify(data));
    };
    const denied = () => reply(404, {title:'Not found', status:404});
    const unavailable = () => reply(503, {title:'Unavailable', status:503});
    if (req.method !== 'GET' || req.headers.host !== '127.0.0.1:' + server.address().port ||
        req.headers.authorization !== undefined || Object.keys(req.headers).some(name => name.startsWith('x-forwarded-')) || req.headers['x-actor'] !== undefined ||
        req.headers.forwarded !== undefined || req.headers['transfer-encoding'] !== undefined ||
        req.headers['content-length'] !== undefined) return denied();
    if (req.url !== prefix && req.url !== prefix + '/' + capability) return denied();
    const peer = req.socket.getPeerCertificate();
    const enrolled = req.socket.authorized && peer.fingerprint256 === binding.fingerprint &&
      binding.owner === owner;
    let grant;
    try { grant = currentGrant(); } catch { return unavailable(); }
    if (grant === undefined) return unavailable();
    const time = now();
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
  server.maxConnections = 16;
  server.maxRequestsPerSocket = 1;
  server.requestTimeout = 3000;
  server.headersTimeout = 3000;
  server.keepAliveTimeout = 1;
  server.setTimeout(3000, socket => socket.destroy());
  return server;
}
