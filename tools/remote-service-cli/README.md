# Remote Desktop Commander service CLI (VPS Ecosystem)

Internal document revision: rev.5. External document version: Not assigned. Last edited: 2027-01-01T23:08:08+00:00.

**Version:** `0.3.23-dev` in this directory. It knows one document store, GoreeCloud Drive.

**Removed services:** Paperless, Vikunja, Docmost and Mitra in 0.3.11, Plane in 0.3.12-dev, OpenCloud in 0.3.18-dev.

This opt-in, local operator tool is a temporary adapter maintained in **GoreeCloud/mesh**. It does not claim deployed GoreeCloud Mesh infrastructure, persistent agents, working production backups, or general cross-product authorization. Source: `tools/remote-service-cli/gc-services.py`. Python standard library only; no new listeners, cron jobs, daemon or Docker changes.

## Install (authorized VPS user only)
Copy the reviewed Python script to `~/.local/bin/gc-services` and set owner-only mode 0700. Run via Desktop Commander on device `goreecloud-vps-ecosystem`, or in an interactive SSH terminal. Only the authorized VPS operator and its existing Docker group should run administrative commands; Docker group has effectively root-equivalent powers.

## Commands

```sh
gc-services list
gc-services doctor
gc-services container list
gc-services container status goreecloud-temp-unbound
gc-services container logs goreecloud-temp-adguard --lines 50 --output ./adguard-private.log
gc-services caddy routes
gc-services caddy validate
gc-services login drive
gc-services login adguard
gc-services auth-check drive
gc-services auth-check adguard
gc-services api adguard GET /control/status --output ./adguard-status.json
gc-services api adguard POST /control/filtering/refresh --dry-run
# Only after independently confirmed permissions and recovery:
gc-services api adguard POST /control/filtering/refresh --confirm-write
gc-services caddy reload --confirm-write
gc-services logout adguard
```

**Warning:** Mutating API calls and Caddy reloads can alter live state. Verify target, backup/recovery, permission scope, API request schema and expected impact *before invoking* any example write. The examples are usage patterns, not tests or pre-authorized changes.

## Authentication and data policy

AdGuard uses HTTP Basic **over loopback only**. Enter secrets only through private TTY prompts after creating scoped credentials in the service. Successful login checks an authenticated endpoint before storing. Files live at `~/.config/goreecloud/service-cli/<service>.json` (0700 dir/0600 file), never in repository, process args, logs or ChatGPT conversation.

All requests target hard-coded HTTPS GoreeCloud origins or the host's AdGuard loopback port. Redirects and environment proxies are refused to prevent credential forwarding. Write methods require `--confirm-write`. API replies can contain private user data: their bodies are suppressed by default. Use explicit `--show-data` only for intended terminal display; `--output` securely creates a non-overwriting 0600 output file. Data files must contain JSON and never be committed. For destructive operations require a service-specific, tested rollback. The caller's user/API role and Docker access still determine real authority.

Caddy `routes` intentionally shows only site-block names, not passwords or complete configuration. `validate` is read-only. `reload` validates first and writes a private **candidate** snapshot, but **does not guarantee a valid restore** or production acceptance. This wrapper cannot fix rollback if the Caddyfile has already been overwritten. Protect the mounted config and encrypted backups separately.

## Included tools and tests

`test_cli.py` and `test_api_transport.py` cover URL scoping, guarded writes, isolated synthetic authentication and secure output. No real production record writes are exercised. Run with `python3 -m unittest discover -v -s tools/remote-service-cli -p 'test*.py'`.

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

The 0.3.8 and 0.3.9 source reconciliation preserves the existing guarded WebDAV operations, Kopia repository checks and Mesh-protected SearXNG search CLI. Read the canonical operator documentation for runtime configuration and recovery; do not expose the owner-local CLI as a shared or public MCP service. Existing independent source-owned CI gates remain mandatory.

## Laptop SearXNG private-route client (0.1.0)

`gc-searxng.py` is a read-only laptop companion to the VPS CLI, for an existing authorized NetBird connection only. Install reviewed source as `~/.local/bin/gc-searxng` with owner-only mode 0700. Requires Python 3, curl 8.5 or newer and Linux iproute2. The operator must independently verify the target VPS Mesh address; the CLI requires the GoreeCloud Mesh range and a route through wt0. Example (replace MESH_IPV4 with the verified peer, and paths with private local files):

```sh
gc-searxng --mesh-address MESH_IPV4 --query-file /private/owner/query.txt --output /private/owner/results.json --confirm-upstream
```

