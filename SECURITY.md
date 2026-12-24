# Security policy

## Report a problem privately

Use **Report a vulnerability** on the [Security page](https://github.com/GoreeCloud/mesh/security) of this repository. Please do not open a public issue for a security problem.

Say what you found, which revision you used (`mesh-gateway -version` shows it) and how to repeat it. Never send real passwords, tokens or private data.

GoreeCloud is a family hobby project with one maintainer. Reports are welcome, but there is no promised response time and no reward.

## What is supported

There is no release yet. Fixes go to the newest code on `main`. Older revisions get none.

## What Mesh Gateway does not protect against

These limits are known, so they are not vulnerabilities by themselves:

- A connected app that lies about being read-only. Give each app a read-only login.
- Instructions hidden in the text that an app returns. Mesh labels that text as data but does not filter it.
- Other programs running under your own user account.
- Several people sharing one Gateway.

The [Gateway reference](examples/mesh-gateway-go/server/README.md#limits) has the full list.
