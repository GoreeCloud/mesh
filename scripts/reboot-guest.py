#!/usr/local/bin/python3 -B
# SPDX-License-Identifier: Apache-2.0
"""Init process of the disposable reboot guest. Never run this on a real host."""
import ctypes
import json
import os
import signal
import subprocess
import sys
import termios
import time
from pathlib import Path

CODE = Path("/mesh/worker-recovery")
ROOT = Path("/mesh/state")
RECORD = Path("/mesh/boots.json")
MACHINE = Path("/etc/machine-id")
READY = (0, b"MESH_WORKER_READY\n")
REFUSED = (1, b"")
RB_AUTOBOOT, RB_POWER_OFF = 0x01234567, 0x4321FEDC


def expect(actual, wanted, label):
    if actual != wanted:
        raise RuntimeError(f"{label}: expected {wanted!r}, got {actual!r}")
    print("ok -", label, flush=True)


def command(script, *args):
    # Keep the coordinator's control pipe open, as its real parent does.
    with subprocess.Popen([sys.executable, "-I", "-B", str(CODE / script), *map(str, args)],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          env={"LANG": "C.UTF-8"}) as p:
        code = p.wait(timeout=20)
        return code, p.stdout.read()


def launch(name):
    return command("worker_coordinator.py", ROOT / name, "ok")


def after_reboot(name):
    return command("worker_reconcile.py", "--after-reboot", ROOT / name)


def summary(name):
    from worker_inspection import inspect_recovery
    s = inspect_recovery(ROOT / name)
    return s.state, s.recorded_starts, s.consecutive_failures


def save(boots):
    with RECORD.open("w") as f:
        json.dump(boots, f)
        f.flush()
        os.fsync(f.fileno())
    os.sync()


def children(pid):
    return [int(p) for p in Path(f"/proc/{pid}/task/{pid}/children").read_text().split()]


def first_boot():
    MACHINE.write_text(os.urandom(16).hex() + "\n")
    ROOT.mkdir(mode=0o700)
    for name in ("clean", "crashed", "unused"):
        expect(command("worker_coordinator.py", "--initialize", ROOT / name)[0], 0, f"provision {name}")
    expect(launch("clean"), READY, "launch before any reboot")
    # Everything up to here is flushed. The launch below must be durable alone.
    save([boot_id()])
    p = subprocess.Popen([sys.executable, "-I", "-B", str(CODE / "worker_coordinator.py"),
                          str(ROOT / "crashed"), "hang"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
    deadline = time.monotonic() + 5
    while not (children(p.pid) and children(children(p.pid)[0])):
        if time.monotonic() > deadline:
            raise RuntimeError("no running worker to interrupt")
        time.sleep(0.005)
    # Freeze the watchdog, so the worker is still running at the reset.
    os.kill(children(p.pid)[0], signal.SIGSTOP)
    expect(summary("crashed"), ("unresolved-lease", 1, 0), "worker running at the reset")
    # Reset with no sync, unmount or process shutdown. Only drain the console,
    # so that the reset cannot cut off a line of evidence.
    termios.tcdrain(sys.stdout.fileno())
    Path("/proc/sysrq-trigger").write_text("b")
    time.sleep(30)
    raise RuntimeError("reset did not happen")


def second_boot():
    # A leftover rollback journal would undo the committed launch when the
    # ledger is next opened, so list files before anything opens it.
    expect(sorted(f.name for f in (ROOT / "crashed").iterdir()), ["worker.presence", "worker.sqlite3"],
           "committed launch left no journal")
    expect(summary("crashed"), ("different-boot", 1, 0), "interrupted lease survived the reset")
    names = ("clean", "crashed", "unused")
    for name in names:
        expect(launch(name), REFUSED, f"{name} refuses a launch after the reset")
        expect(command("worker_reconcile.py", ROOT / name), REFUSED, f"{name} refuses ordinary reconciliation")
    machine = MACHINE.read_text()
    MACHINE.write_text(os.urandom(16).hex() + "\n")
    for name in names:
        expect(after_reboot(name), REFUSED, f"{name} refuses another machine")
    MACHINE.write_text(machine)
    for name, state in zip(names, [("no-recorded-lease", 1, 0), ("no-recorded-lease", 1, 1), ("no-recorded-lease", 0, 0)]):
        expect(after_reboot(name), (0, b"MESH_BOOT_ADVANCED\n"), f"{name} moves to this boot")
        expect(summary(name), state, f"{name} keeps its history")
        expect(after_reboot(name), (0, b"MESH_BOOT_CURRENT\n"), f"{name} needs no second move")
        expect(launch(name), READY, f"{name} launches again")


def third_boot():
    expect(launch("clean"), REFUSED, "launch refused after a clean restart")
    expect(after_reboot("clean"), (0, b"MESH_BOOT_ADVANCED\n"), "clean moves a second time")
    expect(launch("clean"), READY, "launch after a second reboot")
    expect(summary("clean"), ("no-recorded-lease", 3, 0), "all launches stay charged")


def boot_id():
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def main():
    subprocess.run(["mount", "-t", "proc", "proc", "/proc"], check=True)
    sys.path.insert(0, str(CODE))
    boots = json.loads(RECORD.read_text()) if RECORD.exists() else []
    number = len(boots) + 1
    # Start on a new line, whatever the previous boot left on the console.
    print("\nMESH_REBOOT_BOOT", number, flush=True)
    if boot_id() in boots:
        raise RuntimeError("boot ID did not change")
    if number == 1:
        first_boot()
    elif number == 2:
        second_boot()
        save(boots + [boot_id()])
        return RB_AUTOBOOT
    elif number == 3:
        third_boot()
        print("MESH_REBOOT_QUALIFIED", flush=True)
    else:
        raise RuntimeError("unexpected boot")
    return RB_POWER_OFF


if __name__ == "__main__":
    if os.getpid() != 1 or os.environ.get("mesh_reboot_guest") != "1":
        sys.exit("refusing to run outside the disposable guest")
    action = RB_POWER_OFF
    try:
        action = main()
    except BaseException as e:
        print("MESH_REBOOT_FAILED", type(e).__name__, e, flush=True)
    os.sync()
    ctypes.CDLL(None).reboot(action)
