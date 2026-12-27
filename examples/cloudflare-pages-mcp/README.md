# Cloudflare Pages MCP adapter (development only)

Tells a private MCP client when each of your Cloudflare Pages websites was deployed, whether it worked, and which version is live. It cannot change anything. It uses stateless MCP `2026-07-28` over stdio, and Python's standard library only.

## The two tools

`pages_status` takes no arguments and returns `problems`, `sites` and `more_sites`. Each site has its addresses and its live deployment: time, result, branch and short commit. `newest` appears when a newer deployment is not live. `more_sites` counts those beyond the first 10.

A problem is a newest deployment that failed, or a site with no live version.

`site_versions` takes the name of one site and returns its last 10 versions, newest first. Each has a short number, its time, result, branch and commit, and `live` marks the one that visitors see. `older` counts the versions before those. `addresses` lists the site's own addresses and whether Cloudflare has them active.

## Set up

The adapter runs the [Pages command-line tool](../../tools/cloudflare-pages/README.md), or another client that answers the same way. It uses the commands `projects`, `project`, `deployments` and `domains`, which must print JSON. The client keeps its own Cloudflare token.

1. Write a settings file that only you can change: `{"client": "/absolute/path/to/client"}`
2. Run it, or give this command to [Mesh Gateway](../mesh-gateway-go/server/README.md):

   ```sh
   python3 cloudflare_pages_mcp.py --config /absolute/path/to/settings.json
   ```

If the client is on another computer, its token can stay there. Run the adapter there on a timer with `--save /shared/folder/pages.json`. Then use these settings where Mesh Gateway runs: `{"saved_report": "/shared/folder/pages.json", "max_age_minutes": 180}`. An old, missing or unreadable report is always a problem.

It shares code with the [OpenCloud](../opencloud-mcp/README.md) and [server status](../server-status-mcp/README.md) adapters. When you install a copy, put `opencloud_mcp.py` and `server_status_mcp.py` in the same folder.

## What it enforces

- **Fixed commands**, with a time limit. A client can only name a site, and the name cannot be an option or a path.
- **Build settings and logs are never returned.** Of a deployment's number, only the first 8 characters are.
- **All or nothing.** If the reply is incomplete or malformed, the call fails with one fixed message.

## Limits

- The person who starts it is the only permission check. Do not share it or put it on a network.
- The client's token may be able to change your websites. The adapter never asks it to, but it cannot reduce what the token allows.
- A deployment that worked does not prove that the website answers.

## Test

```sh
python3 -B -m unittest discover -s examples/cloudflare-pages-mcp -v
```

Run as a normal user from the repository root. The tests use a stand-in client and made-up sites.
