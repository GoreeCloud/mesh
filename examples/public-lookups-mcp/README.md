# Public lookups MCP adapter (development only)

Answers three questions for a private MCP client, using public services and no account. It cannot change anything. It uses stateless MCP `2026-07-28` over stdio, and Python's standard library only.

## The tools

| Tool | What it answers |
| --- | --- |
| `app_updates` | Which installed apps have a newer release or image build, which are up to date, and which could not be checked |
| `addresses_status` | Whether your web addresses answer as they should, and how many days their certificates have left. Problems come first |
| `package_info` | A package's newest stable version, release date, license, and the known vulnerabilities of one version with the version that fixes each |

`package_info` takes `system`, `name` and `version`. The systems are `cargo`, `go`, `maven`, `npm`, `nuget`, `pypi` and `rubygems`. Use `latest` as the version to check the newest one.

## Set up

Write a settings file that only you can change. A tool is offered only if its part is present.

```json
{
  "packages": true,
  "certificate_days": 14,
  "addresses": {"www.example.com": [200], "app.example.com": [200, 302]},
  "apps": [
    {"name": "Caddy", "container": "caddy", "releases": "caddyserver/caddy"},
    {"name": "Valkey", "container": "valkey", "version_from": "env:VALKEY_VERSION", "releases": "valkey-io/valkey"},
    {"name": "Database", "container": "postgres", "version_from": "env:PG_VERSION", "image": "library/postgres:16-alpine"},
    {"name": "Docker", "releases": "moby/moby"}
  ]
}
```

- `addresses` lists each host with the HTTP statuses that are normal for its first page.
- An app with `releases` is compared with the newest release of that GitHub repository. An app with `image` is compared with the newest build of that Docker Hub tag. Use `image` when an app must stay on one major version, or has no releases.
- `version_from` says where the running version is written: the image's version `label` (the default), its `tag`, or a variable of the image, as in `env:PG_VERSION`.
- An app without a `container` is Docker itself.

Then run it, or give this command to [Mesh Gateway](../mesh-gateway-go/server/README.md):

```sh
python3 public_lookups_mcp.py --config /absolute/path/to/settings.json
```

It shares code with the [OpenCloud](../opencloud-mcp/README.md) and [server status](../server-status-mcp/README.md) adapters. When you install a copy, put `opencloud_mcp.py` and `server_status_mcp.py` in the same folder.

## Where the answers come from

| Service | What it is asked |
| --- | --- |
| `github.com` | The newest release of a listed repository |
| `auth.docker.io` and `registry-1.docker.io` | The newest build of a listed image. Nothing is downloaded |
| [deps.dev](https://deps.dev/) | Package versions, dates and licenses |
| [OSV](https://osv.dev/) | Known vulnerabilities |

These services see the names you look up and your server's address.

## What it enforces

- **Only those services and your listed addresses.** A client cannot choose an address, container or repository. Redirects and proxies are refused.
- **Container settings are never read.** They can hold secrets. Only the image's own details are used, and only its version is returned.
- **Unknown is never reported as fine.** An app that cannot be compared is listed as such. A version that does not exist gets no vulnerability list. A failed lookup is an error.
- **Stable versions first.** deps.dev sometimes names a test version as the default. The adapter then picks the newest stable one, and shows the other as `test_version`.

## Limits

- The person who starts it is the only permission check. Do not share it or put it on a network.
- `docker` needs access that amounts to root on most servers. The adapter uses it only for `version`, `container inspect` and `image inspect`.
- Addresses are checked from your server, not from outside your network.
- A package with no known vulnerability can still have unknown ones. Packages that it depends on are not checked.
- A newer release is not always safe to install at once. Read its notes first.

## Test

```sh
python3 -B -m unittest discover -s examples/public-lookups-mcp -v
```

Run as a normal user from the repository root. The tests use a stand-in Docker, made-up replies and a local web server. No public service is contacted.
