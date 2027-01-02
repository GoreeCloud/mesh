# Start page tool (development only)

Keeps a short start page in step with the long rule files that it sums up. AI assistants then read one page instead of every rule file. It uses Python's standard library only.

The page lists each rule file with its revision and checksum. When a rule file changes, the checksum no longer matches, and assistants fall back to the longer reading until the page is updated.

## What it does

| Command | Result |
| --- | --- |
| `check` | Reads the files and says what is out of date. Changes nothing |
| `update` | Refreshes revisions and checksums, but only when that is safe |
| `update --reviewed` | The same, after you compared the page with every section that was named |

**It never decides that a summary is still right.** If a rule that the page restates has changed, it names the section and stops. A person or assistant compares the two, corrects the page, and then runs `update --reviewed`.

It also stops when:

- a search phrase no longer leads to exactly one place, whatever its letter case
- the index lists a task or section that the page does not
- a page is longer than 9,000 characters, which is what [Mesh Gateway](../../examples/mesh-gateway-go/server/README.md) returns in one call
- a file changes while it works

The exit code is 0 when the page is right, 1 when someone has to look at it, and 2 when it could not check.

## Set up

It works through a document client that you already use, such as [gc-services](../remote-service-cli/README.md). The client must support `api drive GET` and `transfer drive snapshot` and `replace`.

Copy [settings.example.json](settings.example.json) to a file that only you can change, then edit it:

- `sources` lists each rule file, with the phrases of the sections that apply to every task. The page must restate those.
- `index` names the file that lists sections by task, and the rule file that it covers. `every_task` is its row for every task. `other_names` maps a task to its name on the page when the two differ.
- `tasks` is optional. It names a second page that holds the table of tasks, for when one page has no room for both. The start page must then name that page between backticks and have no table of tasks of its own. Both pages have the same size limit. The tool checks the second page and never writes to it.
- `state` is a private folder. It holds a checksum of each reviewed section and the last ten pages.

Then compare the page with every section once, and run:

```sh
python3 gc-start-page.py --config /absolute/path/to/settings.json update --reviewed
```

## Limits

- It cannot tell whether you really compared the text. `--reviewed` is your word.
- It checks that the page is complete against the index, not that the index is complete.
- Saving is guarded by the page's revision tag, but two different files cannot be changed as one step.

## Test

```sh
python3 -B tools/start-page/test_gc_start_page.py
```

The tests use a stand-in client and made-up documents.
