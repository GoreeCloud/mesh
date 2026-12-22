# Mesh Gateway proof (development only)

The top-level package holds the five-tool surface and search. It has no listener, transport, credentials or owner calls, and a search result is never permission to run anything.

[`server`](server/README.md) uses it to run a private, read-only Gateway over stdio, or over HTTP for one signed-in person.

Results, limits and next steps are in [docs/mesh-gateway-u0-proof.md](../../docs/mesh-gateway-u0-proof.md).

| File | Purpose |
| --- | --- |
| `menu.json` | The fixed client-facing tools: `find`, `spec`, `read`, `act`, `more` |
| `finder.go` | Permission filter, then word search. A nil policy denies everything |
| `vocabulary.go` | Word expansions, chosen with the tuning questions only |
| `signature.go` | One-line tool signatures from untrusted definitions |
| `tokens.go` | Token counter for two published OpenAI vocabularies |
| `testdata/questions.json` | 100 invented requests: 40 for tuning, 60 held out |
| `testdata/fresh.json` | 90 newer requests, committed before a model saw them |
| `testdata/fresh_queries.json` | The search text a Claude model wrote for those 90, unedited |
| `testdata/measured.json` | Recorded results, tied by digest to the measured text |

## Commands

```sh
go test -race ./...                                  # offline, no downloads
MESH_TOKENIZER_DIR=/path/to/ranks go test ./...      # also recount every token
go run ./cmd/bench /path/to/o200k_base.tiktoken /path/to/cl100k_base.tiktoken
python3 build_catalog.py GITHUB_MCP_SERVER MCPPROXY_GO   # rebuild the catalog from pinned checkouts
```

The rank files are not stored here. `tokens.go` accepts only the two published files, checked by SHA-256.

CI does not count tokens. It checks that the menu, catalog, questions and search replies still match the text that was measured, so any change needs a new measurement.

Do not change `vocabulary.go` or the ranking to fit questions that have already been scored. Write new ones first.
