# Private read-only Mesh Gateway (development only)

One MCP connection that reaches several apps. Your AI client sees four small tools instead of every app's full list, and this version cannot change anything.

It runs as a local program over stdio, uses stateless MCP `2026-07-28` in both directions, and needs only the Go standard library. It opens no network port.

| Tool | Purpose |
| --- | --- |
| `find` | Search every connected app for a capability |
| `spec` | Get the full parameters for up to five results |
| `read` | Run a read-only capability. `fields` keeps only the JSON paths you name |
| `more` | Page, search or filter a large result without running it again |

The menu costs 262 `o200k_base` tokens. `act`, the fifth planned tool, is left out because this version cannot write.

## Set up

1. Build it: `go build -o mesh-gateway ./cmd/mesh-gateway`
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

## What it enforces

- **Only reviewed tools.** A tool is usable only if you listed it, its definition still matches the digest, and its service marks it read-only. This is checked again after every restart. Anything withheld is reported on stderr.
- **Only files you control.** The configuration, programs and scripts must belong to you or root, and nobody else may be able to write to them.
- **Bounded results.** Up to 6,000 characters are returned whole. Longer ones return a preview and a handle. At most 16 large results stay in memory, for up to 15 minutes, and never reach disk.
- **Separate notes.** The Gateway's own remarks are in a separate block that starts with `[Mesh]`, so app text cannot pass itself off as one.
- **Isolated failures.** One service failing leaves the others working. A stopped service restarts on next use. Closing the client stops every service and its child processes.
- **A private log.** Each read writes its time, capability, success and duration to stderr. Arguments and results are never logged.

## Limits

- The person who starts it is the only permission check. It does not verify Identity tokens, so do not share it or put it on a network.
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
