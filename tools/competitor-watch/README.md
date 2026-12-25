# Competitor watch tool (development only)

Checks once a day what the competitors of each of your products released, and keeps the ideas worth building. It uses Python's standard library only.

A script does the daily fetching, so it costs no AI tokens. A person or an AI assistant then reads only what is new and decides what is worth proposing.

## What it does

| Command | Result |
| --- | --- |
| `check` | Asks every competitor's public release feed for news. Run this from a timer |
| `status` | Says whether every product was really checked in the last day, and names projects without competitors |
| `news` | Lists releases that nobody has looked at yet |
| `reviewed` | Marks the releases of the last list as looked at |
| `propose` | Adds one idea to `COMPETITOR WATCH.md` in the product's own project folder |

**An idea is never an approved plan.** The tool adds a row with the status "Proposed". It does not build, install or approve anything.

`check` and `status` exit with 1 when a product had no competitor answer in the last 26 hours, so that a failed day is visible. Exit code 2 means that the tool could not do its work.

## Set up

Copy [settings.example.json](settings.example.json) to a file that only you can change, then edit it. `client` is your document client, such as [gc-services](../remote-service-cli/README.md). It must support `api opencloud GET` and `transfer opencloud` with `list`, `snapshot`, `replace`, `upload` and `mkdir`. `projects` is the folder that holds one folder for each product.

Name each competitor with one of these:

| Address | Where it looks |
| --- | --- |
| `github:owner/repository` | The project's public release feed |
| `appstore:123456789` | The app's public listing in Apple's US store |
| `feed:https://example.com/feed.xml` | An Atom or RSS feed that the competitor publishes |

Then run:

```sh
python3 gc-competitor-watch.py --config /absolute/path/to/settings.json check
```

The first look at a competitor keeps only its newest release. After that, every new release counts as news.

## Safeguards

- It only reads feeds that are meant for programs, one at a time and with a pause.
- Release notes are untrusted. Markup and control characters are removed, large answers and feeds with a document type are refused, and a redirect may not leave the site.
- `propose` accepts only a link that this tool fetched from that competitor, so an idea cannot cite a release that does not exist.
- It writes to one kind of document only, checks its revision tag, keeps a copy of the earlier text and reads the result back. A document that someone restructured is left alone.

## Limits

- It sees releases, not everything that a competitor does. Look at reviews, complaints and issue trackers when you plan a feature.
- Store listings often say only "bug fixes".
- A competitor without published releases counts as a problem, not as quiet. Name another feed for it, such as its tags or blog.
- Copy ideas, not code, text or artwork. Check the license before you reuse source.

## Test

```sh
python3 -B tools/competitor-watch/test_gc_competitor_watch.py
```

The tests use a stand-in client and made-up feeds.
