# Mesh Gateway

One read-only connection between your AI app and the apps you choose. This is early software for one person on one Linux x86-64 computer.

The download refuses HTTP mode, grant files and configurations for changes. This restriction is built into the Alpha profile; it is not a sandbox.

**Read the limits first.** Each connected app runs as you, without a sandbox, and its answers go to your AI app. The text of those answers is labeled as data but not filtered. Connect only programs you trust, with read-only logins.

## Set it up

You need Python 3 for the example, and an AI app that supports MCP `2026-07-28`, such as Claude Code 2.1.323 or later. Run everything as your normal user, in this folder.

1. Install the files:

   ```sh
   mkdir -p ~/.local/bin ~/.local/share/mesh-gateway ~/.config/mesh-gateway
   install -m 755 mesh-gateway ~/.local/bin/
   install -m 644 *.py ~/.local/share/mesh-gateway/
   ~/.local/bin/mesh-gateway -version
   ```

2. Add the example app. It looks up software packages, and needs no account. It asks [deps.dev](https://deps.dev/) and [OSV](https://osv.dev/), which see the package names and your address.

   ```sh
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

3. See what it offers. Nothing is allowed yet.

   ```sh
   ~/.local/bin/mesh-gateway -config ~/.config/mesh-gateway/config.json -review
   ```

   If you agree with the description, copy the name and the whole code from your screen into `tools` in `config.json`, like this:

   ```json
   "tools": {"package_info": "the whole code from your screen"}
   ```

4. Connect your AI app:

   ```sh
   claude mcp add --scope user --transport stdio mesh -- ~/.local/bin/mesh-gateway -config ~/.config/mesh-gateway/config.json
   ```

   Start `claude` and ask: *Use Mesh to look up the newest version of the npm package express.*

## Remove it

```sh
claude mcp remove mesh -s user
rm -r ~/.local/bin/mesh-gateway ~/.local/share/mesh-gateway ~/.config/mesh-gateway
```

## More

- [Full guide](https://github.com/GoreeCloud/mesh/blob/main/docs/gateway-quick-start.md), with updating, going back and fixing problems
- [Every setting and limit](https://github.com/GoreeCloud/mesh/blob/main/examples/mesh-gateway-go/server/README.md)
- [Report a security problem](https://github.com/GoreeCloud/mesh/blob/main/SECURITY.md)

Mesh Gateway is under the Apache License 2.0, in `LICENSE`. The program contains parts of the Go standard library, whose license is in `LICENSE-Go.txt`.
