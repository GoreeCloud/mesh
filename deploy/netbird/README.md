# Fresh NetBird VPN on VPS Mesh

**Implementation:** entirely new self-hosted NetBird Docker installation with an existing Caddy reverse proxy, a new embedded identity provider, fresh keys, a fresh empty management database, and a separate VPS peer to be enrolled after initial administrator login. No prior NetBird identities, groups, policies, peers, setup keys or databases are imported.

**Source owner:** GoreeCloud/mesh. **Runtime owner:** authorized VPS Mesh operator. This directory contains only reproducible non-secret source and documentation; do not commit real deployment configs, databases, certificates, recovery data or passwords.

## Fresh-install authentication compatibility

**Fixed November 20, 2026:** NetBird's combined server requires `server.auth.owner.password` to be a **bcrypt hash**. Supplying a plaintext password causes an OAuth login HTTP 500 with the upstream error "hashedSecret too short to be a bcrypted password", even while the public dashboard and OIDC metadata return HTTP 200. The source bootstrap now hashes a freshly generated owner password using pinned `bcrypt==4.2.0`, stores only the bcrypt hash in `config.yaml`, and writes the human-entered plaintext password **solely** to an owner-only `credentials/initial-admin-password` file. A test exercises the generated hash, compares it to the private password, and ensures neither application config nor logs expose plaintext. The deployed fresh server's bcrypt hash was corrected with NetBird's own `admin user change-password --password-file -` command; fresh management store remains empty (0 accounts/peers) until first login. OIDC and instance API health returned HTTP 200 after a server restart. Interactive login success is not yet established without a user sign-in.

To reproduce a fresh bootstrap in a private Python virtual environment, install the pinned dependency first:

```sh
python3 -m venv .venv-netbird-bootstrap
. .venv-netbird-bootstrap/bin/activate
python3 -m pip install -r /path/to/repo/deploy/netbird/requirements-bootstrap.txt
```

Do not embed a plaintext password in config, invoke a password-changing CLI with `--password` on argv, or upload a password-bearing file to GitHub. The existing private password-file repair method is for an operator explicitly recovering an incorrectly seeded **fresh** local IdP; do not recreate or restore historic databases.

## Live state — 2026-11-20 (America/Chicago)

| Area | Actual observation |
| --- | --- |
| NetBird combined server / dashboard | Running in Docker from immutable image digests, using an independently generated fresh config/data directory |
| Previous restored runtime | Containers stopped and removed; restored **deployment directory deleted** after validating mounts of the fresh deployment |
| Management store | New SQLite store passed integrity check; **0 management accounts, 0 management users, 0 peers, 0 groups, 0 policies, 0 setup keys** at pre-login checkpoint |
| Embedded local identity | A newly generated private bootstrap owner password was initially seeded as plaintext (triggering HTTP 500 login); corrected to validated bcrypt via NetBird's supported CLI and fixed in bootstrap source. **The owner subsequently completed first login; the newly initialized account is operational.** |
| NetBird dashboard, public TLS / OAuth2 discovery | HTTP 200 at `https://netbird.goreecloud.com`; existing Caddy TLS and upstream routes reused |
| STUN UDP/3478 | Verified responding during earlier control-plane tests; **revalidated by live P2P peer connection from the laptop** |
| Existing application sites | Vikunja, Plane, Stirling PDF HTTP 200 after NetBird cutover |
| AdGuard via existing Caddy | Caddy internal TLS + `remote_ip 100.64.0.0/10` matcher; forced public-IP request was denied with HTTP 404, verified against Caddy local public root |
| VPS NetBird peer / laptop peer | **Both enrolled and P2P tested** on the new network. Both devices reported 1/1 connected; laptop reached AdGuard's login page via the VPN overlay address with verified private TLS |
| NetBird private DNS | **Verified live**: an admin-device-only private zone and A record were created through authenticated NetBird API; the laptop resolves the private hostname over `wt0` and reaches AdGuard HTTPS without an IP override |
| Historical migration archive | Separate old historical files exist under a migration archive **outside the running deployment**. They were not imported or mounted. Destructive removal of that pre-existing archival material is a separate retention decision |

