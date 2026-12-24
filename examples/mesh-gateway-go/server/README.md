# Private read-only Mesh Gateway (development only)

New here? Start with the [quick start](../../../docs/gateway-quick-start.md). This page is the full reference.

One MCP connection that reaches several apps. Your AI client sees four small tools instead of every app's full list, and this version cannot change anything.

It runs as a local program over stdio, uses stateless MCP `2026-07-28` in both directions, and needs only the Go standard library. It opens no network port unless you turn on [web access with sign-in](#web-access-with-sign-in).

| Tool | Purpose |
| --- | --- |
| `find` | Search every connected app for a capability |
| `spec` | Get the full parameters for up to five results |
| `read` | Run a read-only capability. `fields` keeps only the JSON paths you name. One path that holds text returns just that text. `q` opens the result at a phrase |
| `more` | Page, search or filter a large result without running it again |

The menu costs 278 `o200k_base` tokens. `act`, the fifth planned tool, is left out because this version cannot write.

### Reading part of a document

`read` with `q` finds a phrase, ignoring case, and returns only what you need in one call. `more` searches the same way.

- **The phrase occurs once.** You get the part that holds it: the whole Markdown section if it is in a heading, otherwise its table row or paragraph. A section over 9,000 characters is cut at 6,000. The note gives the position, so you can read on with `at`.
- **It occurs several times.** You get up to eight positions with a little text around each.
- **It is missing.** You get a short note and a handle.

A result that is one long `text` field with simple values beside it is shown as plain text. The other fields are named in the note, and `fields` returns them.

## Set up

1. Build it: `go build -o mesh-gateway ./cmd/mesh-gateway`. `mesh-gateway -version` shows the version and the exact source revision.
2. Write a configuration that only you can change. Nothing is preset.

   ```json
   {"services": [
     {"name": "opencloud",
      "command": ["/usr/bin/python3", "-B", "/path/to/opencloud_mcp.py", "--client", "/path/to/client", "--root", "MyFolder", "--allow-path", "Notes/plan.md"],
      "env": [], "tools": {}},
     {"name": "github",
      "command": ["/path/to/github-mcp-server", "stdio", "--read-only", "--toolsets", "repos,issues,pull_requests"],
      "env": ["GITHUB_PERSONAL_ACCESS_TOKEN"], "tools": {}}
   ]}
   ```

3. Run `mesh-gateway -config /path/to/config.json -review`. It lists each tool with its description and a digest.
4. Read the descriptions, then copy the name and digest of each tool you permit into `tools`.
5. Point your MCP client at `mesh-gateway -config /path/to/config.json`.

`env` holds names, never values. The Gateway passes only those variables to that one service. Give each service its own credential with read-only access and the smallest scope, because the Gateway cannot limit what the credential itself allows.

## Web access with sign-in

Hosted apps such as Claude need a web address. `mesh-gateway -config FILE -http` serves the same four tools to one signed-in person. It listens only on a Unix socket or a loopback port, so a TLS proxy must be in front of it. A Claude app has used it this way, with authentik 2026.8.7.

Add this section to the configuration. Every value is required.

```json
"http": {
  "listen": "unix:/path/to/mesh.sock",
  "resource": "https://mesh.example/mcp",
  "issuer": "https://auth.example/application/o/mesh-gateway/",
  "introspection_url": "https://auth.example/application/o/introspect/",
  "client_id": "from authentik",
  "client_secret_file": "/path/to/secret",
  "subject": "your authentik user ID, as the token states it",
  "scope": "mesh.read",
  "require_mfa": true
}
```

How a request is handled:

1. A request without a token gets 401 and a pointer to the sign-in service.
2. Every request with a token is checked with the sign-in service. Nothing is cached, so a revoked token stops working on the next request. If the service cannot answer, the request is refused.
3. The token must be live, issued by that service for this client alone, valid for an hour or less, and belong to the one configured person with the right scope. With `require_mfa`, that person must have used a second factor.
4. Only then is the request read.

Refused tokens are limited to 20 at once and two a second after that. A token that passed before is not limited, so a flood cannot lock its owner out while that token lasts. Requests from browser pages are refused.

### authentik

[`authentik/mesh-gateway.yaml`](authentik/mesh-gateway.yaml) is a blueprint for authentik 2026.8. It creates the scope, the client and an application that only `owner_username` can open. Without that value it applies nothing. authentik is an interim choice until GoreeCloud Identity can issue these tokens.

- It allows only the redirect address of the hosted Claude apps. Claude Code needs its own client.
- authentik 2026.8 does not put the MCP address in the token. The Gateway relies on the client ID instead, so never reuse this client for another service.
- For an administrator, authentik adds `inspector=available` to the address of the approval page. If your proxy blocks that parameter, remove it on that page instead of allowing it everywhere.
- The second-factor check depends on the authentik session. When that session ends, you sign in again.
- Claude and the Gateway hold the same client secret. The Gateway needs it to check tokens.

### Proxy

Send only this host to the socket, and keep the `Host` header. Claude [publishes the addresses](https://platform.claude.com/docs/en/api/ip-addresses) it connects from, so the proxy can refuse everyone else. Check that list, because it can change. These were its connector ranges on December 22, 2026, for Caddy:

```text
mesh.example {
	@claude remote_ip 160.79.104.0/21 153.61.216.0/21
	handle @claude {
		reverse_proxy unix//path/to/mesh.sock
	}
	respond 403
}
```

## What it enforces

- **Only reviewed tools.** A tool is usable only if you listed it, its definition still matches the digest, and its service marks it read-only. This is checked again after every restart. Anything withheld is reported on stderr.
- **Only files you control.** The configuration, programs and scripts must belong to you or root, and nobody else may be able to write to them.
- **Bounded results.** Up to 6,000 characters are returned whole. Longer ones return a preview and a handle. At most 16 large results stay in memory, for up to 15 minutes, and never reach disk.
- **Separate notes.** The Gateway's own remarks are in a separate block that starts with `[Mesh]`, so app text cannot pass itself off as one.
- **Isolated failures.** One service failing leaves the others working. A stopped service restarts on next use. Closing the client stops every service and its child processes.
- **A private log.** Each read writes its time, capability, success, duration and size to stderr. `got` is how many characters the service sent, and `sent` is how many went back to the client. `find`, `spec` and `more` log their size too. English text has roughly four characters per token. Refused sign-ins are logged with a fixed reason, at most once a second. Arguments, results and tokens are never logged.

## Limits

- Over stdio, the person who starts it is the only permission check, so do not share it. Over HTTP, one configured person can use it. Neither mode supports several people.
- A service decides what "read-only" means. A dishonest one could mark a writing tool as read-only, which is why the credential needs to be read-only too.
- App text is untrusted and can contain instructions aimed at an AI. It is labeled as data in the server instructions, not filtered.
- Services run as you, without a sandbox. Connect only programs you trust.
- Services must support MCP `2026-07-28`. Older ones are reported as unavailable.
- Services that ask questions midway, remote HTTP services, images and other binary content are not supported.
- Linux and macOS only. It has been tested on Linux.

## Test

```sh
go test -race ./server
```

The tests start a disposable stand-in service. Set `MESH_REPLIES` to a file path to save every reply for checking against the official schema.
