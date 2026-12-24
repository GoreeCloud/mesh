#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Build the Mesh Gateway download from the exact revision that is checked out.
# The same revision gives the same bytes on every machine. It publishes nothing.
#
# Usage: package-mesh-gateway.sh VERSION OUTPUT_DIR
set -euo pipefail
fail() { echo "package-mesh-gateway: $*" >&2; exit 1; }

[ $# -eq 2 ] || fail "usage: package-mesh-gateway.sh VERSION OUTPUT_DIR"
version=$1
out=$(realpath -m "$2")
go_release=go1.27.5
[[ $version =~ ^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-(alpha|beta|rc|ci)\.[1-9][0-9]*)?$ ]] || fail "the version must look like 0.1.0-alpha.1"
[ ! -e "$out" ] || fail "$out already exists"
cd "$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --show-toplevel)"
[ -z "$(git status --porcelain)" ] || fail "commit or remove local changes first"
export GOTOOLCHAIN=local GOPROXY=off GOWORK=off GOFLAGS=-mod=readonly GOOS=linux GOARCH=amd64 GOAMD64=v1 CGO_ENABLED=0
[ "$(go env GOVERSION)" = "$go_release" ] || fail "it needs $go_release exactly, not $(go env GOVERSION)"

umask 022
name=mesh-gateway-$version-linux-amd64
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
mkdir "$stage/$name"
go -C examples/mesh-gateway-go build -buildvcs=true -trimpath \
  -ldflags "-X github.com/GoreeCloud/mesh/examples/mesh-gateway-go/server.Release=$version" \
  -o "$stage/$name/mesh-gateway" ./cmd/mesh-gateway
install -m 644 examples/public-lookups-mcp/public_lookups_mcp.py examples/opencloud-mcp/opencloud_mcp.py \
  examples/server-status-mcp/server_status_mcp.py LICENSE "$stage/$name/"
install -m 644 examples/mesh-gateway-go/release/README.md "$stage/$name/README.md"
# The program contains parts of the Go standard library, whose license asks for its notice.
install -m 644 "$(go env GOROOT)/LICENSE" "$stage/$name/LICENSE-Go.txt"
chmod 755 "$stage/$name/mesh-gateway"

mkdir -p "$out"
LC_ALL=C tar --sort=name --format=ustar --mtime="@$(git log -1 --format=%ct)" --owner=0 --group=0 --numeric-owner \
  -C "$stage" -cf - "$name" | gzip -9n > "$out/$name.tar.gz"
(cd "$out" && sha256sum "$name.tar.gz" > SHA256SUMS)
echo "revision $(git rev-parse HEAD)"
cat "$out/SHA256SUMS"
