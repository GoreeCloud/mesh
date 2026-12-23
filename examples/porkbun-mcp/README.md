# Porkbun domain status MCP adapter (development only)

Tells a private MCP client when one domain name expires and whether it is safe, in one call. It uses stateless MCP `2026-07-28` over stdio, and Python's standard library only.

## The one tool

`domain_status` takes no arguments and returns:

| Part | What it holds |
| --- | --- |
| `problems` | Plain sentences, empty when all is well |
| `expires`, `days_left`, `renews_itself` | When the domain runs out, and whether Porkbun renews it |
| `locked`, `owner_details_hidden` | The transfer lock, and whether the public record hides you |
| `name_servers`, `dns_records` | The name servers, and how many records of each type exist |

A problem is a domain that is not active, expires soon, will not renew by itself, or is not locked against transfer.

## Set up

1. Create a [Porkbun API key](https://porkbun.com/account/api) and allow API access for the domain. Save it in a file that only you can read, as `{"api_key": "…", "secret_api_key": "…"}`.
2. Write a settings file that only you can change. `warn_days` is optional:

   ```json
   {"domain": "example.com", "keys_file": "/absolute/path/to/keys.json", "warn_days": 30}
   ```
3. Run it, or give this command to [Mesh Gateway](../mesh-gateway-go/server/README.md):

   ```sh
   python3 porkbun_mcp.py --config /absolute/path/to/settings.json
   ```

It shares code with the [OpenCloud](../opencloud-mcp/README.md) and [server status](../server-status-mcp/README.md) adapters. When you install a copy, put `opencloud_mcp.py` and `server_status_mcp.py` in the same folder.

## What it enforces

- **Three fixed reads** from `api.porkbun.com`, for the domain in the settings. A client cannot pass any argument.
- **Your keys stay yours.** The key file is refused if anyone else can read or change it.
- **The keys go to that address only.** Redirects and proxies are refused, and the keys never appear in a result.
- **Record names and contents are never returned**, only counts.

## Limits

- The person who starts it is the only permission check. Do not share it or put it on a network.
- A Porkbun key can usually change the domain too. The adapter only reads, but it cannot reduce what the key allows.
- An expired payment card can stop a renewal. Porkbun does not report that here.

## Test

```sh
python3 -B -m unittest discover -s examples/porkbun-mcp -v
```

Run as a normal user from the repository root. The tests use made-up replies and keys. Porkbun is never contacted.
