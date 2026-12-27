# Set up Mesh Gateway on your computer

This guide takes you from nothing to a first answer. Your AI app gets one connection that reaches the apps you choose. It can look things up, but it cannot change anything.

**This is early software.** There is no release yet, so you build it from source. Expect problems and changes.

## Before you start

- **It is for one person on one computer.** It cannot keep several people apart.
- **Each connected app runs as you, without a sandbox.** Connect only programs you trust, and give each one a read-only login.
- **Answers from your apps go to your AI app.** Do not connect anything you would not want it to see.

You need:

- Linux. It is tested on x86-64 only.
- [Go](https://go.dev/dl/) 1.24 or later. Use the newest one, because it has the latest security fixes.
- Python 3, for the example in this guide. It is tested with 3.12.
- An AI app that supports MCP `2026-07-28`. This guide uses [Claude Code](https://code.claude.com/docs/en/mcp) 2.1.323 or later.

Run every command as your normal user, never as root.

## 1. Build it

```sh
git clone https://github.com/GoreeCloud/mesh.git
cd mesh
mkdir -p ~/.local/bin ~/.local/share/mesh-gateway ~/.config/mesh-gateway
(cd examples/mesh-gateway-go && go build -tags mesh_gateway_alpha -trimpath -o ~/.local/bin/mesh-gateway ./cmd/mesh-gateway)
~/.local/bin/mesh-gateway -version
```

The build tag selects the local read-only Alpha profile. It refuses HTTP mode, grant files and configurations for changes. An untagged development build has additional experimental capabilities and is not this profile. The last command shows the version and the exact source you built.

## 2. Add a first app

The example looks up software packages. It needs no account. It asks two public services, [deps.dev](https://deps.dev/) and [OSV](https://osv.dev/), which see the package names and your address.

```sh
install -m 644 examples/public-lookups-mcp/public_lookups_mcp.py \
  examples/opencloud-mcp/opencloud_mcp.py \
  examples/server-status-mcp/server_status_mcp.py \
  ~/.local/share/mesh-gateway/
echo '{"packages": true}' > ~/.config/mesh-gateway/lookups.json
cat > ~/.config/mesh-gateway/config.json <<EOF
{"services": [
  {"name": "lookup",
   "command": ["/usr/bin/python3", "-B",
     "$HOME/.local/share/mesh-gateway/public_lookups_mcp.py",
     "--config", "$HOME/.config/mesh-gateway/lookups.json"],
   "env": [],
   "tools": {}}
]}
EOF
chmod 600 ~/.config/mesh-gateway/*.json
```

The example uses code from the other two files. That does not connect those apps.

## 3. Choose what it may do

Nothing is allowed until you say so. List what the app offers:

```sh
~/.local/bin/mesh-gateway -config ~/.config/mesh-gateway/config.json -review
```

You see each tool, a long code and a description:

```text
lookup
  "package_info": "a310b017…"  new
      Look up a software package: newest stable version, …
```

Read the description. If you agree, copy the name and the whole code from your own screen into `tools` in `config.json`:

```json
"tools": {"package_info": "the whole code from your screen"}
```

Run the review again. The tool now says `permitted`. If the tool ever changes, its code changes too, and Mesh stops using it until you review it again.

## 4. Connect your AI app

```sh
claude mcp add --scope user --transport stdio mesh -- ~/.local/bin/mesh-gateway -config ~/.config/mesh-gateway/config.json
```

Start `claude`, enter `/mcp` and check that `mesh` is connected. Then ask:

> Use Mesh to look up the newest version of the npm package express.

## Add your own apps

Add another entry to `services` and repeat step 3. A program works if it speaks MCP `2026-07-28` over stdio and marks its tools as read-only. The [Gateway reference](../examples/mesh-gateway-go/server/README.md) explains every setting, and has an example for GitHub.

## Update, go back or remove

- **Update:** keep the program you have with `cp ~/.local/bin/mesh-gateway ~/.local/bin/mesh-gateway.old`. Run `git pull`, then repeat the `go build` command and the `install` command. Review again, because a changed tool has a new code.
- **Go back:** `mv ~/.local/bin/mesh-gateway.old ~/.local/bin/mesh-gateway`, then restart your AI app. If the update changed the example app too, install its files again from the older source.
- **Remove:**

  ```sh
  claude mcp remove mesh -s user
  rm -r ~/.local/bin/mesh-gateway ~/.local/share/mesh-gateway ~/.config/mesh-gateway
  ```

  This also deletes your Mesh settings. It does not touch the connected apps. You can also delete the `mesh` folder that you downloaded in step 1.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| `must belong to you and must not be writable by others` | Run `chmod go-w` on the file it names |
| `run it as a normal user, not root` | Do not use `sudo` or a root login |
| The tool says `new` instead of `permitted` | Its code is missing from `tools`, or the tool changed. Do step 3 again |
| `lookup is unavailable` | Run the review command. It shows why the app did not start |
| Your AI app does not connect | Update it. It must support MCP `2026-07-28` |

Found a bug? [Open an issue](https://github.com/GoreeCloud/mesh/issues), and leave out passwords, tokens and private addresses. For a security problem, follow the [security policy](../SECURITY.md) instead.
