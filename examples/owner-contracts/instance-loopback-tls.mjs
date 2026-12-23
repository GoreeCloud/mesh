// Development-only real TLS socket fixture, not a general-purpose transport.
// No DNS, external destinations, user credentials, arbitrary paths or proxies.
import { connect, checkServerIdentity } from 'node:tls';
import { Agent, request } from 'node:https';
import { X509Certificate } from 'node:crypto';
import { createInstanceRouteBinding } from './instance-route-binding.mjs';

const denied = reason => Object.freeze({ ok: false, reason });
const unavailable = () => denied('fixture_unavailable');

// certificate is an explicitly trusted disposable fixture leaf, never loaded
// from an untrusted request or from ambient trust settings.
export function createInstanceLoopbackTLS(configuration, certificate) {
  const binding = createInstanceRouteBinding(configuration);
  if (typeof certificate !== 'string' || certificate.length > 8192) {
    throw new TypeError('invalid fixture certificate');
  }
  const leaf = new X509Certificate(certificate);
  const pin = leaf.fingerprint256;
  const ca = leaf.toString();
  let busy = false;
  return async function probe(intent, signal) {
    const plan = binding.plan(intent);
    if (!plan.allowed || !(signal instanceof AbortSignal) || signal.aborted) {
      return denied('fixture_route_denied');
    }
    const dest = plan.destination;
    // A compile-time test namespace: never resolve these names or use them
    // as network destinations. Only the enrolled ephemeral loopback port.
    const match = /^https:\/\/(fixture-[ab])\.example:([0-9]+)$/.exec(dest.origin);
    if (!match || dest.instanceId !== match[1] || dest.credentialRef !== match[1] + '-ref' ||
        Number(match[2]) < 1024 || Number(match[2]) > 65535 || dest.redirect !== 'error') {
      return denied('fixture_route_denied');
    }
    const host = match[1] + '.example';
    const port = Number(match[2]);
    if (!leaf.checkHost(host, { wildcards: false, subject: 'never' }) || busy) return unavailable();
    busy = true;
    try {
      return await new Promise(resolve => {
        let socket, req, agent, timer, settled = false;
        const finish = result => {
          if (settled) return;
          settled = true;
          clearTimeout(timer);
          signal.removeEventListener('abort', abort);
          req?.destroy();
          agent?.destroy();
          socket?.destroy();
          resolve(result);
        };
        const abort = () => finish(unavailable());
        signal.addEventListener('abort', abort, { once: true });
        timer = setTimeout(abort, 2000);
        try {
          socket = connect({
            host: '127.0.0.1', port, family: 4, servername: host,
            ca, rejectUnauthorized: true, minVersion: 'TLSv1.2',
            checkServerIdentity: (_name, cert) => checkServerIdentity(host, cert),
          });
          socket.on('error', abort);
          socket.once('close', abort);
          socket.once('secureConnect', () => {
            if (settled || signal.aborted || !socket.authorized ||
                socket.remoteAddress !== '127.0.0.1' || socket.remotePort !== port ||
                socket.getPeerCertificate().fingerprint256 !== pin) return abort();
            // Only AFTER handshake, hostname, exact leaf and peer checks.
            // This agent can return only this already authenticated socket.
            agent = new Agent({ keepAlive: false, maxSockets: 1, maxCachedSessions: 0 });
            let used = false;
            agent.createConnection = () => {
              if (used || settled || socket.destroyed) throw new Error('fixture socket unavailable');
              used = true;
              return socket;
            };
            try {
              req = request({
                hostname: host, port, method: 'GET', path: '/healthz', agent,
                maxHeaderSize: 2048, signal,
                headers: { Connection: 'close', Accept: 'application/json',
                  'X-Mesh-Fixture': dest.credentialRef },
              }, res => {
                // No redirect following, no returned body or headers.
                if (res.statusCode !== 200) return abort();
                let bytes = 0;
                res.on('data', chunk => { bytes += chunk.length; if (bytes > 256) abort(); });
                res.on('aborted', abort);
                res.on('error', abort);
                res.on('end', () => {
                  if (res.complete && !signal.aborted && bytes <= 256) {
                    finish(Object.freeze({ ok: true, reason: 'fixture_peer_and_response_verified' }));
                  } else abort();
                });
              });
              req.on('error', abort);
              req.end();
            } catch { abort(); }
          });
          if (signal.aborted) abort();
        } catch { abort(); }
      });
    } finally { busy = false; }
  };
}
