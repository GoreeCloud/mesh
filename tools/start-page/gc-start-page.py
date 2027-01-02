#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Keep a short start page in step with the long rule files that it sums up.

`check` only reads. `update` refreshes the revisions and checksums on the page.
It refuses while a search phrase is broken or a rule that the page restates has
changed, because only a reader can tell whether the summary is still right.
"""
import argparse
import datetime
import fcntl
import hashlib
import json
import os
import pathlib
import re
import stat
import subprocess
import sys
import tempfile

LIMIT = 9000  # Mesh returns a section of up to this many characters in one call
KEEP = 10  # copies of earlier pages
CONTROL = re.compile(r"^\| (?:Internal document revision|External document version|Last edited) \|.*$", re.M)
REVISION = re.compile(r"^\| Internal document revision \| rev\.(\d+) \|$", re.M)
STAMP = re.compile(r"^Internal document revision: rev\.(\d+)\. External version: (\S+)\. Last edited: (\S+)\.$", re.M)


class Failed(Exception):
    """The check could not be done. The message holds no file text."""


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def place(text, phrase):
    """The line that holds a phrase, whatever its letter case. None unless exactly one place holds it."""
    low, want = text.lower(), phrase.lower()
    return text.count("\n", 0, low.index(want)) if want and low.count(want) == 1 else None


def section(text, phrase):
    """A heading's own text up to the next heading, or the one line that holds the phrase."""
    at = place(text, phrase)
    if at is None:
        return None
    lines = text.split("\n")
    if not re.match(r"#{1,6} ", lines[at]):
        return lines[at]
    end = at + 1
    while end < len(lines) and not re.match(r"#{1,6} ", lines[end]):
        end += 1
    return "\n".join(lines[at:end])


def tables(text):
    """Every table row of two cells, in order."""
    return re.findall(r"^\| ([^|\n]+?) \| ([^|\n]+?) \|$", text, re.M)


class Config:
    KEYS = {"client", "page", "sources", "index", "state"}
    OPTIONAL = {"tasks"}

    def __init__(self, path):
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise Failed("the settings file must be yours, and nobody else may change it")
        d = json.loads(pathlib.Path(path).read_text())
        if type(d) is not dict or set(d) - self.OPTIONAL != self.KEYS or set(d["index"]) != {"path", "covers", "every_task", "other_names"}:
            raise Failed("the settings file has missing or unknown settings")
        self.client, self.page = d["client"], d["page"]
        self.sources, self.index, self.state = d["sources"], d["index"], pathlib.Path(d["state"])
        self.tasks = d.get("tasks")
        paths = [self.page, self.index["path"], *self.sources, *([self.tasks] if "tasks" in d else [])]
        if any(type(p) is not str or not p or any(x in ("", ".", "..") for x in p.split("/")) for p in paths) or len(set(paths)) != len(paths):
            raise Failed("a document path is not acceptable")
        if not all(type(v) is list and v for v in self.sources.values()) or self.index["covers"] not in self.sources:
            raise Failed("every source needs its every-task phrases, and the index must cover one source")
        if not os.path.isabs(self.client) or not self.state.is_absolute():
            raise Failed("the client and the state folder need absolute paths")


class Store:
    """Guarded reads and one kind of write through the owner's own client."""

    def __init__(self, config):
        self.client, self.base = config.client, None

    def run(self, *args):
        try:
            r = subprocess.run([self.client, *args], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=90, check=False)
        except (OSError, subprocess.TimeoutExpired):
            raise Failed("the document client did not run") from None
        if r.returncode:
            raise Failed("the document client reported an error")
        return r.stdout

    def path(self, name, work):
        if self.base is None:
            out = work / "drives"
            self.run("api", "drive", "GET", "/graph/v1.0/me/drives", "--output", str(out))
            spaces = [d["id"] for d in json.loads(out.read_text())["value"] if d.get("driveType") == "personal"]
            if len(spaces) != 1:
                raise Failed("the document store was not found")
            self.base = f"/dav/spaces/{spaces[0]}"
        return f"{self.base}/{name}"

    def read(self, name):
        with tempfile.TemporaryDirectory(prefix="start-page-") as temp:
            work = pathlib.Path(temp)
            meta = json.loads(self.run("transfer", "drive", "snapshot", "--path", self.path(name, work), "--output", str(work / "file")))
            data = (work / "file").read_bytes()
        if hashlib.sha256(data).hexdigest() != meta["sha256"]:
            raise Failed(f"{name} changed while it was read")
        return data.decode("utf-8"), meta

    def replace(self, name, text, meta, backup):
        with tempfile.TemporaryDirectory(prefix="start-page-") as temp:
            work = pathlib.Path(temp)
            (work / "new").write_text(text, encoding="utf-8")
            self.run("transfer", "drive", "replace", "--path", self.path(name, work), "--input", str(work / "new"), "--backup", str(backup),
                     "--expected-etag", meta["etag"], "--expected-id", meta["file_id"], "--confirm-write")
        if self.read(name)[0] != text:
            raise Failed(f"{name} was not saved as written")


