# Cloudflare Pages owner-local CLI

Development preview 0.1.0-dev.1. This Python standard-library client is independent of Wrangler and the Cloudflare Code Mode draft. Uses only the documented Pages GET routes on api.cloudflare.com, scoped to one privately enrolled account. Never passes tokens as CLI args, never reads browser or Wrangler OAuth storage, never invokes arbitrary URLs or shell commands. No account mutations, deployments, rollbacks, deletes, DNS, Workers, environment variables or build log reads. No production MIPS or MCP endpoint.

## Setup

Review the exact source and run the synthetic tests before installing as an ordinary user (no sudo). Store the executable in the owner-local bin directory with mode 0700.

    python3 -B tools/cloudflare-pages/test_gc_pages.py
    gc-pages --version
    gc-pages --help

Create a separate Cloudflare API token limited to your intended account and Pages Metadata Read (or Pages Read if required). No global API key or write access. In your own private interactive terminal run:

    gc-pages login

Enter the account ID and hidden token. Validates a bounded Pages read before creating ~/.config/goreecloud/cloudflare-pages.env (0600, owner-only directory 0700). Refuses an existing file, symlinks, extra fields, wrong permissions and noninteractive enrollment. This is not a password vault or proof of token scope; the owner must verify the actual token permissions in Cloudflare. No token values in chat, environment exports, shell history, CI or GitHub. Token revocation remains in the Cloudflare dashboard. For rotation, revoke the previous dedicated token, privately remove only this exact local credential file after verifying it, then enroll the replacement. Do not delete unrelated Wrangler credentials.

## Read-only account operations

    gc-pages auth-check
    gc-pages projects --page 1 --per-page 10
    gc-pages project goreecloud-website
    gc-pages deployments goreecloud-website --environment production --page 1
    gc-pages deployments goreecloud-website --environment preview --page 1
    gc-pages deployment goreecloud-website 00000000-0000-4000-8000-000000000000
    gc-pages domains goreecloud-website

Replace the fictional deployment ID with an observed ID. The project name comes from the reviewed public static website repository; account membership is not independently verified. JSON output is private local metadata. Responses are projected to project/deployment/domain fields; raw build settings, environment bindings, commit messages, token and account ID are excluded. No automatic pagination, cap 10 projects/deployments per request, bounded domain list, four MiB response ceiling, TLS verification, no redirects or configured proxies. Socket timeout is not a hard overall deadline. Missing optional fields may be null. API failures use sanitized messages, no raw vendor error body. Exit 0 on success, 1 on refused or unavailable operation, 2 on invalid CLI syntax.

Official sources: https://developers.cloudflare.com/pages/configuration/api/ and https://developers.cloudflare.com/api/resources/pages/subresources/projects/ . For eventual direct upload, use the supported Wrangler workflow after reviewing a pinned installation and separate write-scoped token, exact project/branch, asset provenance and rollback plan: https://developers.cloudflare.com/pages/how-to/use-direct-upload-with-continuous-integration/ . No deployment path is implemented in this preview.

## Qualification

18 synthetic tests, including fixed GET request assembly, projection and secret-reflection denial, private credentials, redirect refusal, invalid arguments and target matching. Local network-disabled sandbox tests passed. Hosted tests are synthetic, not live API acceptance. Real account enrollment and readback, production authorization, scope review, MIPS and guarded deployment acceptance remain separate. No dependency install required. Remove only the exact installed executable if rollback is required; do not revoke or remove credentials automatically.
