# UCLI GitHub doctor — synthetic status projection

Exact development draft source: GoreeCloud/UCLI-tools commit
898591ce58910ce646b5dec6c0a15653e30ed470, ucli/github.py Git blob
5d46d018c7c5ad11110ab378b1dcac5f7bb9bc9d. This is a draft, not protected
source or approved release. Do not mark the UCLI registry development-qualified
until protected-source qualification is completed separately.

Only the six canonical doctor metadata fields are accepted; readiness is
projected to synthetic state and observation time. No real device readiness,
credential status, authentication, vault session, item ID, host identity,
paths, commands or raw receipts are reported. Fixed injected fixture transport
only, no live transport. All four owner, Mesh, privacy and security permits
must pass. No verify or verify-vault capability, arbitrary arguments, automated
unlock, credential distribution, production authorization or remote execution.

Run node --test examples/owner-contracts/github-doctor.test.mjs from reviewed
Mesh source. The optional exact-source smoke consumes a separate reviewed
UCLI github.py file with the pinned blob hash; uses only synthetic stat and
platform outcomes with no network, vault or GitHub invocation. A later
protected-source pin and independent authorization, source provenance and
live status-only acceptance remain separate gates.