class Page:
    def __init__(self, config, store):
        self.config = config
        self.text, self.meta = store.read(config.page)
        self.sources = {name: store.read(name)[0] for name in config.sources}
        self.index = store.read(config.index["path"])[0]
        self.tasks = store.read(config.tasks)[0] if config.tasks else None

    def facts(self):
        """The revision and checksum of every source as it is now."""
        out = {}
        for name, text in self.sources.items():
            found = REVISION.findall(text)
            if len(found) != 1:
                raise Failed(f"{name} has no single revision number")
            out[name] = found[0], digest(text)[:16]
        return out

    def stated(self):
        return {n: (r, s) for n, r, s in re.findall(r"^\| `([^`|]+)` \| rev\.(\d+) \| `([0-9a-f]{16})` \|$", self.text, re.M)}

    def stale(self):
        now, said = self.facts(), self.stated()
        return [f"{n} is at rev.{now[n][0]}, and the page covers rev.{said[n][0]}" if now[n][0] != said[n][0] else f"{n} changed without a new revision number"
                for n in now if n in said and now[n] != said[n]]

    def rules(self):
        """A checksum of each every-task section, without the lines that change on every save."""
        out = {}
        for name, phrases in self.config.sources.items():
            for phrase in phrases:
                text = section(self.sources[name], phrase)
                out[f"{name}: {phrase}"] = digest(CONTROL.sub("", text)) if text is not None else None
        return out

    @staticmethod
    def form(name, text):
        """What keeps a page from being read in one call or from showing its revision."""
        out, title = [], text.split("\n", 1)[0]
        if not re.fullmatch(r"# \S.*", title) or place(text, title) is None:
            out.append(f"{name} needs one title that occurs nowhere else in it")
        if len(text) > LIMIT:
            out.append(f"{name} has {len(text)} characters, and more than {LIMIT} do not fit in one call")
        if len(STAMP.findall(text)) != 1:
            out.append(f"{name} needs one line with its revision and last edit")
        return out

    @staticmethod
    def rows(text):
        """The search phrases of every task in a table of tasks."""
        return {task: re.findall(r"`([^`]+)`", cell) for task, cell in tables(text) if cell.startswith("`")}

    def problems(self):
        """What a person has to correct on the page or in the index."""
        out = self.form("the page", self.text)
        if set(self.stated()) != set(self.config.sources):
            out.append("the page does not list exactly the files that it covers")
        out += [f"`{k.split(': ', 1)[1]}` does not lead to one place in {k.split(': ', 1)[0]}" for k, v in self.rules().items() if v is None]
        target = self.sources[self.config.index["covers"]]
        rows = self.rows(self.text if self.tasks is None else self.tasks)
        if self.tasks is not None:
            out += self.form("the page of tasks", self.tasks)
            if f"`{self.config.tasks}`" not in self.text:
                out.append("the page does not name the page of tasks")
            if self.rows(self.text):
                out.append("the page has a second table of tasks")
        if not rows:
            out.append("the page has no table of tasks" if self.tasks is None else "the page of tasks has no table")
        for task, phrases in rows.items():
            out += [f"{task}: `{p}` does not lead to one place" for p in phrases if place(target, p) is None]
        return out + self.missing(rows, target)

    def missing(self, rows, target):
        """Sections that the index lists for a task and the page does not."""
        codes = dict(re.findall(r"^\| (\S+) \| `([^`]+)` \|", self.index, re.M))
        lists = {task: [c.strip() for c in cell.split(",")] for task, cell in tables(self.index) if all(c.strip() in codes for c in cell.split(","))}
        every = lists.pop(self.config.index["every_task"], None)
        if not every or not lists:
            return ["the index has no table of tasks"]
        out = []
        for task, wanted in lists.items():
            name = self.config.index["other_names"].get(task, task)
            if name not in rows:
                out.append(f"the index lists the task “{task}”, and the page does not")
                continue
            have = {place(target, p) for p in rows[name]}
            for code in wanted:
                at = place(target, codes[code])
                if at is None:
                    out.append(f"the index phrase for {code} does not lead to one place")
                elif code not in every and at not in have:
                    out.append(f"{name}: the index also lists {code}, `{codes[code]}`")
        return list(dict.fromkeys(out))

    def refreshed(self):
        text = self.text
        for name, (revision, sha) in self.facts().items():
            text = re.sub(rf"^\| `{re.escape(name)}` \| rev\.\d+ \| `[0-9a-f]{{16}}` \|$", f"| `{name}` | rev.{revision} | `{sha}` |", text, count=1, flags=re.M)
        now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        return STAMP.sub(lambda m: f"Internal document revision: rev.{int(m[1]) + 1}. External version: {m[2]}. Last edited: {now}.", text, count=1)


