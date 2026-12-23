# gc-netbird

`gc-netbird` is one owner's command-line tool for reading and changing a self-hosted NetBird server through its API. It uses only the Python 3 standard library and only talks to one fixed HTTPS address.

This directory holds the tool, its tests and example files with placeholders. Keep real IDs, addresses and access rules in private operator notes.

## Sign in
Create a NetBird access token with an expiry date, then run these in a private terminal:

```sh
gc-netbird login
gc-netbird auth-check
```

The token is typed at a hidden prompt and saved in a file only the owner can read. `gc-netbird logout --confirm-write` deletes that file. Revoke the token in NetBird as well.

## Read
```sh
gc-netbird resources
gc-netbird doctor
gc-netbird list peers
gc-netbird get policies POLICY_ID --show-data
gc-netbird list peers --output ./peers-private.json
```

Normal output is a short summary and can still include device names and addresses. `--output` saves the full reply to a new private file and never overwrites one.

`gc-netbird local-list peers` reads the server's local database without a token. Use it only when the API is unavailable.

## Change
Test a change first. A dry run checks the file and the path without contacting the server, so it cannot tell whether an ID exists:

```sh
gc-netbird create groups --data-file ./group.json --dry-run
gc-netbird create groups --data-file ./group.json --confirm-write --confirm-network-impact
```

- Updates replace the whole object. Save the original first.
- Deletes also need `--confirm-delete`.
- Creating a setup key needs `--output`, so the key is never printed.
- Files that still contain a `REPLACE_` placeholder are refused.

Changing access rules can cut off your own connection. Have another way in and a saved copy of the old rule before you start.

## Tests
```sh
python3 -m unittest discover -v -s tools/netbird-cli -p 'test_*.py'
```

The tests use made-up data and never contact NetBird.
