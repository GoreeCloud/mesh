# Remote Desktop Commander service CLI (VPS Mesh)

This opt-in, local operator tool is a temporary adapter maintained in **GoreeCloud/mesh**. It does not claim deployed GoreeCloud Mesh infrastructure, persistent agents, working production backups, or general cross-product authorization. Source: `tools/remote-service-cli/gc-services.py`. Python standard library only; no new listeners, cron jobs, daemon or Docker changes.

## Install (authorized VPS user only)
Copy the reviewed Python script to `~/.local/bin/gc-services` and set owner-only mode 0700. Run via Desktop Commander on device `goreecloud-vps-mesh`, or in an interactive SSH terminal. Only the authorized VPS operator and its existing Docker group should run administrative commands; Docker group has effectively root-equivalent powers.

## Commands

```sh
gc-services list
gc-services doctor
gc-services container list
gc-services container status goreecloud-temp-unbound
gc-services container logs goreecloud-temp-adguard --lines 50 --output ./adguard-private.log
gc-services caddy routes
gc-services caddy validate
gc-services login vikunja
gc-services login plane
gc-services login adguard
gc-services login stirling
gc-services auth-check vikunja
gc-services auth-check plane
gc-services auth-check adguard
gc-services auth-check stirling
gc-services api vikunja GET /api/v1/projects --output ./vikunja-private.json
gc-services api plane GET /api/v1/workspaces/WORKSPACE_SLUG/projects/ --output ./plane-projects.json
gc-services api adguard GET /control/status --output ./adguard-status.json
gc-services api vikunja POST /api/v1/projects --data-file ./project.json --dry-run
# Only after independently confirmed permissions and recovery:
gc-services api adguard POST /control/filtering/refresh --confirm-write
gc-services api vikunja POST /api/v1/projects --data-file ./project.json --confirm-write
gc-services api stirling GET /api/v1/info/uptime
stirling-pdf compress input.pdf compressed.pdf
gc-services caddy reload --confirm-write
gc-services logout vikunja
```

**Warning:** Mutating API calls and Caddy reloads can alter live state. Verify target, backup/recovery, permission scope, API request schema and expected impact *before invoking* any example write. The examples are usage patterns, not tests or pre-authorized changes. Plane endpoint paths are version-dependent. For Stirling upload/multipart use its previously installed `stirling-pdf` wrapper.

The separately installed `stirling-pdf api` command is now **private by default**: a fixed-origin API GET prints only status, not response contents. Use `--show-data` only for explicitly authorized private terminal display, or `--output ./private.json` for an owner-only non-overwriting response file. Any POST/PUT/PATCH/DELETE requires `--confirm-write` after checking scope and reversibility; a confirmation flag is not a bypass of service permissions or chat authorization. Both CLI tools keep tokens in owner-only files and do not pass token values as process arguments.

## Authentication and data policy

Vikunja API tokens use `Authorization: Bearer`; Plane keys use `X-API-Key`; AdGuard uses HTTP Basic **over loopback only**. Enter secrets only through private TTY prompts after creating scoped credentials in the service. Successful login checks an authenticated endpoint before storing. Files live at `~/.config/goreecloud/service-cli/<service>.json` (0700 dir/0600 file), never in repository, process args, logs or ChatGPT conversation. Stirling retains its separate private credential/header.

All requests target hard-coded HTTPS GoreeCloud origins or the host's AdGuard loopback port. Redirects and environment proxies are refused to prevent credential forwarding. Write methods require `--confirm-write`. API replies can contain private user data: their bodies are suppressed by default. Use explicit `--show-data` only for intended terminal display; `--output` securely creates a non-overwriting 0600 output file. Data files must contain JSON and never be committed. For destructive operations require a service-specific, tested rollback. The caller's user/API role and Docker access still determine real authority.

Caddy `routes` intentionally shows only site-block names, not passwords or complete configuration. `validate` is read-only. `reload` validates first and writes a private **candidate** snapshot, but **does not guarantee a valid restore** or production acceptance. This wrapper cannot fix rollback if the Caddyfile has already been overwritten. Protect the mounted config and encrypted backups separately.

## Full operational specification

Read [VPS Service CLI Through Remote Desktop Commander](../../docs/REMOTE_DESKTOP_COMMANDER_SERVICE_CLI.md) for the runtime matrix, interim Plane/Vikunja ownership, private credential lifecycle, data handling, API v1/v2 version differences, verification evidence, production safety gates and follow-up priorities.

The source-controlled `stirling-pdf.py` is the exact temporary wrapper installed on VPS Mesh; its separate owner-private token file is never stored in GitHub. The companion `test_cli.py`, `test_api_transport.py`, and `test_stirling_cli.py` tests cover URL scoping, guarded writes and an isolated loopback fixture with synthetic bearer/API-key/Basic authentication and secure output; **no real production record writes** are exercised by these tests. Run with `python3 -m unittest discover -v -s tools/remote-service-cli -p 'test*.py'`.

