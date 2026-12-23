# NetBird device status MCP adapter (development only)

Tells a private MCP client which devices on one NetBird network are online, in one call. It cannot change anything. It uses stateless MCP `2026-07-28` over stdio, and Python's standard library only.

## The one tool

`netbird_devices` takes no arguments and returns:

| Part | What it holds |
| --- | --- |
| `problems` | Plain sentences, empty when all is well |
| `devices` | For each device you listed: online or not, its system and its NetBird version. An offline one also shows when it was last seen |
| `other_devices` | How many other devices are online and offline, without names |

A problem is a device that should always be on but is offline, or a listed one that must sign in again, waits for approval or no longer exists. If other devices wait for approval, their number is a problem too, without their names.

## Set up

1. Install and sign in to the [NetBird command-line tool](../../tools/netbird-cli/README.md).
2. Write a settings file that only you can change:

   ```json
   {
     "client": "/absolute/path/to/gc-netbird",
     "devices": ["server", "laptop"],
     "always_on": ["server"]
   }
   ```

   Only `devices` are named. Without that list, the adapter returns counts only. Leave out a device if its owner has not agreed that others can see when it is online.
3. Run it, or give this command to [Mesh Gateway](../mesh-gateway-go/server/README.md):

   ```sh
   python3 netbird_mcp.py --config /absolute/path/to/settings.json
   ```

It shares code with the [OpenCloud](../opencloud-mcp/README.md) and [server status](../server-status-mcp/README.md) adapters. When you install a copy, put `opencloud_mcp.py` and `server_status_mcp.py` in the same folder.

## What it enforces

- **One fixed command:** `client list peers --output FILE`, with a limit of 25 seconds. A client cannot pass any argument.
- **Private details stay out.** NetBird's reply also holds network addresses, locations, accounts, groups and serial numbers. They are dropped and never returned.
- **All or nothing.** If the reply is incomplete or malformed, the call fails with one fixed message.

## Limits

- The person who starts it is the only permission check. Do not share it or put it on a network.
- The NetBird tool's own token may be able to change your network. The adapter never asks it to, but it cannot reduce what the token allows.
- NetBird decides what "online" means. A device can be online and still not answer.

## Test

```sh
python3 -B -m unittest discover -s examples/netbird-mcp -v
```

Run as a normal user from the repository root. The tests use a stand-in client and made-up devices.
