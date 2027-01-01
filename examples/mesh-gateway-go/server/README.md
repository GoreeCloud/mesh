# Private Mesh Gateway (development only)

New here? Start with the [quick start](../../../docs/gateway-quick-start.md). This page is the full reference.

One MCP connection that reaches several apps. Your AI client sees four small tools instead of every app's full list. It only reads, unless you [permit changes](#permitting-changes).

It runs as a local program over stdio, uses stateless MCP `2026-07-28` in both directions, and needs only the Go standard library. It opens no network port unless you turn on [web access with sign-in](#web-access-with-sign-in).

| Tool | Purpose |
| --- | --- |
| `find` | Search every connected app for a capability |
| `spec` | Get the full parameters for up to five results |
| `read` | Run a read-only capability. `fields` keeps only the JSON paths you name. One path that holds text returns just that text. `q` opens the result at a phrase |
| `more` | Page, search or filter a large result without running it again |

The menu costs 278 `o200k_base` tokens. `act`, the fifth tool, appears only after you permit a change. With it the menu costs 341.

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

## Permitting changes

Nothing can change until you do all of this:

1. **Review the tool.** List it under `changes` instead of `tools`, with its digest and how it is approved.

   ```json
   {"services": [
     {"name": "records", "command": ["..."], "env": [], "tools": {},
      "changes": {"record_edit": {"digest": "from -review", "approval": "grant"}}}
    ],
    "grants_file": "/path/to/grants.json"}
   ```

2. **Grant it.** A grant names the client, the tools, the places, a limit per hour, and a start and end at most 31 days apart.

   ```json
   {"grants": [
     {"id": "records-january", "client": "web", "tools": ["records.record_edit"],
      "where": {"path": ["Notes/"]}, "per_hour": 30,
      "from": "2027-01-01T00:00:00Z", "until": "2027-01-15T00:00:00Z"}
   ]}
   ```

3. **For web access, add `"act_scope": "mesh.act"`** to `http`, then sign in again. A sign-in without that scope can still read, and never sees a tool that changes something.

- `client` is `web` for signed-in requests or `local` for stdio.
- `where` lists the permitted values of each argument. An argument that is missing or different is refused. Text ending in `/` permits what is below it. Only text and true or false can be compared.
- Services see `goreecloud-mesh-gateway` as the asker. For a service that shows a person who wants a change, add `"client_name": "Claude"` to `http`: your own name for the app that signs in with `client_id`. It is sent with changes only. What an app says about itself is never passed on.
- `"approval": "phone"` holds a tool for actions that need a decision each time, such as deleting. The Gateway cannot ask a phone yet, so it refuses them.
- The file is read again for every change. Remove a grant and it stops at once, without a restart. A mistake anywhere in the file stops every change.
- The same change asked twice within 10 minutes happens once, and the earlier answer is returned. A new `key` repeats it on purpose. This memory is lost on a restart.
- A change that has started runs to its end even if the client disconnects. If the answer is lost, the reply says that it may or may not have happened, and it is not tried again by itself.

A grant is your approval ahead of time, so anything that can steer your AI can use it until it ends. Grant only what you can undo, in places where a wrong change is easy to see.

## Web access with sign-in

Hosted apps such as Claude need a web address. `mesh-gateway -config FILE -http` serves the same tools to one signed-in person. It listens only on a Unix socket or a loopback port, so a TLS proxy must be in front of it. A Claude app has used it this way, with authentik 2026.8.7.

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

### An app of your own, with a key instead of a secret

An app on a phone cannot keep a secret, so your sign-in service knows it by a public name. The Gateway then has a name of its own and shows a key. Leave out `client_secret_file` and add both of these:

```json
"client_id": "aimesh-api",
"client_key_file": "/path/to/private-folder/key",
"app_id": "aimesh-android"
```

```sh
umask 077; openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out /path/to/private-folder/key
mesh-gateway -public-key /path/to/private-folder/key > aimesh-api.json     # give this half to your sign-in service
```

- Only tokens that the service made for `app_id`, and for this Gateway alone, count. A token of any other app is refused, also one of the same person.
- The key never leaves the Gateway. It signs a new proof for each question, and a proof lasts a minute.
- Run it as a second Gateway with its own configuration, socket and list of tools. Leave `changes` out, and it can only read.

How a request is handled:

1. A request without a token gets 401 and a pointer to the sign-in service.
2. Every request with a token is checked with the sign-in service. Nothing is cached, so a revoked token stops working on the next request. If the service cannot answer, the request is refused.
3. The token must be live, issued by that service for this client alone, valid for an hour or less, and belong to the one configured person with the right scope. With `require_mfa`, that person must have used a second factor. See [how long a sign-in lasts](#how-long-a-sign-in-lasts).
4. Only then is the request read.

Refused tokens are limited to 20 at once and two a second after that. A token that passed before is not limited, so a flood cannot lock its owner out while that token lasts. Requests from browser pages are refused.

### How long a sign-in lasts

By default the Gateway relies on what the sign-in service says about each request. To keep a sign-in past the end of its browser session, add both of these to `http`:

```json
"mfa_days": 14,
"mfa_file": "/path/to/private-folder/sign-ins.json"
```

- The Gateway then remembers the time of each sign-in that used a second factor. It keeps no token. The folder must be yours alone.
- A sign-in is refused `mfa_days` after it happened, up to 30. Using it does not extend it.
- It accepts a missing answer only for a sign-in that it saw with a second factor before. If the service says that none was used, it refuses.
- Signing out of the service's website no longer ends the sign-in. To end one early, delete its tokens at the service. The next request is then refused.

### GoreeCloud Identity

`identity.py connect mesh` in the [Identity package](https://github.com/GoreeCloud/identity/blob/main/deploy/README.md) makes the client and writes its secret to a private file. With an Identity at `identity.example.org` and the Space `personal`:

| Setting | Value |
| --- | --- |
| `issuer` | `https://identity.example.org/realms/personal` |
| `introspection_url` | `https://identity.example.org/realms/personal/protocol/openid-connect/token/introspect` |
| `client_id` | `mesh-claude` |
| `subject` | your ID, from `identity.py people --ids` |
| `scope`, `act_scope` | `mesh.read`, `mesh.act` |

Identity states the sign-in methods in the token and not in its answer about it. The Gateway reads them there, but only when Identity has just confirmed that exact token and the two agree. Identity ends a sign-in after 13 days, so `mfa_days` can stay at 14.

### authentik

[`authentik/mesh-gateway.yaml`](authentik/mesh-gateway.yaml) is a blueprint for authentik 2026.8. It creates the scope, the client and an application that only `owner_username` can open. Without that value it applies nothing. authentik is an interim choice; use GoreeCloud Identity where you have it.

- It allows only the redirect address of the hosted Claude apps. Claude Code needs its own client.
- authentik 2026.8 does not put the MCP address in the token. The Gateway relies on the client ID instead, so never reuse this client for another service.
- For an administrator, authentik adds `inspector=available` to the address of the approval page. If your proxy blocks that parameter, remove it on that page instead of allowing it everywhere.
- When the authentik session ends, usually after a day, authentik keeps renewing the sign-in but no longer says that it used a second factor. Set `mfa_days`, or the Gateway refuses it from then on.
- The blueprint ends each sign-in 13 days after you connect, whether or not it was used. The session behind it can be a day old by then, so this stays within `"mfa_days": 14`. If you choose another number, make `refresh_token_validity` one day shorter. Without `refresh_token_threshold`, authentik would extend a sign-in with every renewal, and a client could keep sending one that the Gateway no longer accepts.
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

- **Only reviewed tools.** A tool is usable only if you listed it, its definition still matches the digest, and its service marks it read-only. A tool that changes something needs a separate entry and a grant. This is checked again after every restart. Anything withheld is reported on stderr.
- **Only files you control.** The configuration, programs and scripts must belong to you or root, and nobody else may be able to write to them.
- **Bounded results.** Up to 6,000 characters are returned whole. Longer ones return a preview and a handle. At most 16 large results stay in memory, for up to 15 minutes, and never reach disk.
- **Separate notes.** The Gateway's own remarks are in a separate block that starts with `[Mesh]`, so app text cannot pass itself off as one.
- **Isolated failures.** One service failing leaves the others working. A stopped service restarts on next use. Closing the client stops every service and its child processes.
- **A private log.** Each read writes its time, capability, success, duration and size to stderr. `got` is how many characters the service sent, and `sent` is how many went back to the client. `find`, `spec` and `more` log their size too. English text has roughly four characters per token. Each change logs its capability, grant and result. Refused changes and sign-ins are logged with a fixed reason. Arguments, results and tokens are never logged.

## Limits

- Over stdio, the person who starts it is the only permission check, so do not share it. Over HTTP, one configured person can use it. Neither mode supports several people.
- A service decides what "read-only" means. A dishonest one could mark a writing tool as read-only, which is why the credential needs to be read-only too. Give a service that changes things its own credential.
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
