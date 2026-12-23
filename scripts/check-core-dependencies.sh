#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Inventory for the Go development fixture; not a complete runtime SBOM.
set -euo pipefail
umask 077
cd "$(git rev-parse --show-toplevel)"
revision=$(git rev-parse HEAD)
git diff --quiet HEAD -- examples/mesh-core-go
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
git archive "$revision" examples/mesh-core-go | tar -x -C "$stage"
cd "$stage/examples/mesh-core-go"
export GOENV=off GOTOOLCHAIN=local GOWORK=off GOPROXY=off GOSUMDB=off GOFLAGS=
export GOOS=linux GOARCH=amd64 CGO_ENABLED=0
export GOCACHE="$stage/cache" GOMODCACHE="$stage/modules"
module=$(go list -mod=readonly -m all)
test "$module" = github.com/GoreeCloud/mesh/examples/mesh-core-go
go list -mod=readonly -deps -test -f '{{if .Standard}}{{.ImportPath}}{{end}}' . |
  LC_ALL=C sed '/^$/d' | LC_ALL=C sort -u > "$stage/standard-packages.txt"
test -s "$stage/standard-packages.txt"
printf 'Source revision: %s\nGo module: %s\n' "$revision" "$module"
go version
printf 'Target: %s/%s; cgo=%s\n' "$(go env GOOS)" "$(go env GOARCH)" "$(go env CGO_ENABLED)"
printf 'External Go modules: 0\nStandard-library packages (including tests):\n'
cat "$stage/standard-packages.txt"
sha256sum "$stage/standard-packages.txt" | awk '{print "Standard package inventory SHA-256: " $1}'
python3 -I -B -c 'import platform, sqlite3; print("Python runtime:", platform.python_version()); print("SQLite runtime:", sqlite3.sqlite_version)'
printf 'Scoped dependency inventory only; no full SBOM, vulnerability or signing claim.\n'