**Transport and private DNS confirmed:** laptop NetBird P2P to VPS AdGuard login page, normal DNS resolution, HTTP 200 with private TLS verified via the public CA certificate file. Actual AdGuard account login and Firefox certificate trust are not yet verified.

## Reproduce a clean install

Run on an authorized host, in a directory that does **not** exist. Identify the *current* private Docker IP of your existing Caddy container; reject stale addresses. The script fails closed rather than reusing an existing folder.

```sh
python3 bootstrap-fresh.py \
  --directory "$HOME/goreecloud-netbird-fresh" \
  --domain netbird.goreecloud.com \
  --owner-email '<ADMIN_EMAIL>' \
  --trusted-proxy-ip '<VERIFIED_CADDY_DOCKER_IP>'
cd "$HOME/goreecloud-netbird-fresh"

# Copy reviewed source-owned Compose templates; no restored database is needed.
cp /path/to/repo/deploy/netbird/docker-compose.yml .
docker compose config --quiet
docker compose up -d --no-build
```

The helper generates **new** 256-bit database encryption material, relay authentication material, and a strong owner password with Python's cryptographic random generator, then bcrypt-hashes that password before writing it to the server configuration. It creates an empty `data/` directory. Secret files are mode `0600`, directories `0700`. It prints no passwords/tokens. This script is **not** needed to replay the already-running deployment. Docker Compose is pinned by immutable digest. Restart with the existing preserved *new* store; do not regenerate keys after adoption or accidentally start a second concurrent SQLite server.

### First login without restored credentials

The bootstrap email is specified by the owner (the active installation uses the verified administrative email). The freshly generated password lives **only in the private VPS runtime**:

```sh
# Run on your authorized laptop using your correct SSH private key:
ssh -i ~/.ssh/<VERIFIED_LAPTOP_SSH_KEY> -o IdentitiesOnly=yes \
  '<VPS_USER>@<VPS_HOST>' \
  'cat "$HOME/goreecloud-netbird-fresh/credentials/initial-admin-password"'
```

