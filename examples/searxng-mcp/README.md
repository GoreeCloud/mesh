# SearXNG web search MCP adapter (development only)

Lets a private MCP client search the web through your own [SearXNG](https://docs.searxng.org/). It uses stateless MCP `2026-07-28` over stdio, and Python's standard library only.

**Searches leave your network.** SearXNG hides who is asking, but it sends the words to outside search engines. Do not put private details in a search.

## The one tool

`web_search` takes `query`, up to 200 characters. It returns up to 8 results, each with a title, an address and an extract of up to 240 characters. A `note` says how many search engines did not answer.

## Set up

The adapter runs a search client that you already use. It must accept `search searxng --query-file FILE --output FILE --confirm-upstream` and save SearXNG's JSON reply.

1. Write a settings file that only you can change: `{"client": "/absolute/path/to/client"}`
2. Run it, or give this command to [Mesh Gateway](../mesh-gateway-go/server/README.md):

   ```sh
   python3 searxng_mcp.py --config /absolute/path/to/settings.json
   ```

It shares code with the [OpenCloud](../opencloud-mcp/README.md) and [server status](../server-status-mcp/README.md) adapters. When you install a copy, put `opencloud_mcp.py` and `server_status_mcp.py` in the same folder.

## What it enforces

- **One fixed command**, with a time limit. The words travel in a private temporary file, never on the command line, and are deleted afterwards.
- **Web addresses only.** Other kinds of links are dropped, and so are images and trackers in the reply.
- **Plain text.** Control and other invisible characters are removed.

## Limits

- The person who starts it is the only permission check. Do not share it or put it on a network.
- Result text is written by strangers. A client must treat it as data and never follow instructions in it.
- SearXNG or its web server may keep a log of searches. That is up to your setup.

## Test

```sh
python3 -B -m unittest discover -s examples/searxng-mcp -v
```

Run as a normal user from the repository root. The tests use a stand-in client and made-up results. Nothing is searched.