Fixed HTTPS hostname and normal TLS certificate verification, no proxy, redirect, curl user configuration or forwarded-header spoofing. Query read from owner-only 0600 UTF-8 file and passed via stdin, bounded 2 MiB response in a private directory; never overwrite. Explicit upstream consent required. Four offline tests and one live private-route search passed on the authorized laptop; public hostname resolution still leads to expected HTTP 403. No DNS or access policy change, no public search authentication, no shared MCP connector. The explicit address is not persisted in source. Do not treat this as general public access or a Stable release.


## File limit of 64 MiB (0.3.13-dev)

Uploads, replacements, downloads and snapshots accept files up to 64 MiB, up from 32 MiB, because some app builds have grown past the old limit. A file is still held in memory, sent once, and read back whole to confirm it. Nothing else changes from 0.3.12-dev. Programs that pin the version and SHA-256 of this file, such as the UCLI upload command, must be updated together with it.

## Bounded snapshot (0.3.12-dev)

This candidate is the installed 0.3.11 source without Plane, plus one feature. It adds optional `transfer drive snapshot --max-bytes N` (1–2097152 bytes). It bounds the actual DAV read to N+1 bytes (sentinel for oversize) and the personal-space metadata read to 1 MiB+1. Oversize refuses before writing an output file. Other routes reject the flag before credential access. Without the flag, the general file limit applies. Existing TLS, no-proxy/redirect, path, identity, exclusive private output and credential semantics remain; this is not a streaming or OS/network isolation guarantee. HTTP/TLS internals can buffer independently. No live credentials or endpoints in the new tests. Do not replace the current 0.3.11 installation or change UCLI's exact version/hash pin; consumer changes and deployment require separate qualification. No live Mesh capability, production authorization or independent review implied.

Bounded mode also rejects oversized declared lengths, incomplete declared-length bodies, duplicate/ambiguous framing and unsupported transfer encodings; HTTP parser errors are sanitized. A disposable real loopback HTTP test exercises exact-size, declared oversize, truncated and undeclared oversize bodies. This does not prove live server or TLS behavior; default callers retain the legacy cap.

## Drive as the document store

`transfer drive` reads and changes the files of GoreeCloud Drive.

- **Sign-in:** an account for programs in GoreeCloud Identity, with a P-256 key. The
  key never leaves the machine: each command signs a proof with it that works once
  within a minute, and gets a token that lasts minutes. The token is never written down.
- **Credential:** `drive.json` in the credential folder, 0600, with `client_id` and the
  private key in PEM form as `secret`. It needs `/usr/bin/openssl`.
- **Limit:** the owner of exactly one space has to let that account in. If it can open
  no space, or a second one, every command refuses to work.
- **Paths:** the whole space belongs to GoreeCloud, so a file is at
  `/dav/spaces/<space>/<file>`. There is no folder `GoreeCloud` in it.
- **Finding the space:** `gc-services api drive GET /graph/v1.0/me/drives --output FILE` lists
  the one space it was let into, and nothing else.
- **Take it back:** end the access in Drive, or switch the account off in Identity.


### Rename one existing Drive file

This operator-only command keeps the existing parent and file identity. Take a fresh
snapshot, review the file and its dependencies, choose an absent literal filename,
and use a new backup path in an owner-only (0700) local directory:

```sh
gc-services transfer drive snapshot --path "$SOURCE" --output "$PRIVATE_SNAPSHOT"

gc-services transfer drive rename --path "$SOURCE" --new-name "$NEW_NAME" \
  --backup "$PRIVATE_BACKUP" --expected-etag "$ETAG" --expected-id "$FILE_ID" \
  --dry-run

gc-services transfer drive rename --path "$SOURCE" --new-name "$NEW_NAME" \
  --backup "$PRIVATE_BACKUP" --expected-etag "$ETAG" --expected-id "$FILE_ID" \
  --confirm-write --accept-nonatomic-rename
```

Set the revision and file ID to the exact snapshot receipt values. Set the new name
to a filename only, not a path. Dry run checks local arguments without contacting
the service. The live operation checks the granted space and lists the parent,
rejects folders, name aliases and collisions, verifies the source revision and saves
the original bytes privately. It checks again immediately before a same-origin
WebDAV MOVE with `Overwrite: F` and the reviewed source ETag. It reports success
only after the old path is absent and the new path has the original ID and bytes.
Current bounds: 64 MiB file body, 256 direct children in the parent listing and
255 UTF-8 bytes for the new name. Case-only and Unicode normalization-only renames
are refused.

**Concurrency limitation:** the current Drive server rejects a destination collision
with HTTP 412, but an intentionally stale source If-Match on a disposable file was
ignored. Therefore this command requires `--accept-nonatomic-rename`, reports
`atomic: false`, and must only be used with a quiet source and no concurrent
writers. It cannot guarantee that a change between preflight and MOVE is refused.
After a timeout or mismatch inspect both paths, identities and bytes before doing
anything else; never retry or automatically reverse a possibly completed mutation.
For an authorized reversal, take a fresh snapshot at the new path, verify the
old name is absent and run the same guarded rename in reverse with a new backup.
Do not rename protected records or files with unresolved references.