Enter the generated password into [the new NetBird dashboard](https://netbird.goreecloud.com). This is intentionally not a public setup wizard with an unauthenticated owner-claim window. The first sign-in must be verified before making claims about new management accounts. On first successful sign-in, configure MFA if supported, rotate the initial password, verify the current owner and its permissions, and verify login and password rotation before retiring the private bootstrap password file or removing the temporary owner bootstrap stanza; the configuration now contains a bcrypt hash, **not plaintext**. Do not revoke/remove initial access prematurely. The file under `credentials/` also requires secure retirement/rotation. Never put passwords, PATs, setup keys or private IDs in a GitHub PR, ChatGPT or unredacted log.

### Enroll an entirely NEW VPS peer

The `docker-compose.peer.yml` template uses a new, empty `client-state/` and mounts a private, hidden-input one-off setup key file. It never imports old peer WireGuard identities. Do not run it until the new owner has signed in and created an authorized one-off setup key in the new dashboard:

```sh
cd "$HOME/goreecloud-netbird-fresh"
./enroll-vps-peer.sh
docker exec goreecloud-netbird-client netbird status
ip -br addr
```

The helper requires a private interactive TTY. **Post-enrollment hardening completed:** recreated only the peer container using persisted state, with no setup-key mount or bootstrap environment variable. The one-time key file was deleted locally. The key still needs server-side revocation through the NetBird dashboard. A private 0600 Compose rollback snapshot is retained. The source now has `docker-compose.peer.enrolled.yml` for durable restarts. Do not embed a key in Compose, environment logs, or argv. The host-network peer requires restricted Docker/admin privileges and changes the network namespace; review firewall, inbound rules, and NetBird policy before starting.

### Connect laptops and configure the private AdGuard hostname

An existing laptop NetBird client must be **enrolled in the new network**. Old setup keys and sessions are not valid for this new installation. On the laptop, create/select a separate new profile when appropriate, sign into this control plane, and verify its new address/peers. The user must complete first owner sign-in; do not authenticate an unspecified account automatically.

Then create appropriate admin-device and server peer groups, and a *narrow* NetBird policy allowing only authorized administrators to connect to the **newly enrolled VPS peer** on TCP 443. Do not retain an open default all-to-all policy merely for ease of testing.

Once the VPS peer's real overlay address is known, add the custom NetBird DNS zone `adguard.goreecloud.com` and an apex A record pointing to that verified address; assign DNS only to the approved admin-device groups. Do not publish an A record in public Porkbun DNS to the VPS public IP. This avoids exposing the AdGuard admin UI. Validate client DNS responses, NetBird peers, TCP/443, and actual AdGuard HTTPS login.

Caddy currently uses `tls internal` for AdGuard. The **public CA certificate only** can be copied from Caddy to an authorized client for a scoped `curl --cacert` test. No CA root should be trusted globally without an explicit browser/OS security decision.

## Verified status and recovery

```sh
cd "$HOME/goreecloud-netbird-fresh"
docker compose ps
docker compose config --quiet
docker exec goreecloud-temp-caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
curl -fsS https://netbird.goreecloud.com/oauth2/.well-known/openid-configuration -o /dev/null
curl -fsS https://netbird.goreecloud.com/api/instance -o /dev/null
docker ps --format '{{.Names}}'
```

The deployed Caddy routes are **still** the NetBird public management domain and the separately protected VPN-only AdGuard domain. There are independently retained Caddy rollback snapshots under the new working directory `caddy-recovery/`, but restoring these blindly could remove intervening changes. A usable application backup requires fresh server data/secret preservation and an independent restore rehearsal; neither should import the retired historical NetBird dataset.

## Verified private AdGuard transport and outstanding policy/DNS work

The authorized laptop and VPS were both enrolled into the **new** NetBird account. The laptop reports a direct P2P connection, both peers show `1/1 Connected`, and two-way ICMP succeeds. A laptop HTTPS request to `adguard.goreecloud.com` routed explicitly to the VPS's newly assigned overlay IP using `curl --resolve` and the Caddy private CA root returned **HTTP 200, TLS verification result 0**. The identical hostname forced through the VPS public address returned **HTTP 404**, preserving the Caddy access restriction. This is proof of transport and the login-page response, not proof of an AdGuard account login.

**Private DNS was subsequently configured and independently verified from the laptop.** The `gc-netbird` management CLI now has an owner-privately enrolled and verified NetBird PAT; authenticated API reads and scoped additive writes have been validated. Three private, owner-only proposal JSON files on VPS Mesh have passed offline dry-runs: a new admin-device group with the authorized laptop peer, a custom zone `adguard.goreecloud.com` restricted to that group, and its apex A record pointing at the freshly verified VPS overlay IP. Their current identifiers are private runtime details; an administrator-device group, scoped private DNS zone, A record and additive TCP/443 policy were created successfully, with authenticated API readback. No existing group/policy was deleted or replaced. The approved process created the administrator-device group, used its verified ID in a new private DNS zone, then created the A record for the newly verified VPS overlay IP. The laptop resolved `adguard.goreecloud.com` using NetBird's managed DNS resolver; the public DNS provider was not modified. Verify hostname resolution and browser certificate trust on the laptop before declaring full user acceptance. Do not add a public Porkbun A record for AdGuard.

The fresh `Default` All-to-All policy has now been **disabled by explicit operator authorization**. Only the unidirectional administrator-to-VPS TCP/443 policy remains enabled. Post-change tests confirmed private AdGuard HTTPS still works, while ICMP no longer succeeds between peers. Restrict the final access policy to approved administrator peers; the Caddy `100.64.0.0/10` source matcher alone is not an admin-only authorization policy.

The peer's persistent identity survived recreation without the setup key environment or mount. The local one-time setup key file was deleted after validation, and `docker-compose.peer.enrolled.yml` in the repository is the correct subsequent-runtime template. The owner still must revoke the one-off setup key in the NetBird dashboard. Preserve the client-state directory during future upgrades.

**Reliability note:** Intermittent NetBird Signal/Management gRPC stream disconnects were observed behind Caddy 2.11 even while P2P was healthy. A documented global `read_body_idle -1s` workaround was not deployed because it would disable slow-client protection across unrelated GoreeCloud sites. On 2026-11-29, a narrower route-scoped override (`timeouts @grpc { read_timeout 24h; write_timeout 24h }`) was applied only to the NetBird gRPC matcher in the existing `goreecloud-temp-caddy` configuration and the Caddy container alone was recreated. Caddy syntax validation passed; the public Management `GetServerKey` gRPC endpoint returned HTTP 200 with valid TLS; Vikunja, Plane, and Stirling-PDF health checks remained HTTP 200. The laptop Management connection is still not restored, so this is a scoped mitigation—not a completed reliability acceptance test. Continue investigating the laptop's local NetBird daemon/profile; do not broaden the timeout globally without separate risk assessment.


### Verified authenticated REST and private DNS acceptance

With an owner-generated NetBird PAT stored exclusively in the authorized VPS user's private CLI credential store, `gc-netbird auth-check` passed. The CLI then created a narrowly scoped admin-device group containing only the authorized laptop peer, a custom private DNS zone `adguard.goreecloud.com` distributed **only** to that group, and a matching A record for the verified new VPS NetBird address. All were read back through the authenticated NetBird API, with no setup keys or secrets displayed.

An additional **enabled**, **unidirectional**, TCP/443-only allow policy from the new admin-device group to the existing VPS server group was created and read back. The former default `All → All` allow policy was subsequently **disabled by PUT**, preserving the policy for rollback. Only the approved administrator-device → VPS TCP/443 rule remains enabled. Tested successful HTTPS and restricted ICMP after the cutover.

After the DNS change, the authorized laptop's `resolvectl query` returned the VPS overlay address on `wt0`, and `getent ahostsv4` agreed. An ordinary `curl` to `https://adguard.goreecloud.com/login.html` **without `--resolve`** returned HTTP 200, TLS result 0 using the locally held public Caddy CA certificate, with a remote connection to the private VPN IP. The public destination's forced-host probe returned HTTP 404. Both VPN peers remained `1/1 Connected` over direct P2P, and existing Vikunja, Plane, NetBird and Stirling public health checks were unaffected.

**Remaining independent acceptance gates:** revoke the one-time NetBird setup key server-side; decide how Firefox should validate Caddy's internal certificate authority (no global browser trust was granted); complete an actual AdGuard account login; and monitor intermittent Caddy NetBird gRPC streaming disconnects. The broad Default policy was disabled and connectivity/negative-control tests passed, with a dry-run-validated private rollback file retained. The tests do not imply that unrelated public services are restricted by the VPN policy.


## Enforced access-policy cutover — verified November 20, 2026

**User-authorized network change:** NetBird's `Default` policy (All → All; bidirectional; every protocol) was **disabled** via the authenticated `gc-netbird update policies` PUT endpoint. The policy was **not deleted**. The previously created unidirectional `GoreeCloud AdGuard HTTPS - administrator devices to VPS` TCP/443 policy remains enabled, and it is now the **only enabled NetBird access policy**. This does not restrict separately public Caddy domains, NetBird control-plane traffic, or any service outside this VPN peer policy boundary.

**Preparation:** before changing anything, the original Default policy was fetched via authenticated REST into an owner-private JSON snapshot (mode 0600). Exact disabled and re-enable JSON payloads were constructed from the live policy and dry-run validated with `gc-netbird`; narrow-policy source group, target group, protocol, port 443 and unidirectionality were verified against the live API. Rollback was **prepared and dry-run tested, not executed**.

**Live API evidence:** the Default update returned HTTP 200; authenticated GET and LIST both showed `Default.enabled=false` and the scoped policy `enabled=true`. On the laptop, NetBird remained connected (1/1 P2P) and ordinary private-DNS HTTPS to AdGuard returned HTTP 200, TLS verification 0, and the intended private VPN destination. ICMP to the VPS, which succeeded before the change, returned 0/2 replies afterward. VPS → laptop ICMP also returned 0/2. Laptop TCP/22 was unreachable (which also depends on whether an SSH listener exists). NetBird public HTTPS, Vikunja and Plane returned HTTP 200 after the cutover. The control plane and existing Caddy configuration were not changed.

**Emergency rollback, only if explicitly authorized and necessary:** on VPS Mesh, the retained `~/.local/share/goreecloud/netbird-cli/rollback/20261120-default-policy-disable-reenable.json` is an owner-only mode-0600 PUT payload. Use a private terminal / Remote Desktop Commander, verify the original account/policy ID and API health, and run:

```sh
f="$HOME/.local/share/goreecloud/netbird-cli/rollback/20261120-default-policy-disable-reenable.json"
gc-netbird update policies VERIFIED_DEFAULT_POLICY_ID --data-file "$f" --dry-run
# Emergency restore only if explicitly approved, because this re-enables ALL-TO-ALL:
gc-netbird update policies VERIFIED_DEFAULT_POLICY_ID --data-file "$f" --confirm-write --confirm-network-impact
```

The raw GET snapshot and disable payload are stored privately in the same directory; do not commit any private config, PAT, group memberships or unredacted network inventories. Do not substitute this policy change for service-side authentication, host firewall protections, or explicit Firefox certificate validation.

## Security and authority

NetBird is a third-party system; GoreeCloud VPN is a separate first-party future app. Caddy exposure, setup keys, and the embedded IdP fall under GoreeCloud Identity, GoreeShield privacy and Wardveil network controls. Use real facts to promote states: **configured** does not mean **enrolled**, **an HTTP 200** does not mean **authorized peer communication**, and **a private DNS plan** does not mean **DNS works**.

Official resources: [Quickstart](https://docs.netbird.io/selfhosted/selfhosted-quickstart), [Deployment configuration](https://docs.netbird.io/selfhosted/maintenance/configuration-files), [Custom DNS zones](https://docs.netbird.io/manage/dns/custom-zones), [Docker client](https://docs.netbird.io/get-started/install/docker), [External reverse proxy](https://docs.netbird.io/selfhosted/external-reverse-proxy), [Backups](https://docs.netbird.io/selfhosted/maintenance/backup).

Document exact verified CLI command forms in the canonical `GoreeCloud/CLI Commands/Third-Party/` and host environment specifics in `GoreeCloud/CLI Commands/Hosts/` when raw Markdown editing is available. The GitHub copy is the deployed **source and engineering reference**, not a substitute for canonical Google Drive operating records.


## Current live recovery state — November 29, 2026

This dated addendum supersedes earlier live-state snapshots where they conflict. It describes observed runtime state, not an assurance that every peer is connected or every client is protected.

### NetBird peer groups, policies and AdGuard DNS

- The VPS peer `goreecloud-vps-mesh` remains connected at `100.73.60.182`. The existing laptop peer `personal-laptop-ideapad3-01` retains its original peer identity, registered WireGuard key and overlay address `100.73.176.14`, but the control plane currently reports it disconnected and `login_expired=false`. No peer deletion, recreation or setup-key re-enrollment was performed.
- The NetBird user has `goreecloud-adguard-dns-clients` assigned through `auto_groups`; account `groups_propagation_enabled=true`. Future peers enrolled under that same user inherit the group. The VPS is an infrastructure peer and is intentionally excluded.
- The enabled primary nameserver `GoreeCloud AdGuard Home - user devices` is distributed only to `goreecloud-adguard-dns-clients` and targets the VPS overlay listener at `100.73.60.182:5353/udp`.
- Two enabled, unidirectional policies separately permit client-to-VPS UDP/5353 and TCP/5353. The Default All-to-All policy remains disabled. The existing administrator-device-to-VPS TCP/443 policy remains enabled; do not broaden either policy or add the VPS to the AdGuard client group.
- AdGuard Home is running with TCP and UDP 5353 bound only to the VPS overlay address. VPS-side tests pass: `example.com` returns ordinary A records; `doubleclick.net` and `pagead2.googlesyndication.com` return `0.0.0.0` over UDP; `doubleclick.net` returns `0.0.0.0` over TCP. These tests verify the VPS listener, not client DNS distribution.

### Laptop daemon and tunnel diagnosis

- The laptop NetBird systemd service is active and retains `NB_DISABLE_SSH_CONFIG=true`; `NeedDaemonReload=no`. `netbird profile list` succeeds; `netbird service status` reports `Running`, but `netbird status` times out (exit 124). An earlier `ss -xlpn` inspection did not show a listener, but a later repeat shows `/var/run/netbird.sock` in `LISTEN`; direct AF_UNIX connect succeeds, and `ss -xapn` shows two `ESTAB` connections while the status request waits. Both the installed 0.80.0 CLI and staged 0.84.0 CLI status calls time out. The daemon accepts local socket connections but does not complete the status RPC; the earlier no-listener observation was transient/inconclusive. The existing `wt0` WireGuard interface retains its original overlay IPv4/IPv6 addresses and route, but RX/TX packet counters are zero with five TX errors.
- The public NetBird Management instance and OIDC discovery endpoints return HTTP 200 with valid TLS over the laptop's Wi-Fi. Overlay TCP/443 to the VPS fails with `No route to host`. AdGuard UDP DNS on port 5353 fails with `Required key not available`; TCP DNS fails with `No route to host`.
- `resolvectl` shows no DNS scope on `wt0`; the laptop currently uses Quad9 through Wi-Fi, and `doubleclick.net` resolves publicly. Therefore the laptop is **not receiving AdGuard filtering while its tunnel is down**, even though the server-side group, nameserver and policies are configured.
- The VPS Caddy log recorded a cancelled Signal `ConnectStream` request; the NetBird server container emitted no logs during the last 45-minute inspection window. The public Management and OIDC endpoints remain healthy. The local daemon/socket and Signal path remain under investigation; no single root cause has been established.

### Update gate and remaining acceptance

- Laptop package inventory remains NetBird `0.80.0` and UI `0.76.1`. Official v0.84.0 CLI and UI Debian packages were downloaded and both SHA-256 checksums verified against the official release manifests. The package control scripts were inspected, and `apt-get -s install` predicted two upgrades, zero new packages and zero removals. Neither package was installed.
- The v0.84.0 CLI package post-install script uninstalls and reinstalls the NetBird service and regenerates its systemd unit. Preserve `NB_DISABLE_SSH_CONFIG=true` using a persistent systemd drop-in or saved service environment before any approved installation. The remote command policy blocks `sudo`. An unprivileged `systemctl --no-ask-password restart netbird.service` request timed out after 25 seconds; `systemctl list-jobs` showed no pending job and the MainPID/start timestamp remained unchanged, so no restart occurred. The unit has no custom `ExecStop` or `ExecStopPost`. No privileged service repair or package installation was performed.
- The phone has not enrolled. After restoring the laptop, enroll the phone with the same NetBird user to inherit the AdGuard DNS group; set Android Private DNS to Off while using this NetBird profile.
- Do not claim client-side DNS acceptance until a connected client resolves ordinary domains, receives `0.0.0.0` for blocked domains, and appears correctly in AdGuard query logs. Test allowlisting, fail-safe DNS behavior and public DNS recursion separately. Preserve the VPS exclusion and the disabled All-to-All policy.


### Public DNS exposure check — November 29, 2026

- AdGuard Home publishes its DNS port 53 only on host loopback and publishes port 5353 only on the VPS overlay address. Its administrative UI on TCP/3000 is loopback-only.
- The NetBird client container separately owns a DNS proxy on the overlay address at TCP/UDP 53. The VPS reports `Nameservers: 0/0 Available`, as expected because it is excluded from AdGuard DNS distribution. No NetBird peer policy permits client access to port 53; the Default All-to-All policy remains disabled.
- From the laptop on Wi-Fi with its NetBird tunnel down, off-mesh tests to the VPS public address returned connection refused for UDP/TCP 53, UDP/TCP 5353 and TCP/3000, while public HTTPS TCP/443 remained reachable. This is a targeted external exposure test, not a full port scan. No public DNS listener or AdGuard administrative interface was exposed by the tested path.


### Profile ownership migration gate — November 29, 2026

The installed laptop client `0.80.0` does not support `profile list --show-owner`. The official checksum-verified `0.84.0` CLI does; read-only local profile inventory reported the active `goreecloud-fresh-vps` profile and the other profiles as `unowned`. The intended regular laptop owner must be confirmed locally before claiming the profile; do not publish host-specific account identifiers. This is an ownership migration consideration, **not a confirmed cause** of the current local daemon gRPC timeout. The v0.84 CLI reports `netbird service status: Running`, but `netbird status` still times out.

After the daemon/socket is restored and the intended owner is confirmed, claim only the active existing profile for the regular laptop user:

```bash
sudo netbird profile claim goreecloud-fresh-vps --owner uid:<intended-user-uid>
netbird profile list --show-owner
```

After installing the v0.84.0 package (whose post-install script reinstalls the service), preserve the existing SSH protection setting through the supported service environment interface:

```bash
sudo netbird service reconfigure --service-env NB_DISABLE_SSH_CONFIG=true
systemctl show netbird.service -p Environment -p ActiveState -p SubState
```

The reconfigure command temporarily stops the service, updates saved configuration and restarts it if it was running. Run these privileged operations only in an authorized maintenance window. Neither command was executed because the Remote Desktop Commander policy blocks `sudo` and the daemon RPC remains unresponsive. Do not delete/recreate the peer or profile, use a setup key, or claim inactive profiles. See the [NetBird profile ownership documentation](https://docs.netbird.io/client/profile-ownership) for the current access model.


### Private AdGuard administration through SSH — November 29, 2026

AdGuard Home administration remains bound to VPS loopback TCP/3000. An authorized laptop SSH key passed non-interactive authentication; a temporary local forward bound only to laptop loopback and forwarded to VPS loopback TCP/3000. The AdGuard Home root page returned HTTP 200 and the Login page. The tunnel was terminated immediately after verification. A separate off-mesh test to the VPS public address refused TCP/3000.

Use a loopback-only forward from an authorized SSH client; replace the placeholder with the already verified host alias:

```bash
ssh -o BatchMode=yes -o ExitOnForwardFailure=yes -o ConnectTimeout=6 -N -L 127.0.0.1:13000:127.0.0.1:3000 <authorized-vps-ssh-alias>
```

Open `http://127.0.0.1:13000/` locally and terminate the foreground SSH process after use. Never bind the forwarded port to `0.0.0.0` or publish the AdGuard admin UI. This verifies the SSH administrative path only; the laptop NetBird peer remains disconnected, and access from a connected overlay peer remains pending.
