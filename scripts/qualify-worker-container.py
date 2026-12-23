#!/usr/bin/env python3
"""Disposable, fixed-code Linux Docker worker qualification; never a production runner."""
import argparse
import json
import os
import re
import subprocess
import uuid

IMAGE = "sha256:223d29a9310af711a8ce0f8c735f6388794920047b3e6f61aed2edf8ef0f08cf"
REPO_DIGEST = "node@sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f"
DOCKER = ["/usr/bin/docker", "--host", "unix:///var/run/docker.sock"]
ENV = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}
PROBE = r"""
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
assert.equal(process.getuid(),65532);
assert.equal(process.getgid(),65532);
const status=fs.readFileSync('/proc/self/status','utf8');
for (const key of ['CapEff','CapPrm','CapBnd','CapAmb'])
  assert.match(status,new RegExp('^'+key+':\\s+0+$','m'));
assert.match(status,/^NoNewPrivs:\s+1$/m);
assert.match(status,/^Seccomp:\s+2$/m);
const root=fs.readFileSync('/proc/self/mountinfo','utf8').split('\n')
  .map(x=>x.split(' ')).find(x=>x[4]==='/');
assert.ok(root && root[5].split(',').includes('ro'));
assert.deepEqual(Object.keys(os.networkInterfaces()).filter(x=>x!=='lo'),[]);
for(const [file,expected] of [['memory.max','100663296'],['memory.swap.max','0'],['cpu.max','25000 100000'],['pids.max','32']])
  assert.equal(fs.readFileSync('/sys/fs/cgroup/'+file,'utf8').trim(),expected);
assert.ok(!fs.existsSync('/var/run/docker.sock'));
const f='/tmp/mesh-fixture';
fs.writeFileSync(f,'disposable',{flag:'wx'});
assert.equal(fs.readFileSync(f,'utf8'),'disposable');
fs.unlinkSync(f);
console.log('MESH_WORKER_CONTAINER_ISOLATION_PASS');
"""
HANG = "setInterval(()=>{},1000);"

def docker(*args, timeout=15):
    return subprocess.run([*DOCKER, *args], env=ENV, check=True,
                          capture_output=True, text=True, timeout=timeout).stdout.strip()

def inspect(container):
    return json.loads(docker("inspect", "--type", "container", container))[0]

def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)

def cleanup(name, nonce):
    # Only remove an exact disposable container with this run's private label.
    listed = docker("ps", "-aq", "--no-trunc", "--filter", f"name=^/{name}$")
    if not listed:
        return
    require(re.fullmatch(r"[0-9a-f]{64}", listed), "ambiguous cleanup target")
    obj = inspect(listed)
    labels = obj.get("Config", {}).get("Labels")
    require(obj.get("Id") == listed and obj.get("Name") == "/" + name
            and obj.get("Image") == IMAGE and isinstance(labels, dict)
            and labels.get("org.goreecloud.mesh.fixture") == nonce,
            "cleanup ownership mismatch")
    docker("rm", "-f", listed)
    require(not docker("ps", "-aq", "--no-trunc", "--filter", f"id={listed}"), "container still present")

def run_case(program, hang=False):
    nonce = uuid.uuid4().hex
    name = "gc-mesh-worker-fixture-" + nonce
    try:
        cid = docker("create", "--pull=never", "--name", name, "--label",
                     "org.goreecloud.mesh.fixture=" + nonce,
                     "--network=none", "--read-only", "--user=65532:65532",
                     "--cap-drop=ALL", "--security-opt=no-new-privileges=true",
                     "--pids-limit=32", "--memory=96m", "--memory-swap=96m",
                     "--cpus=0.25", "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=8m",
                     "--no-healthcheck", "--entrypoint=node", IMAGE,
                     "--input-type=module", "-e", program)
        require(re.fullmatch(r"[0-9a-f]{64}", cid), "invalid container identifier")
        obj = inspect(cid)
        h, c = obj["HostConfig"], obj["Config"]
        require(obj["Image"] == IMAGE and c["User"] == "65532:65532", "image or user mismatch")
        require(h["NetworkMode"] == "none" and h["ReadonlyRootfs"] and not h["Privileged"], "unsafe isolation")
        require(h["CapDrop"] == ["ALL"] and not h["CapAdd"] and "no-new-privileges=true" in h["SecurityOpt"], "privilege mismatch")
        require(h["Memory"] == h["MemorySwap"] == 100663296 and h["NanoCpus"] == 250000000 and h["PidsLimit"] == 32, "quota mismatch")
        require(not h["Binds"] and not h["PortBindings"] and not h["Devices"] and not h["VolumesFrom"], "unexpected host attachment")
        require(not h["PidMode"] and h["IpcMode"] == "private" and not h["UTSMode"], "unexpected namespace sharing")
        require(h["Tmpfs"] == {"/tmp": "rw,noexec,nosuid,nodev,size=8m"}, "tmpfs mismatch")
        require(all(m["Type"] == "tmpfs" and m["Destination"] == "/tmp" for m in obj["Mounts"]), "unexpected mount")
        if hang:
            try:
                docker("start", "-a", cid, timeout=3)
            except subprocess.TimeoutExpired:
                require(inspect(cid)["State"]["Running"], "expected stalled worker not running")
                print("MESH_WORKER_DEADLINE_OBSERVED")
            else:
                raise RuntimeError("stalled worker unexpectedly returned")
        else:
            require(docker("start", "-a", cid) == "MESH_WORKER_CONTAINER_ISOLATION_PASS", "guest probe failed")
            require(inspect(cid)["State"]["ExitCode"] == 0, "guest failed")
            print("MESH_WORKER_CONTAINER_ISOLATION_PASS")
    finally:
        cleanup(name, nonce)
    print("MESH_WORKER_CONTAINER_CLEANUP_PASS")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--execute", action="store_true", help="create two disposable bounded containers on the local Docker daemon")
    args = p.parse_args()
    if not args.execute:
        p.print_help()
        return
    image = json.loads(docker("image", "inspect", IMAGE))[0]
    require(image["Id"] == IMAGE and REPO_DIGEST in image["RepoDigests"] and
            image["Os"] == "linux" and image["Architecture"] == "amd64", "reviewed local image absent")
    run_case(PROBE)
    run_case(HANG, hang=True)

if __name__ == "__main__":
    main()
