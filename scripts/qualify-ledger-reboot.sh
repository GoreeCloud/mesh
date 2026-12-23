#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Boots a disposable KVM guest to test worker ledgers across actual reboots.
# Development qualification only. The host itself is never restarted.
set -euo pipefail
umask 077
cd "$(git rev-parse --show-toplevel)"
image=python@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
test "$(uname -sm)" = "Linux x86_64"
if ! test -r /dev/kvm -a -w /dev/kvm; then
  echo 'KVM access required: emulation is too slow for the worker deadline.' >&2
  exit 1
fi
git diff --quiet HEAD -- examples/worker-recovery scripts
stage=$(mktemp -d)
container=
cleanup() {
  test -z "$container" || docker rm -f "$container" >/dev/null
  rm -rf -- "$stage"
}
trap cleanup EXIT

# The guest filesystem is the pinned Python image plus the committed sources.
container=$(docker create --network=none "$image")
mkdir -m 755 "$stage/root"
docker export "$container" | tar -x --no-same-owner --exclude='dev/*' -C "$stage/root"
mkdir -p -m 755 "$stage/root/mesh" "$stage/root/dev" "$stage/root/proc"
git archive HEAD:examples worker-recovery | tar -x -C "$stage/root/mesh"
install -m 755 scripts/reboot-guest.py "$stage/root/mesh/init"
truncate -s 512M "$stage/disk.img"
mkfs.ext4 -q -F -E root_owner=0:0 -d "$stage/root" "$stage/disk.img"

# Unpack the distribution's signed kernel package without installing it.
kernel=$(apt-cache depends linux-image-virtual | awk '/Depends: linux-image-[0-9]/ {print $2; exit}')
test -n "$kernel"
(cd "$stage" && apt-get download "$kernel" >/dev/null && dpkg-deb -x linux-image-*.deb kernel)
printf 'Source revision: %s\nGuest image: %s\nGuest kernel: %s\n' "$(git rev-parse HEAD)" "$image" "$kernel"
qemu-system-x86_64 --version | head -1

# No network, display, monitor or host directory. A resetting guest reboots
# inside the same QEMU process, so its unflushed memory is lost.
timeout --kill-after=10 180 qemu-system-x86_64 -machine q35,accel=kvm -cpu host -smp 2 -m 512 \
  -nodefaults -no-user-config -display none -serial stdio -nic none \
  -drive file="$stage/disk.img",format=raw,if=virtio \
  -kernel "$stage"/kernel/boot/vmlinuz-* \
  -append 'console=ttyS0 quiet panic=0 root=/dev/vda rw init=/mesh/init mesh_reboot_guest=1' \
  </dev/null | tr -d '\r' | tee "$stage/console.log"

test "$(grep -c '^MESH_REBOOT_BOOT ' "$stage/console.log")" = 3
grep -qx 'MESH_REBOOT_QUALIFIED' "$stage/console.log"
if grep -q 'MESH_REBOOT_FAILED' "$stage/console.log"; then exit 1; fi
echo 'Worker ledgers passed a hard reset and a clean restart in a disposable guest.'
