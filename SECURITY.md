# Security policy

## Report a problem privately

Security problems in Mesh go to **GoreeCloud Support**, like those of every GoreeCloud product. Please don't open a public issue.

1. Open the [private form](https://github.com/GoreeCloud/support/security/advisories/new). Only GoreeCloud can read what you write there. You need a GitHub account.
2. Write "Mesh", and the version, which `mesh-gateway -version` shows.
3. Say what happens and how to make it happen again. Leave out passwords, keys and personal data, yours and those of other people.

Support has no server of its own yet. Until it has, this form on GitHub takes its place.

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
