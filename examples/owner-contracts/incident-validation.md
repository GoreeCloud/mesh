# UCLI incident validator synthetic status contract

Development candidate only. The scoped operation is `ucli.incident.validate`
under `status.read`. It is not a private incident query or remote command
interface. It accepts no caller-supplied path, record, executable or command.
Mesh, owner, privacy and security grants default to deny. The existing
synthetic harness and MCP bridge enforce admission, deadlines, rechecks and
closed output. Owner transport is a trusted fixed synthetic test record only;
no production registration, listener or credentials are configured.

The adapter accepts exact canonical bounded JSON (512 bytes) from UCLI
development commit `580c149c5f1b1eba514117e9d3e3fa6db2a7939d` (PR #17).
It validates allowed receipt shapes and projects only state and observed_at.
Valid structure maps to ok (even an open or blocked incident); invalid
structure maps to degraded; malformed receipt or transport failure is
unavailable. This is validator status, not proof of actual remediation.
Private record details, reference, status labels, counts and error reasons
never appear in the projected response. No raw receipt retention in adapter.

Run unit checks with node --test examples/owner-contracts/incident-validation.test.mjs.
For actual pinned-source smoke (Linux, reviewed clean exact UCLI checkout):

    node examples/owner-contracts/incident-validation-real.smoke.mjs /absolute/reviewed/ucli

Only synthetic generated inputs are used. The smoke checks the pinned Git
revision, clean tree, fixed arguments, isolated Python execution, bounded
output, exit/result consistency, admission denial, malformed caller input,
valid/invalid record behavior, outage/recovery and source data minimization.
No arbitrary private-file read or live service connection is qualified.
Cross-repository admission requires reviewed source and exact pinned revision;
repin and rerun after any UCLI head change. Independent review and protected
branch acceptance remain required.

Hosted synthetic fixture CI runs the same exact-source smoke using the pinned
UCLI candidate commit and package tree, with checkout credentials not persisted.
The smoke archives only committed package blobs into an isolated private directory
before execution, rejecting unexpected file types; it does not import ignored
checkout files. It tests open, blocked, fixed and workaround records without
projecting closure claims. Repin to reviewed protected UCLI source before final
cross-repository admission.

Receipt retention is a separate explicit-write capability. The validator's synthetic Mesh grants cannot authorize retention, caller-selected source or destination, or apply. Unit and actual-source smoke tests verify rejection before owner transport even when all validator grants are true. This is denial-boundary evidence, not qualification of a Mesh mutation interface.

The actual-source smoke uses an asynchronous fixed Python child with bounded output, a hard child timeout, and harness AbortSignal propagation. It waits for child close before releasing fixture storage. A fixed synthetic delay exercises a real harness deadline, child termination, no late success and subsequent recovery. Synchronous Git/archive staging runs only outside the timed owner read. This qualifies the disposable Linux fixture, not arbitrary subprocess sandboxing or production cancellation.