class State:
    """What the page was last compared with. Kept private, next to copies of earlier pages."""

    def __init__(self, folder):
        self.folder, self.file = folder, folder / "reviewed.json"
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = folder.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise Failed("the state folder must be private to you")

    def load(self):
        try:
            d = json.loads(self.file.read_text())
        except FileNotFoundError:
            return {}
        except ValueError:
            raise Failed("the record of the last review is damaged") from None
        return d if type(d) is dict else {}

    def save(self, rules):
        part = self.file.with_suffix(".part")
        part.write_text(json.dumps(rules, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(part, self.file)

    def backup(self):
        for old in sorted(self.folder.glob("page-*.md"))[:-KEEP + 1]:
            old.unlink()
        return self.folder / f"page-{datetime.datetime.now(datetime.timezone.utc):%Y%m%dT%H%M%S%f}.md"


def run(config, store, action, reviewed=False, say=print):
    """0: the page is right. 1: someone has to look at it."""
    state = State(config.state)
    with open(state.folder / "lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Failed("another run is still working") from None
        page = Page(config, store)
        problems, stale, rules, known = page.problems(), page.stale(), page.rules(), state.load()
        changed = [k for k, v in rules.items() if known.get(k) != v]
        for p in problems:
            say("Correct this: " + p)
        if problems:
            return 1
        if changed and not reviewed:
            for k in changed:
                say("Compare this with the page: " + k)
            say("Correct the page where it differs. Then run: update --reviewed")
            return 1
        for s in stale:
            say("Out of date: " + s)
        if action == "check":
            if not stale:
                say("The page is up to date")
            return 1 if stale else 0
        if stale:
            store.replace(config.page, page.refreshed(), page.meta, state.backup())
            again = Page(config, store)
            if again.stale() or again.problems() or again.rules() != rules:
                say("The page was saved, but a file changed at the same moment. Run this again")
                return 1
            say("The page was updated")
        else:
            say("The page is up to date")
        state.save(rules)
        return 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", required=True, help="absolute path of a settings file that only you can change")
    p.add_argument("action", choices=("check", "update"))
    p.add_argument("--reviewed", action="store_true", help="with update: you compared the page with every section that was named")
    a = p.parse_args()
    if os.getuid() == 0 or a.reviewed and a.action != "update":
        p.error("run as a normal user, and use --reviewed only with update")
    os.umask(0o077)
    try:
        config = Config(a.config)
        return run(config, Store(config), a.action, a.reviewed)
    except Failed as e:
        print("Could not check:", e, file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        print("Could not check: a file or setting is not as expected", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
