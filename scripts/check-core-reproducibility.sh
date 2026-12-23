#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Offline development qualification only; no production package or signature.
set -euo pipefail
umask 077
test "$(uname -s)" = Linux
test "$(uname -m)" = x86_64
cd "$(git rev-parse --show-toplevel)"
revision=$(git rev-parse HEAD)
tree=$(git rev-parse HEAD:examples/mesh-core-go)
recovery_tree=$(git rev-parse HEAD:examples/worker-recovery)
git diff --quiet HEAD -- examples/mesh-core-go examples/worker-recovery LICENSE
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
export GOENV=off GOTOOLCHAIN=local GOWORK=off GOPROXY=off GOSUMDB=off GOFLAGS=
export GOOS=linux GOARCH=amd64 CGO_ENABLED=0
printf 'Source revision: %s\nModule tree: %s\nRecovery tree: %s\n' "$revision" "$tree" "$recovery_tree"
go version
for n in one two; do
  mkdir -p "$stage/$n/source"
  git archive "$revision" examples/mesh-core-go examples/worker-recovery LICENSE | tar -x -C "$stage/$n/source"
  (
    cd "$stage/$n/source/examples/mesh-core-go"
    export GOCACHE="$stage/$n/cache" GOMODCACHE="$stage/$n/modules"
    go test -c -mod=readonly -trimpath -buildvcs=false -o "$stage/$n/core.test" .
  )
done
cmp "$stage/one/core.test" "$stage/two/core.test"
sha256sum "$stage/one/core.test" | awk '{print "Fixture binary SHA-256: " $1}'
for n in one two; do
  (cd "$stage/$n/source/examples/mesh-core-go"; "$stage/$n/core.test" -test.count=1)
done
printf 'Independent offline fixture builds and execution passed. Not a release artifact.\n'