## Extension and acceptance

Additional services need explicitly reviewed, fixed-origin adapters and least-privilege service identities; do not accept arbitrary untrusted URLs, request-supplied authorization headers, or unchecked redirects. Before promoting a connector, run simulated API tests, service-specific authenticated reads/writes using disposable records, role-denial checks, backup/restore drills where relevant, and full monitoring. Verify production traffic separately; no live records are modified by the initial smoke test.

## Scoped reads — v0.3.9 (development qualification)

The installed owner-local CLI now provides dedicated read-only adapters. Generic API paths and mutations are refused for Authentik, Radicale and ntfy. Each requires separate private TTY credential enrollment; do not reuse administrator tokens or expose credentials to agents. Only the authorized local user should run the following commands.

```sh
gc-services login authentik
gc-services auth-check authentik
gc-services login radicale
gc-services auth-check radicale
gc-services scoped-read radicale collections
gc-services login ntfy
gc-services auth-check ntfy
gc-services scoped-read ntfy latest-summary
```

Authentik requires an active non-superuser service account and validates only the fixed self endpoint. Radicale validates the authenticated principal and summarizes direct calendar/addressbook collections without names or event/contact contents. ntfy is restricted to one enrolled private topic, checks anonymous denial, and polls only the latest cached message, returning availability without its content. All three use fixed HTTPS origins, no redirects, no inherited proxy, bounded responses and private credentials. These adapters passed synthetic tests; live authentication has not been qualified because scoped credentials are not enrolled. No actual service account or topic was created, no notification sent, no contacts/events changed, no vault access added. Read-only status diagnostics are distinct from API/MCP application access.

The 0.3.8 and 0.3.9 source reconciliation preserves the existing OpenCloud guarded WebDAV operations, Kopia repository checks and Mesh-protected SearXNG search CLI. Read the canonical operator documentation for runtime configuration and recovery; do not expose the owner-local CLI as a shared or public MCP service. Existing independent source-owned CI gates remain mandatory.

## Laptop SearXNG private-route client (0.1.0)

`gc-searxng.py` is a read-only laptop companion to the VPS CLI, for an existing authorized NetBird connection only. Install reviewed source as `~/.local/bin/gc-searxng` with owner-only mode 0700. Requires Python 3, curl 8.5 or newer and Linux iproute2. The operator must independently verify the target VPS Mesh address; the CLI requires the GoreeCloud Mesh range and a route through wt0. Example (replace MESH_IPV4 with the verified peer, and paths with private local files):

```sh
gc-searxng --mesh-address MESH_IPV4 --query-file /private/owner/query.txt --output /private/owner/results.json --confirm-upstream
```

Fixed HTTPS hostname and normal TLS certificate verification, no proxy, redirect, curl user configuration or forwarded-header spoofing. Query read from owner-only 0600 UTF-8 file and passed via stdin, bounded 2 MiB response in a private directory; never overwrite. Explicit upstream consent required. Four offline tests and one live private-route search passed on the authorized laptop; public hostname resolution still leads to expected HTTP 403. No DNS or access policy change, no public search authentication, no shared MCP connector. The explicit address is not persisted in source. Do not treat this as general public access or a Stable release.


## Bounded OpenCloud snapshot candidate (0.3.11-dev)

The existing 0.3.10 source is preserved at PR #113 head f41ff902925733e2535cc65ab8e799f2653e4458, matching the installed helper blob 4ed12b8f4d3056abe5937fc9db09dcfb555c862d. The new development candidate adds optional `transfer opencloud snapshot --max-bytes N` (1–2097152 bytes). It bounds the actual DAV read to N+1 bytes (sentinel for oversize) and the personal-space metadata read to 1 MiB+1. Oversize refuses before writing an output file. Other routes reject the flag before credential access. Without the flag, the legacy 32 MiB cap is unchanged. Existing TLS, no-proxy/redirect, path, identity, exclusive private output and credential semantics remain; this is not a streaming or OS/network isolation guarantee. HTTP/TLS internals can buffer independently. No live credentials or endpoints in the new tests. Do not replace the current 0.3.10 installation or change UCLI's exact version/hash pin; consumer changes and deployment require separate qualification. No live Mesh capability, production authorization or independent review implied.

Bounded mode also rejects oversized declared lengths, incomplete declared-length bodies, duplicate/ambiguous framing and unsupported transfer encodings; HTTP parser errors are sanitized. A disposable real loopback HTTP test exercises exact-size, declared oversize, truncated and undeclared oversize bodies. This does not prove live server or TLS behavior; default callers retain the legacy cap.
