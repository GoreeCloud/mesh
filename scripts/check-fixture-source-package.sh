#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Development source archive qualification, not a runtime release.
set -euo pipefail
umask 077
cd "$(git rev-parse --show-toplevel)"
revision=$(git rev-parse HEAD)
paths=(LICENSE examples/mesh-core-go examples/worker-recovery)
git diff --quiet HEAD -- "${paths[@]}"
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
for n in one two; do
  git archive --format=tar --prefix=mesh-development-fixture/ "$revision" "${paths[@]}" > "$stage/$n.tar"
  test "$(git get-tar-commit-id < "$stage/$n.tar")" = "$revision"
done
cmp "$stage/one.tar" "$stage/two.tar"
python3 -I -B - "$revision" "$stage/one.tar" "${paths[@]}" <<'PY'
import pathlib
import subprocess
import sys
import tarfile

revision, archive, *paths = sys.argv[1:]
prefix = "mesh-development-fixture/"
raw = subprocess.check_output(["git", "ls-tree", "-r", "-z", revision, "--", *paths])
expected = {}
for entry in raw.split(b"\0"):
    if not entry:
        continue
    meta, path = entry.split(b"\t", 1)
    mode, kind, oid = meta.decode("ascii").split()
    if kind != "blob" or mode not in {"100644", "100755"}:
        raise SystemExit("Unsupported tracked entry")
    expected[prefix + path.decode("utf-8")] = (oid, mode)
if not expected or prefix + "LICENSE" not in expected:
    raise SystemExit("Missing source or license")
allowed_dirs = {str(parent) for name in expected
                for parent in pathlib.PurePosixPath(name).parents
                if str(parent) != "."}
seen = set()
dirs = set()
with tarfile.open(archive, "r:") as bundle:
    for member in bundle:
        name = member.name
        if member.isdir():
            if name not in allowed_dirs or name in dirs:
                raise SystemExit("Unexpected directory")
            dirs.add(name)
            continue
        if not member.isfile() or name not in expected or name in seen:
            raise SystemExit("Unexpected or duplicate archive entry")
        oid, mode = expected[name]
        content = subprocess.check_output(["git", "cat-file", "blob", oid])
        if member.size != len(content) or bundle.extractfile(member).read() != content:
            raise SystemExit("Archive content mismatch")
        if bool(member.mode & 0o111) != (mode == "100755"):
            raise SystemExit("Archive executable mode mismatch")
        seen.add(name)
if seen != expected.keys():
    raise SystemExit("Incomplete archive")
print(f"Verified {len(seen)} tracked files and license against immutable Git blobs")
PY
printf 'Source revision: %s\n' "$revision"
git --version
sha256sum "$stage/one.tar" | awk '{print "Development source archive SHA-256: " $1}'
printf 'Identical development source archives verified. No artifact published.\n'
