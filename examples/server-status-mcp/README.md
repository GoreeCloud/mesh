# Server status MCP adapter (development only)

Tells a private MCP client how one Linux server is doing, in one call. It lists problems first and cannot change anything. It uses stateless MCP `2026-07-28` over stdio, and Python's standard library only.

It does not monitor anything itself. It reads what your own monitors already write, and adds a few live checks.

## The one tool

`server_status` takes no arguments and returns:

| Part | What it holds |
| --- | --- |
| `problems` | Plain sentences, empty when all is well |
| `host` | Disk, memory, load, processors and days since the last restart |
| `containers` | How many Docker containers run, and the names of those that do not |
| `failed_jobs` | How many systemd services or timers have failed, for the system and your user |
| `reports` | For each status file you list: whether it is current, its age, and the fields you chose |
| `adguard` | Whether AdGuard Home protection is on, with DNS totals |

A part that cannot be checked is `null` and is named in `problems`. The other parts still answer.

## Set up

Write a settings file that only you can change. Every setting is optional.

```json
{
  "disk_percent": 85,
  "memory_mib": 512,
  "containers": ["web", "database"],
  "adguard_client": "/absolute/path/to/client",
  "reports": [
    {"name": "backup", "path": "/absolute/path/status.json", "time": "last_success", "max_age_hours": 36,
     "expect": {"last_result": ["ok", "running"]}, "empty": ["issues"], "show": ["last_result"]}
  ]
}
```

- `disk_percent` and `memory_mib` set when low space becomes a problem.
- `containers` names the ones that must be running. Any other stopped container is listed but is not a problem.
- In a report, `time` is the field with the last update, as an ISO 8601 time with a zone or as seconds since 1970. `expect` lists the allowed values of a field. Every entry in an `empty` list becomes a problem. `show` adds fields to the result. Use dots to reach inside, as in `restore_test.result`.
- `adguard_client` must accept `api adguard GET /control/status --output FILE`, and the same for `/control/stats`. The adapter holds no credentials.

Then run it, or give this command to [Mesh Gateway](../mesh-gateway-go/server/README.md):

```sh
python3 server_status_mcp.py --config /absolute/path/to/settings.json
```

It shares its connection code with the [OpenCloud adapter](../opencloud-mcp/README.md). When you install a copy, put `opencloud_mcp.py` in the same folder.

## What it enforces

- **Fixed commands.** It runs only `docker ps`, `systemctl list-units` and the two AdGuard Home reads. A client cannot pass any argument. Each command gets 10 seconds.
- **Totals only for DNS.** AdGuard Home's reply also names visited sites and devices. They are dropped and never returned.
- **Only fields you list.** Nothing else in a status file is returned, except the entries of an `empty` list.
- **Only your own files.** A settings or status file must be a regular file of up to 64 KiB that belongs to you and that nobody else can change. Links are refused.

## Limits

- The person who starts it is the only permission check. Do not share it or put it on a network.
- `docker ps` needs access to Docker, which amounts to root on most servers. The adapter uses it only for that one command.
- Container and job names are returned as they are. Do not put private details in them.
- It reports what a status file says. It cannot tell whether the monitor that wrote it is right.
- Linux with systemd and Docker only. Podman is not supported yet.

## Test

```sh
python3 -B -m unittest discover -s examples/server-status-mcp -v
```

Run as a normal user from the repository root. The tests use stand-in programs and made-up reports.
