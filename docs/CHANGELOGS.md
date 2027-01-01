# Changelogs

## December 27, 2026 — An entrance to Mesh Gateway for an app of your own

- A phone app can sign in to a Gateway of its own. The Gateway shows your sign-in service a key instead of a shared secret, and accepts only tokens that were made for that app and this Gateway. See [an app of your own](../examples/mesh-gateway-go/server/README.md#an-app-of-your-own-with-a-key-instead-of-a-secret).
- `mesh-gateway -public-key FILE` shows the half of the key that your sign-in service needs.

This entry describes source code. It is not a release.

## December 27, 2026 — DNS records and website versions, still read-only

- The [Porkbun adapter](../examples/porkbun-mcp/README.md) has a second tool, `dns_records`. It shows the names, types and values of one domain's records, and can filter them.
- The [Cloudflare Pages adapter](../examples/cloudflare-pages-mcp/README.md) has a second tool, `site_versions`. It shows the last 10 versions of one website, which one is live, and the state of its own addresses. A saved report from the version before still works, and says that it has no versions.
- A tool's field can now be optional: it is, if it has a default.

This entry describes source code. It is not a release.

## December 25, 2026 — Mesh Gateway accepts sign-ins from GoreeCloud Identity

- The Gateway can read the second factor in a token that the sign-in service has just confirmed. GoreeCloud Identity states it only there.
- [How to connect it](../examples/mesh-gateway-go/server/README.md#goreecloud-identity). authentik keeps working as before.

This entry describes source code. It is not a release.

## December 25, 2026 — Mesh Gateway keeps a sign-in for as long as you choose

- Fixed: with authentik, a sign-in stopped working after about a day, and signing in again could fail while a client kept renewing the old one.
- The Gateway can now remember which sign-ins used a second factor, for 1 to 30 days. It is off unless you set it, and a sign-in without a second factor is still refused. See [how long a sign-in lasts](../examples/mesh-gateway-go/server/README.md#how-long-a-sign-in-lasts).
- The authentik blueprint now ends each sign-in after 13 days instead of extending it with every use.

This entry describes source code. It is not a release.

## December 25, 2026 — Competitor watch tool

Added [a small tool](../tools/competitor-watch/README.md) that checks the public release feeds of each product's competitors, says whether every product was really checked in the last day, and adds ideas to the product's own document as proposals. It refuses an idea without a release that it fetched itself. No release was made.

## December 24, 2026 — Mesh Gateway can make changes that its owner granted

- A fifth tool, `act`, runs a change only if the owner reviewed the tool, granted it for named places until a date, and signed in with a separate permission. Without all three, the Gateway stays read-only. See [Permitting changes](../examples/mesh-gateway-go/server/README.md#permitting-changes).
- Tools can be held for approval on a phone. That approval is not built yet, so they are refused.
- A new adapter [creates and edits Markdown records in OpenCloud](../examples/opencloud-mcp/README.md#creating-and-editing-records). It cannot delete.
- Existing configurations work as before and cannot change anything.

This entry describes source code. It is not a release.

## December 24, 2026 — Release build for Mesh Gateway

A workflow builds the Mesh Gateway download on two systems and checks that both files are identical. It scans the source and the program for known vulnerabilities in Go code, then follows the instructions inside the download. It has read access only, so it cannot publish. Nothing was released or deployed.

## December 24, 2026 — First-time setup guide for Mesh Gateway

- A [quick start](gateway-quick-start.md) goes from nothing to a first answer, and covers updating, going back and removing.
- The main page now starts with what works today, separate from the larger plan.
- A [security policy](../SECURITY.md) says how to report a problem privately.

Nothing was released or deployed.

## December 24, 2026 — Mesh Gateway names its version

- `mesh-gateway -version` shows the version, the exact source revision, the Go release and the system. Clients see the same version.
- CI also tests and builds the Gateway with the current Go release, and checks that two builds are identical.
- The [third-party notices](../examples/mesh-gateway-go/THIRD_PARTY_NOTICES.md) now name the origin and license of all 45 borrowed test definitions.

This prepares a first Alpha. Nothing was released or deployed.

## December 23, 2026 — Reply sizes in the Mesh Gateway log

The [Mesh Gateway](../examples/mesh-gateway-go/server/README.md#what-it-enforces) log now shows how many characters each service sent and how many went back to the client. It still never holds arguments, results or search words. No tool definition changed, and nothing was deployed or released.

## December 23, 2026 — Start page tool

Added [a small tool](../tools/start-page/README.md) that keeps a short start page for AI assistants in step with the long rule files behind it. It refreshes revisions and checksums by itself only while the restated rules are unchanged. Otherwise it names the sections that someone has to compare first. Nothing was installed, deployed or released.

## December 23, 2026 — Fixes from a review of the read-only adapters

- An unexpected error in one call no longer stops an adapter from answering later calls.
- The Porkbun adapter refuses a key file that anyone else can read. Run `chmod 600` on yours if it no longer starts.
- The server status adapter says how many more problems there are when a list is longer than 20. Muted jobs no longer take the place of others.
- The NetBird adapter counts unlisted devices that wait for approval as a problem, without naming them.
- `package_info` names the fix for a test version, such as 2.0.0 for 2.0.0-rc.1.

Nothing was deployed or released.

## December 23, 2026 — Android update checks

Added five development contracts that check whether a newer Android app file may replace an installed one. They cover [replacement rules](../examples/owner-contracts/apk-replacement-admission.README.md), [signed review receipts](../examples/owner-contracts/apk-replacement-receipt.README.md), [reading one app file](../examples/owner-contracts/apk-replacement-collector.README.md), [checking the Android tools](../examples/owner-contracts/apk-replacement-sdk-pins.README.md) and [choosing a build](../examples/owner-contracts/apk-release-discovery.README.md). An older version, an unknown or second signing key, or missing evidence is blocked. The best possible result is "ready for review". Nothing here downloads, installs or connects to a phone, and nothing was deployed or released.

## December 23, 2026 — Read-only public lookups adapter

Added a development adapter with three read-only tools that need no account. `app_updates` compares installed containers with the newest releases. `addresses_status` checks web addresses and certificates. `package_info` finds a package's newest stable version, license and known vulnerabilities. See [the adapter](../examples/public-lookups-mcp/README.md). Nothing was installed, deployed or released.

## December 23, 2026 — Three more read-only adapters, and saved reports

Added development adapters for [Cloudflare Pages](../examples/cloudflare-pages-mcp/README.md), [SearXNG web search](../examples/searxng-mcp/README.md) and [Porkbun domains](../examples/porkbun-mcp/README.md), with one read-only tool each. The [server status adapter](../examples/server-status-mcp/README.md#a-server-that-cannot-be-reached) can now save its report on one computer and answer from it on another. An old or missing report is always a problem, never a healthy result. It also accepts a `title` and `quiet_jobs`. Existing tools are unchanged. Nothing was installed, deployed or released.

## December 23, 2026 — Folder reads in the OpenCloud adapter

The OpenCloud adapter accepts `--allow-tree FOLDER`, which permits listing one folder and reading every Markdown file below it. Until now each file needed its own entry, up to 64. Other file types and the root are still refused, and the tools' definitions are unchanged. See [the adapter](../examples/opencloud-mcp/README.md#limits). Nothing was deployed or released.

## December 23, 2026 — Read-only NetBird device adapter

Added a development adapter that shows which NetBird VPN devices are online, in a single read-only tool. It names only the devices its owner lists and counts the rest. Addresses, locations and accounts are never returned. See [the adapter](../examples/netbird-mcp/README.md). Nothing was installed, deployed or released.

## December 23, 2026 — Read-only server status adapter

Added a development adapter that reports one Linux server's health in a single read-only tool: problems first, then disk, memory, containers, failed jobs, chosen status files and AdGuard Home totals. It never returns visited sites or client devices. See [the adapter](../examples/server-status-mcp/README.md). The OpenCloud adapter now shares its connection code, and its tools are unchanged. Nothing was installed, deployed or released.

## December 22, 2026 — Memory limit for worker supervisors

The coordinator and watchdog now have the same 128 MiB limit as the worker they supervise. With at most four launches at once, all of them together can use at most 1.5 GiB. See [limit across workers](../examples/worker-recovery/WATCHDOG.md#limit-across-workers). Synthetic worker only; no deployment or release.

## December 22, 2026 — Removed the old task adapter

Removed `gc-work`, its health checks and its notifications. It could only talk to Vikunja and Plane, which GoreeCloud no longer uses. Tasks are kept as Markdown files until GoreeCloud Work is ready. The code stays in Git history. Copies already installed on a server are not changed.

## December 22, 2026 — Limit across workers

At most four supervised workers can now run at once below one state root, whichever programs started them. Before, each program had its own limit, and workers left behind by a crash were not counted. A launch without a free place is refused and costs nothing. **The state root must now be writable only by the account that runs Mesh.** See [limit across workers](../examples/worker-recovery/WATCHDOG.md#limit-across-workers). Synthetic worker only; no deployment or release.

## December 22, 2026 — Owner read program for a private trial

Added a small program that answers whether Wardveil is working, for a signed-in caller, over a private Unix socket. Mesh and Wardveil each decide, and Mesh signs in with its own key. See [trial program](mesh-identity-token-experiment.md#trial-program). For a private trial with made-up accounts only. Not installed, deployed or released.

## December 22, 2026 — Limited requests to Identity

Mesh's token code now uses the shared module version that limits each caller's requests to Identity, so one caller cannot use it up for everyone. See [behavior](mesh-identity-token-experiment.md#behavior). Development only; no listener, real issuer, deployment or release.

## December 22, 2026 — Search inside large OpenCloud files

The OpenCloud adapter now reads whole files up to 1 MiB instead of 32 KiB, so Mesh Gateway can preview and search them instead of paging. Asking for one text field returns plain text. The read tool's description changed, so its owner must review it again. The setup guide now lists both of Claude's connector address ranges. See [the Gateway](../examples/mesh-gateway-go/server/README.md). No release.

## December 22, 2026 — Shared access-token checks

Mesh now uses Identity's shared Go module for every access-token check, instead of its own copy. Reading from an owning service for a caller now always comes with a second online check of the caller's token, so Mesh code cannot leave it out by accident. See [Identity access-token check](mesh-identity-token-experiment.md). Development only; no listener, real issuer, deployment or release.

## December 22, 2026 — Owner sign-in for the private Gateway

The private Gateway can now serve one signed-in person over HTTP, behind a TLS proxy. Every request is checked with the sign-in service, and only the configured person with a second factor is accepted. Includes an authentik blueprint as an interim sign-in until GoreeCloud Identity can issue these tokens. See [web access with sign-in](../examples/mesh-gateway-go/server/README.md#web-access-with-sign-in). No public address, deployment or release.

## December 22, 2026 — Private read-only Mesh Gateway

Added a local Gateway that gives one MCP client read access to several apps through four tools. It uses stateless MCP 2026-07-28 over stdio, runs only tools the owner has reviewed and pinned, and pages large results. It has no write tool, network port or sign-in, so it is for one person. See [setup and limits](../examples/mesh-gateway-go/server/README.md). No deployment or release.

## December 22, 2026 — Token exchange for an owning service

Mesh's Identity module can now swap a caller's token for one that only the owning service accepts, under the rules approved the same day. The owner can then decide for the real caller. Wardveil does not accept these tokens yet. See [calling an owner for a caller](mesh-identity-token-experiment.md#calling-an-owner-for-a-caller). Development only; no listener, real issuer, deployment or release.

## December 22, 2026 — Larger Mesh Core registry

Raised the development registry limit from 128 to 1,024 entries and the local manifest limit from 64 to 256 KiB, because a modest tool catalog already exceeds 128. Validation and policy checks are unchanged. See [manifest limits](mesh-core-registry-experiment.md#bounded-local-manifest-admission). No deployment or release.

## December 22, 2026 — Mesh Gateway token and search proof

Added an offline Go proof of the planned five-tool Gateway surface, measured against 151 real tool definitions. The menu costs 325 tokens, against 30,502 for listing every tool. Word search found the right tool in its top five for 96 percent of new requests when a Claude model wrote the search text, and 51 percent with people's own wording. The goal is 95 percent. See [results and next steps](mesh-gateway-u0-proof.md). No server, listener, deployment or release.

## December 22, 2026 — Read-only OpenCloud adapter

Added a development adapter that gives a private MCP client read access to exact OpenCloud files and folders, over stateless MCP 2026-07-28 on stdio. It is the read half of draft #61, rewritten for the current protocol, with no write tools. See [the adapter](../examples/opencloud-mcp/README.md). Nothing was installed, deployed or released.

## December 22, 2026 — Protected reads for the Identity engine fixture

The disposable `check-service` command can now make a whole protected owner read, so that Identity's own CI can run the path with real engine tokens and a pinned Wardveil process. See [tests](mesh-identity-token-experiment.md#tests). Test command only; no listener, deployment or release.

## December 22, 2026 — Identity-checked owner read

Added end-to-end tests that join the Identity token check, Mesh's decision, a separate owner decision and the confined owner status read. CI runs them against the pinned Wardveil binary with a stand-in for Identity. See [protected owner read](mesh-identity-token-experiment.md#protected-owner-read). Tests and documentation only; no listener, real issuer, deployment or release.

## December 21, 2026 — Identity access-token check

Added a separate Go module that checks GoreeCloud Identity access tokens under the approved service profile, and a policy adapter for the Mesh Core executor. It is development only: no real issuer, credential or caller uses it. See [Identity access-token check](mesh-identity-token-experiment.md).

## December 21, 2026 — Confined owner status read

Added an executor that has the confined worker parse one `wardveil.status.v1` response and answer only ready, degraded or unavailable. CI runs it against the pinned, disposable Wardveil binary on loopback. See [confined owner status read](mesh-core-execution-experiment.md#confined-owner-status-read). Development only: no Identity authorization, network client, deployment or release.

## December 21, 2026 — Confined worker process

The supervised synthetic worker now confines itself with a kernel system-call filter and memory and CPU limits before running, and the probe reports ready only if that confinement is verified. The worker cannot release the presence lock that crash recovery relies on, and it dies with its watchdog. Linux x86-64 only. See [worker confinement](../examples/worker-recovery/WATCHDOG.md#worker-confinement). Compute-only fixture; no owner data channel, deployment or release.

## December 21, 2026 — Reboot qualification in a disposable guest

Added a hosted check that takes synthetic worker ledgers through a hard reset during a running launch and a clean restart, using a disposable KVM guest. It found that a hard reset could undo an already committed launch, because SQLite's FULL mode does not sync the deletion of its journal. The ledger and migration now use EXTRA. See [after a reboot](../examples/worker-recovery/LEDGER.md#after-a-reboot). No physical machine, deployment or release.

## December 21, 2026 — Worker ledgers across a reboot

Added an operator command that carries a worker ledger from an earlier boot of the same machine into the current one. Previously every reboot left all instances refusing launches. Ledgers from other machines and quarantined copies stay refused, and a reboot grants no extra launch capacity. See [after a reboot](../examples/worker-recovery/LEDGER.md#after-a-reboot). Synthetic fixture only; no deployment or release.

## December 21, 2026 — Orphaned worker lease reconciliation

Added an operator command that settles a lease left behind by a crashed coordinator. It requires a kernel lock shared by the coordinator, watchdog and worker to be free, and a digest binding that lock to the exact lease. Leases from earlier versions, other boots and quarantined copies stay refused. See [orphan reconciliation](../examples/worker-recovery/LEDGER.md#orphan-reconciliation). Synthetic fixture only; no deployment or release.

## December 21, 2026 — Catalog publication and withdrawal

Added compare-and-swap publication of local catalog revisions to the development-only Go Core. Withdrawing an entry refuses new calls, cancels admitted work and suppresses its result, including for the supervised Linux worker probe. Existing fixed-registry constructors keep their behavior. See [publication and withdrawal](mesh-core-registry-experiment.md#publication-and-withdrawal). No owner-side revocation, durable state, deployment or release.

## December 3, 2026 — CLI-ADM contract candidate

Added source-pinned read-only CLI-ADM API/modern MCP development fixture, strict canonical response comparison, policy-gate and malformed-response tests, real process outage/recovery and source-specific hosted workflow. Local 268 Node and 21 worker tests passed; hosted evidence must be read live. No production release. Earlier verified engineering milestones are retained in [stability gates](stability-gates.md).
