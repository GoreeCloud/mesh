#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Follow the instructions inside a Mesh Gateway download, in an empty home folder,
# and check what must be refused. It makes no lookup and changes nothing else.
#
# Usage: try-mesh-gateway-package.sh VERSION DIR_WITH_DOWNLOAD
set -euo pipefail
fail() { echo "FAILED: $*" >&2; exit 1; }
[ $# -eq 2 ] || fail "usage: try-mesh-gateway-package.sh VERSION DIR_WITH_DOWNLOAD"
name=mesh-gateway-$1-linux-amd64
from=$(cd "$2" && pwd)
revision=$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse HEAD)
home=$(mktemp -d)
trap 'rm -rf "$home"' EXIT
export HOME=$home LC_ALL=C.UTF-8
files() { (cd "$1" && find . -mindepth 1 -printf '%P\n' | sort | tr '\n' ' '); }
umask 0002 # the usual default on many systems: a user's group can change new files

[ "$(files "$from")" = "SHA256SUMS $name.tar.gz " ] || fail "unexpected files beside the download"
(cd "$from" && sha256sum -c SHA256SUMS) || fail "the checksum is wrong"
tar -xzf "$from/$name.tar.gz" -C "$home"
want="LICENSE LICENSE-Go.txt README.md mesh-gateway opencloud_mcp.py public_lookups_mcp.py server_status_mcp.py"
[ "$(files "$home/$name")" = "$want " ] || fail "unexpected files in the download"

# Run each command block from the instructions, except connecting an AI app.
blocks=$(python3 -I - "$home/$name/README.md" "$home" <<'PY'
import pathlib, re, sys, textwrap
found = [textwrap.dedent(b) for b in re.findall(r"^ *```sh\n(.*?)^ *```$", pathlib.Path(sys.argv[1]).read_text("utf-8"), re.S | re.M)]
keep = [b for b in found if "claude mcp add" not in b]
for n, b in enumerate(keep, 1):
    pathlib.Path(sys.argv[2], f"step{n}.sh").write_text("set -eu\n" + b.replace("claude mcp remove mesh -s user\n", ""), "utf-8")
print(len(found), len(keep))
PY
)
[ "$blocks" = "5 4" ] || fail "the instructions changed; update this test"
step() { (cd "$home/$name" && bash "$home/step$1.sh" 2>&1); }

about=$(step 1)
[ "$(sed -n 1p <<< "$about")" = "mesh-gateway $1" ] || fail "wrong version: $about"
[ "$(sed -n 2p <<< "$about")" = "revision $revision" ] || fail "wrong revision: $about"
step 2
review=$(step 3)
grep -q '"package_info": "[0-9a-f]\{64\}"  new$' <<< "$review" || fail "review: $review"

gateway=$home/.local/bin/mesh-gateway
config=$home/.config/mesh-gateway/config.json
ask() { # method params -> the reply
  python3 -I - "$gateway" "$config" "$1" "$2" <<'PY'
import json, subprocess, sys
gateway, config, method, params = sys.argv[1:]
meta = {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {}}
p = subprocess.Popen([gateway, "-config", config], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": {**json.loads(params), "_meta": meta}}) + "\n")
p.stdin.flush()
print(p.stdout.readline())
p.stdin.close()
sys.exit(p.wait(20))
PY
}
find='{"name":"find","arguments":{"q":"package version"}}'
menu=$(ask tools/list '{}')
python3 -I - "$menu" <<'CHECKMENU'
import json, sys
names = [t["name"] for t in json.loads(sys.argv[1])["result"]["tools"]]
assert names == ["find", "spec", "read", "more"], names
CHECKMENU
grep -q '"Unknown tool"' <<< "$(ask tools/call '{"name":"act","arguments":{"id":"lookup.package_info"}}')" || fail "direct action was not refused"
# The shipped profile must refuse extra modes before starting any service.
if "$gateway" -config "$config" -http > "$home/profile.log" 2>&1; then fail "HTTP mode worked"; fi
grep -q 'Alpha download supports local read-only use only' "$home/profile.log" || fail "wrong HTTP refusal"
cp -p "$config" "$home/config.keep"
for field in grants_file changes; do
  python3 -I - "$config" "$field" <<'CHECKPROFILE'
import json, pathlib, sys
p = pathlib.Path(sys.argv[1])
c = json.loads(p.read_text())
if sys.argv[2] == "grants_file":
    c["grants_file"] = "unused.json"
else:
    c["services"][0]["changes"] = {"write_note": {"digest": "0"*64, "approval": "phone"}}
p.write_text(json.dumps(c))
CHECKPROFILE
  if "$gateway" -config "$config" -review > "$home/profile.log" 2>&1; then fail "accepted $field"; fi
  grep -q 'Alpha download supports local read-only use only' "$home/profile.log" || fail "wrong $field refusal"
  cp -p "$home/config.keep" "$config"
done
if grep -q 'lookup\.package_info' <<< "$(ask tools/call "$find")"; then fail "a tool worked before it was permitted"; fi

digest=$(sed -n 's/.*"package_info": "\([0-9a-f]*\)".*/\1/p' <<< "$review")
sed -i "s/\"tools\": {}/\"tools\": {\"package_info\": \"$digest\"}/" "$config"
grep -q '"package_info": .*  permitted$' <<< "$(step 3)" || fail "the permitted tool is not shown as permitted"
grep -q 'lookup\.package_info' <<< "$(ask tools/call "$find")" || fail "the permitted tool cannot be found"

app=$home/.local/share/mesh-gateway/public_lookups_mcp.py
cp -p "$app" "$home/app.keep"
sed -i 's/Look up a software package/Look up any software package/' "$app"
cmp -s "$app" "$home/app.keep" && fail "the test could not change the app"
if grep -q 'lookup\.package_info' <<< "$(ask tools/call "$find")"; then fail "a changed tool still worked"; fi
cp -p "$home/app.keep" "$app"

for file in "$config" "$app"; do
  chmod g+w "$file"
  if "$gateway" -config "$config" -review > /dev/null 2>&1; then fail "it accepted $file, which others can change"; fi
  chmod g-w "$file"
done
"$gateway" -config "$config" -review > /dev/null || fail "it does not work again after the refusals"

step 4
[ -z "$(find "$home/.local" "$home/.config" -type f)" ] || fail "files are left after removal"
echo "The download works as its instructions say, and refuses what it must."
