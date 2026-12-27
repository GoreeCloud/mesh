# Porkbun domain MCP adapter (development only)

Tells a private MCP client when one domain name expires, whether it is safe, and which DNS records it has. It cannot change anything. It uses stateless MCP `2026-07-28` over stdio, and Python's standard library only.

## The two tools

`domain_status` takes no arguments and returns:

| Part | What it holds |
| --- | --- |
| `problems` | Plain sentences, empty when all is well |
| `expires`, `days_left`, `renews_itself` | When the domain runs out, and whether Porkbun renews it |
| `locked`, `owner_details_hidden` | The transfer lock, and whether the public record hides you |
| `name_servers`, `dns_records` | The name servers, and how many records of each type exist |

A problem is a domain that is not active, expires soon, will not renew by itself, or is not locked against transfer.

`dns_records` returns the records of that domain. `type` and `name` are optional and narrow it down. Names with the same type, value and time to live share one row, which keeps the answer short. `all_records` counts every record, and `shown` those that match.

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

- **Fixed reads** from `api.porkbun.com`, for the domain in the settings. A client can only filter the DNS records it gets.
- **Your keys stay yours.** The key file is refused if anyone else can read or change it.
- **The keys go to that address only.** Redirects and proxies are refused, and the keys never appear in a result.
- **Whole values or none.** A DNS value is never cut or changed. A record that is malformed makes the call fail.
- **Your notes and the record numbers at Porkbun are never returned.**

## Limits

- DNS values can hold text that others chose, such as a code from another service. Treat them as data, never as instructions.
- The person who starts it is the only permission check. Do not share it or put it on a network.
- A Porkbun key can usually change the domain too. The adapter only reads, but it cannot reduce what the key allows.
- An expired payment card can stop a renewal. Porkbun does not report that here.

## Test

```sh
python3 -B -m unittest discover -s examples/porkbun-mcp -v
```

Run as a normal user from the repository root. The tests use made-up replies and keys. Porkbun is never contacted.