Local synthetic tests exercise positive and negative behavior. Disposable live
fixtures confirmed same-file identity and byte preservation, old-path absence,
stale-revision preflight refusal, collision preflight refusal and server-side
collision rejection. The server-side stale-source probe establishes the remaining
non-atomic limitation. A direct Mesh rename capability and atomic backend
conditional MOVE remain separate work; no new network service or permission is
introduced here.

### Exclusive Drive file creation (development)

For a new, nonempty file (up to 64 MiB), the opt-in `create` operation
uses the existing Drive Graph exclusive-upload contract, not the legacy
WebDAV PUT whose precondition may be ignored by older servers.

```sh
gc-services transfer drive create --path "$NEW_DAV_FILE" --input "$PRIVATE_SOURCE" --dry-run
gc-services transfer drive create --path "$NEW_DAV_FILE" --input "$PRIVATE_SOURCE" --confirm-write
```

The client validates the enrolled program's single granted space, resolves the
exact parent directory identity, refuses an occupied target, and initiates a
session with `If-None-Match: *` and conflict behavior `fail`. It sends no file
bytes unless the server returns the exact exclusive TUS session contract.
The capability remains memory-only on the fixed service origin; no bearer
credential is forwarded to the transfer endpoint, redirects are refused, and
the client validates offsets and resource identity before full authenticated
byte-for-byte readback. The reported atomic scope is destination no-overwrite
under the server's exclusive-upload contract, not crash durability, protection
against later authorized replacement, or atomic delete/rename. A changed
parent or uncertain outcome requires inspection; no automatic replay or
fallback to ordinary PUT is attempted. Empty files remain unsupported by this
contract. The existing legacy `upload` acknowledgement remains required.

This is a development command. Synthetic HTTP contract tests are not live
backend qualification. Do not install it or remove legacy safeguards before
isolated exact-backend tests of program authorization, concurrent creation,
storage capability, readback, failure recovery and the actual deployment.


## Guarded flat-folder rename (development candidate, 0.3.21-dev)

The existing file rename remains unchanged. This opt-in candidate handles a flat
folder of at most 64 files, each at most 2 MiB and 8 MiB total. Nested collections
and ambiguous or case-only names are refused. Use the already authorized Drive
space, an owner-only 0700 workspace, and a quiet source.

```sh
gc-services transfer drive folder-snapshot --path "$SOURCE" --output "$REVIEWED"
gc-services transfer drive rename-folder --path "$SOURCE" --new-name "$NEW_NAME" \
  --input "$REVIEWED" --expected-sha256 "$REVIEWED_SHA256" --backup "$BACKUP" --dry-run
gc-services transfer drive rename-folder --path "$SOURCE" --new-name "$NEW_NAME" \
  --input "$REVIEWED" --expected-sha256 "$REVIEWED_SHA256" --backup "$BACKUP" \
  --confirm-write --accept-nonatomic-rename
```

The snapshot is a private JSON recovery bundle containing paths, file IDs,
revision tags, permissions and exact base64-encoded file bytes. Do not share
or commit it. Review the bundle and bind its SHA-256 to the command. The candidate
reuses the enrolled scoped client, strict origin and no-redirect transport. It
checks parent and folder identity, membership, child IDs, bytes and permissions,
saves an exclusive durable backup, rechecks and performs one same-parent MOVE
with Overwrite: F. It verifies both paths and all child IDs, bytes and reported
permissions. On uncertain or failed readback, preserve the backup, inspect both
paths and never automatically retry or roll back. A reviewed reverse operation
requires a fresh snapshot of the new path and the old name to be absent.

Dry run is local only. Source revision enforcement on MOVE remains non-atomic;
the explicit acknowledgment is mandatory. Synthetic transport tests are not
live backend qualification, and DAV reported permissions are not a full ACL
audit. Actual folder metadata compatibility, collision races, grant denial,
reverse rename, recovery and protected admission are required before installing
or using this candidate on real folders. No new Mesh write tool or deployment.

## Shared CLI source reconciliation (0.3.23-dev)

Preserve the existing operator removal of the temporary Stirling-PDF service from gc-services: no managed service, alias, native dispatch, lifecycle entry or credential/API route. Standalone historical provider code and tests remain separate; this is not an installation or restoration of that service. The guarded folder and exclusive-create operations from 0.3.22-dev remain unchanged. Consumers must verify the exact helper digest and approved version before coordinated installation. Never update pins for unreviewed bytes.
