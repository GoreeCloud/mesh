# OpenCloud read-only MCP adapter (development only)

Gives a private MCP client read access to the files and folders you choose in one OpenCloud personal space. It uses stateless MCP `2026-07-28` over stdio, and Python's standard library only.

It is the read half of the adapter in draft [#61](https://github.com/GoreeCloud/mesh/pull/61), rewritten for the current protocol. It cannot write. A [separate program](#creating-and-editing-records) creates and edits Markdown files.

## Run

You supply your own client, account and paths. Nothing is preset, and nothing works without them.

```sh
python3 opencloud_mcp.py --client /absolute/path/to/client --root MyFolder \
  --allow-path Notes/plan.md --allow-directory Notes
```

| Tool | Result |
| --- | --- |
| `opencloud_allowed_paths` | The exact files and folders this session may read |
| `opencloud_list_directory` | Names in one permitted folder. Listing a folder does not permit reading its files |
| `opencloud_stat` | Revision, size and character count, for files up to 1 MiB |
| `opencloud_read` | Whole text of a file up to 1 MiB. Use it through [Mesh Gateway](../mesh-gateway-go/server/README.md), which returns a preview and searches the rest. A client connected directly receives all of it |
| `opencloud_read_page` | Up to 4,096 characters from an offset, only if the file has not changed since `opencloud_stat` |

## GoreeCloud Drive

For [GoreeCloud Drive](https://github.com/GoreeCloud/drive), name the whole Drive with `--space ID` instead of `--root`, in both programs. The tools are then called `drive_...`, with the same rules and limits, and paths start at the top of that Drive.

```sh
python3 opencloud_mcp.py --client /absolute/path/to/client --space 'MOUNT$SPACE' --allow-path plan.md
```

The client is then asked with `transfer drive` only, never with `api`. It signs in as a program, and its owner lets it into that one Drive under Settings, Programs.

## The client

The adapter does not hold credentials. It runs one program that you already trust, with these fixed commands:

```text
client api opencloud GET /graph/v1.0/me/drives --output FILE
client transfer opencloud list --path DAV_PATH --output FILE
client transfer opencloud snapshot --path DAV_PATH --output FILE
```

`snapshot` must print JSON with `etag`, `file_id`, `size` and `sha256`. The program must be a regular file that you own and that nobody else can change.

## Limits

- The person who starts it is the only permission check. It does not verify Identity tokens, consent or tenants, so do not share it or put it on a network.
- `--allow-path` and `--allow-directory` permit exact files and folders. `--allow-tree FOLDER` permits listing that folder and reading every Markdown (`.md`) file below it, at any depth. New files there become readable at once, so use it only for a folder where you never keep secrets. Other file types still need an exact path, and the root cannot be a tree.
- File text is untrusted. It can contain instructions aimed at an AI, and this adapter does not filter them.
- The current protocol is the only one supported. Older clients receive an error that names it.
- One request runs at a time and up to eight wait. Cancelling a request, or closing input, stops the running client.
- Failures return one fixed message without details.

## Creating and editing records

`opencloud_records_mcp.py` is a second program, so that the reader above stays unable to write. Use it through [Mesh Gateway](../mesh-gateway-go/server/README.md#permitting-changes), which adds sign-in, grants and limits.

```sh
mkdir -m 700 /absolute/path/to/backups
python3 opencloud_records_mcp.py --client /absolute/path/to/client --root MyFolder \
  --write-tree Notes --backups /absolute/path/to/backups
```

| Tool | What it does |
| --- | --- |
| `record_create` | Creates a Markdown file in an existing folder. Refuses if the name is taken, ignoring case |
| `record_edit` | Replaces exact text. Needs the SHA-256 of the version you read, and each old text must occur exactly once |

- It works only on `.md` files below the folders you name, and cannot delete, move, rename or create folders.
- Before an edit it saves the earlier version, with its path, in the backup folder. Nothing removes old backups.
- An edit never overwrites a change by someone else, because the server compares the revision as it writes. Creating a file has no such protection: if two people create the same name in the same moment, one can win silently.
- It refuses text that looks like a private key or a known kind of token. This catches accidents, not every secret.
- If the result is uncertain, it says so. Read the file before trying again.

It adds two fixed commands to the client: `transfer opencloud upload` and `transfer opencloud replace`, each with `--confirm-write`.

## Test

```sh
python3 -B -m unittest discover -s examples/opencloud-mcp -v
```

Run as a normal user from the repository root. The tests use a disposable stand-in client. Set `MCP_SCHEMA` to the official `2026-07-28` `schema.json` to validate every reply as well, which needs `jsonschema`.

Checked by hand on December 22, 2026, outside CI:

- The official Go SDK v1.9.1 connected and read a real OpenCloud folder and two files. A nine-page read matched the file's SHA-256, and an unlisted file was refused.
- The official Python SDK 2.3.0 connected, listed the tools and called `opencloud_stat` against the stand-in client.
