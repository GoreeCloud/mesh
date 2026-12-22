# Mesh Gateway — proof of the token-efficient tool surface

Development only. `examples/mesh-gateway-go` tests the planned Mesh Gateway tool surface before a server is written. It has no listener, transport, credentials, model calls or owner access. Release gates are in [#62](https://github.com/GoreeCloud/mesh/issues/62).

**Result:** the token goal is met. The search goal is not: word search found the right tool in its top five for 40 of 54 held-out requests (74 percent), against a goal of 95 percent.

## What was measured

The catalog has 151 real tool definitions: 97 from GitHub's MCP server, 45 from seven public reference servers, and nine from Mesh's OpenCloud adapter draft.

| Measure, in `o200k_base` tokens | Result | Limit |
| --- | --- | --- |
| Fixed menu of five tools | 325 | 500 |
| `find` reply with up to five results | 99 average, 127 highest | 150 |
| Full definition of one tool, when needed | 204 average, 1,570 highest | none set |
| All 151 definitions listed directly | 30,502 | for comparison |
| GitHub's 97 definitions listed directly | 24,997 | for comparison |

`cl100k_base` gives 313 for the menu and 29,353 for the full catalog.

These counts cover tool definitions and search replies. They leave out the calls themselves, their results and each client's own wrapper text. They use two OpenAI vocabularies. Claude's tokenizer is not published, so its counts are still unknown. A client that already loads tools on demand will save less than the full difference.

**Small sets should be listed directly.** Three of the nine services cost less on their own than the menu: `fetch` at 227 tokens, `time` at 239 and `sqlite` at 277. The Gateway needs the direct-listing fallback in the plan.

**One line is often enough.** For 125 of 151 tools, the one-line form shows every required input. The rest are marked `[spec]`.

## Search accuracy

| Questions | Right tool first | Right tool in top five |
| --- | --- | --- |
| Tuning, 36 answerable | 13 | 33 |
| Held out, 54 answerable | 23 | 40 |

The word list was chosen from the tuning questions, frozen, and then scored once on the held-out questions. The gap between the two rows shows that hand-picked words do not generalize.

The weak-match warning caught all six held-out requests that no tool could serve, such as ordering a pizza. It also appeared on 12 of 54 requests that did have a tool, so it is too noisy to act on by itself.

Limits of this test:

- The questions are invented, and one author wrote both the questions and the search code. Real requests may score differently.
- Questions were passed to search exactly as a person would say them. An AI client normally rewrites a request first, which may help. That was not tested.
- Finding the right tool is not the same as finishing the task. Task success was not tested.

The misses are mostly differences in meaning, such as "make my own copy" for `fork_repository`. More hand-written words will not fix that reliably.

## Next steps

1. Let an actual client model write the search text, and score a fresh question set.
2. If that is still under 95 percent, compare a small local embedding model combined with word search. Record its size, license, memory use and offline behavior.
3. Replace the held-out questions before any further tuning, since their results are now known.
4. Count tokens with each target client's own tokenizer.
5. Raise or redesign the Mesh Core registry limit. It holds 128 entries, and this modest catalog already has 151.

## Safety properties tested

- A missing policy denies every tool.
- Permission is applied before ranking. With GitHub denied, all 100 results are identical to those from a catalog that never contained it, so scores and warnings do not reveal hidden tools.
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
