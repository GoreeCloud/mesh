# Mesh Gateway — proof of the token-efficient tool surface

Development only. `examples/mesh-gateway-go` tests the planned Mesh Gateway tool surface before a server is written. It has no listener, transport, credentials, model calls or owner access. Release gates are in [#62](https://github.com/GoreeCloud/mesh/issues/62).

**Result:** both goals are met in this first test, the search goal narrowly. When a Claude model wrote the search text, word search put the right tool in its top five for 77 of 80 new requests (96 percent), against a goal of 95 percent. With people's own wording it managed 41 of the same 80 (51 percent). Search therefore depends on the client model rewriting the request, which AI clients do and a plain search box does not.

## What was measured

The catalog has 151 real tool definitions: 97 from GitHub's MCP server, 45 from seven public reference servers, and nine from Mesh's OpenCloud adapter draft.

| Measure, in `o200k_base` tokens | Result | Limit |
| --- | --- | --- |
| Fixed menu of five tools | 325 | 500 |
| `find` reply with up to five results | 103 average, 141 highest | 150 |
| Full definition of one tool, when needed | 204 average, 1,570 highest | none set |
| All 151 definitions listed directly | 30,502 | for comparison |
| GitHub's 97 definitions listed directly | 24,997 | for comparison |

`cl100k_base` gives 313 for the menu and 29,353 for the full catalog.

These counts cover tool definitions and search replies. They leave out the calls themselves, their results and each client's own wrapper text. They use two OpenAI vocabularies. Claude's tokenizer is not published, so its counts are still unknown. A client that already loads tools on demand will save less than the full difference.

**Small sets should be listed directly.** Three of the nine services cost less on their own than the menu: `fetch` at 227 tokens, `time` at 239 and `sqlite` at 277. The Gateway needs the direct-listing fallback in the plan.

**One line is often enough.** For 125 of 151 tools, the one-line form shows every required input. The rest are marked `[spec]`.

## Search accuracy

| Questions | Search text | Right tool first | Right tool in top five |
| --- | --- | --- | --- |
| Tuning, 36 answerable | Person's words | 13 | 33 |
| Held out, 54 answerable | Person's words | 23 | 40 |
| Fresh, 80 answerable | Person's words | 20 | 41 |
| Fresh, 80 answerable | Written by a Claude model | 65 | 77 |

The word list was chosen from the tuning questions and then frozen. The search code did not change between any of the scored rows.

### How the fresh test was run

1. Eighty tools were drawn at random from the catalog, and one request was written for each. Ten more requests have no suitable tool.
2. The requests and accepted answers were committed as `955e145` before any model saw them.
3. A separate Claude agent received the `find` definition and the requests, and wrote one search for each. It used no tools and reported seeing only its own file tools, so the catalog was not visible to it. The environment did not report which Claude model it ran.
4. Its 90 searches are in `testdata/fresh_queries.json`, unedited.

The three misses were storing a relationship in memory, a branch protection rule (GitHub calls it a ruleset), and a file's modification time on OpenCloud. In each case the tool's own text uses different words.

### Limits

- This was one run with one model. With 80 requests, the 95 percent confidence range is about 90 to 99 percent, so the true rate could be below the goal.
- The requests are invented, and the author of the search code wrote them. Random tool choice reduces that bias but does not remove it.
- The model had one attempt per request. A real client can search again.
- Choosing correctly from the five results and finishing the task were not tested.
- The weak-match warning is not reliable. On the model's searches it caught 5 of 10 requests that no tool could serve, and appeared on 4 of 80 that had one. Do not use it to block or approve anything.

## Decision

Start the first private Gateway with word search alone. It needs no model, no download and no outside service. An embedding model is not justified by these results. Revisit that if real use falls below 95 percent, or if people will search directly without an AI client.

## Next steps

1. Raise or redesign the Mesh Core registry limit. It holds 128 entries, and this modest catalog already has 151.
2. Move the OpenCloud adapter out of #61 and update it to the 2026-07-28 protocol.
3. Test the whole path: search, choose, read and answer, using more than one client model.
4. Let an adapter's owner add reviewed search words to a tool, such as "branch protection" for a ruleset.
5. Replace the weak-match warning or remove it.
6. Count tokens with each target client's own tokenizer.

Step 2 is done for reading, in [`examples/opencloud-mcp`](../examples/opencloud-mcp/README.md). Writing stays in #61.

All question sets now have known results. Write new ones before any further tuning.

## Safety properties tested

- A missing policy denies every tool.
- Permission is applied before ranking. With GitHub denied, results for the first 100 questions are identical to those from a catalog that never contained it, so scores and warnings do not reveal hidden tools.
- Tool text is untrusted. Names are restricted, and descriptions are cut to one bounded line with control and direction characters removed, so a description cannot forge another result line.
- The menu is identical for every request, and `act` is the only tool not marked read-only.

A description can still contain persuasive words within its line. The plan therefore shows only definitions that have been approved and pinned. Pinning is not implemented here. The `app` filter in the menu is not implemented either.

## Existing drafts

| Draft | Finding | Recommendation |
| --- | --- | --- |
| [#61](https://github.com/GoreeCloud/mesh/pull/61) | Its dispatcher requires the 2025-06-18 handshake, which the protocol floor rules out. Its registry overlaps Mesh Core. Its OpenCloud adapter, service summaries and approval fixtures are not on main and are still useful | Do not merge whole. Move the OpenCloud adapter to its own change, updated to 2026-07-28, for the first private Gateway. Keep the draft open until each useful part has moved |
| [#111](https://github.com/GoreeCloud/mesh/pull/111) | Runs model-written code in Cloudflare Dynamic Workers, which need a paid plan, and uses the older MCP handler. Its exact read allowlist, call limit and blocked network access are good patterns | Keep as reference for the later script mode. Do not use it as the Gateway base |

The merged [stateless request fixture](mcp-modern-stateless-fixture.md) is the right protocol starting point. Neither draft was changed or closed.

## Comparable gateways

Selected source files were read, not whole projects.

| Project | Source read | Useful | Avoid |
| --- | --- | --- | --- |
| [mcpproxy-go](https://github.com/smart-mcp-proxy/mcpproxy-go), MIT, `cf9189b` | Search ranking, tool hashing, benchmark notes | Pins the description, schemas and safety hints. Each hashed field carries its length, so fields cannot run together | Its benchmark reports 2,625 tokens for its own menu, against 1,730 for 45 tools listed without schemas |
| [ToolHive](https://github.com/stacklok/toolhive), Apache-2.0, `fb2685d` | Tool optimizer, token metrics | Two tools, with word search and optional embeddings combined | The savings function that was read compares matched tools with the full set, without adding the two-tool menu. Mesh counts the menu |

No code was copied from either project. Test data taken from others is listed in the [third-party notices](../examples/mesh-gateway-go/THIRD_PARTY_NOTICES.md).

## Rollback

Remove `examples/mesh-gateway-go`, its step in `synthetic-fixture.yml`, and this page. Nothing else depends on them.
