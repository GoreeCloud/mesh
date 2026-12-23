// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"context"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"sync/atomic"
	"syscall"
	"testing"
	"time"
)

func workerFixture(t *testing.T) (*Registry, string, string) {
	t.Helper()
	if runtime.GOOS != "linux" {
		t.Skip("Linux worker ledger")
	}
	dir, err := filepath.Abs("../worker-recovery")
	if err != nil {
		t.Fatal(err)
	}
	root := t.TempDir()
	for _, instance := range []string{"alpha", "beta"} {
		cmd := exec.Command("python3", "-I", "-B", filepath.Join(dir, "worker_coordinator.py"),
			"--initialize", filepath.Join(root, instance))
		if err := cmd.Run(); err != nil {
			t.Fatal(err)
		}
	}
	r, err := New([]Descriptor{descriptor("alpha", WorkerStatus), descriptor("beta", WorkerStatus)})
	if err != nil {
		t.Fatal(err)
	}
	return r, dir, root
}

func newProbe(t *testing.T, r *Registry, dir, root string, owner ExecutionPolicy) *Executor {
	t.Helper()
	e, err := NewWorkerExecutor(r, execAllow, owner, dir, root, 2, 2*time.Second)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		if !e.Shutdown(ctx) {
			t.Error("executor did not drain")
		}
	})
	return e
}

func TestWorkerConfiguration(t *testing.T) {
	r, dir, root := workerFixture(t)
	other, _ := New([]Descriptor{descriptor("alpha", "fixture.other.status")})
	for _, tc := range []struct {
		reg           *Registry
		script, state string
	}{{nil, dir, root}, {&Registry{}, dir, root}, {other, dir, root}, {r, ".", root}, {r, dir, "."}} {
		if _, err := NewWorkerExecutor(tc.reg, execAllow, execAllow, tc.script, tc.state, 2, time.Second); !errors.Is(err, ErrInvalidExecutor) {
			t.Fatal("invalid worker configuration accepted")
		}
	}
}

func TestWorkerPolicyAndRecovery(t *testing.T) {
	r, dir, root := workerFixture(t)
	ctx := context.Background()
	var decisions atomic.Int32
	owner := func(context.Context, Descriptor) (bool, error) {
		return decisions.Add(1) == 2, nil
	}
	e := newProbe(t, r, dir, root, owner)
	db := filepath.Join(root, "alpha", "worker.sqlite3")
	if got := e.Execute(ctx, "alpha", WorkerStatus); got != (Outcome{Code: "unavailable"}) {
		t.Fatal(got)
	}
	if got := e.Execute(ctx, "alpha", WorkerStatus); got != (Outcome{Code: "unavailable"}) || decisions.Load() != 3 {
		t.Fatal("post-read denial failed", got)
	}
	// The first call was refused before the read. Only the second call
	// should have charged a launch, despite its post-read refusal.
	cmd := exec.Command("python3", "-I", "-B", "-c",
		"import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute('SELECT COUNT(*) FROM starts').fetchone()[0])", db)
	if result, err := cmd.Output(); err != nil || string(result) != "1\n" {
		t.Fatal("unexpected launch count", err)
	}
	// A different executor must use the same settled ledger.
	next := newProbe(t, r, dir, root, execAllow)
	if got := next.Execute(ctx, "alpha", WorkerStatus); got != (Outcome{Code: "ok", State: "ready"}) {
		t.Fatal(got)
	}
}

func TestWorkerInstanceIsolationWhileCanceledPolicyDrains(t *testing.T) {
	r, dir, root := workerFixture(t)
	entered, release := make(chan struct{}), make(chan struct{})
	var calls atomic.Int32
	e := newProbe(t, r, dir, root, func(_ context.Context, d Descriptor) (bool, error) {
		if d.Instance == "alpha" && calls.Add(1) == 1 {
			close(entered)
			<-release
		}
		return true, nil
	})
	defer close(release)
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	done := make(chan Outcome, 1)
	go func() { done <- e.Execute(ctx, "alpha", WorkerStatus) }()
	select {
	case <-entered:
	case <-time.After(time.Second):
		t.Fatal("policy never started")
	}
	cancel()
	if got := <-done; got.Code != "canceled" {
		t.Fatal(got)
	}
	for range 32 {
		if got := e.Execute(context.Background(), "alpha", WorkerStatus); got.Code != "busy" {
			t.Fatal(got)
		}
	}
	if calls.Load() != 1 {
		t.Fatal("extra policy admission")
	}
	if got := e.Execute(context.Background(), "beta", WorkerStatus); got.State != "ready" {
		t.Fatal(got)
	}
}

func TestWorkerOutstandingLeaseSurvivesRestart(t *testing.T) {
	r, dir, root := workerFixture(t)
	// Simulate an interrupted coordinator after its durable admission.
	cmd := exec.Command("python3", "-I", "-B", "-c",
		"import sys; sys.path.insert(0, sys.argv[1]); from worker_ledger import Ledger; Ledger(sys.argv[2]).admit()",
		dir, filepath.Join(root, "alpha"))
	if err := cmd.Run(); err != nil {
		t.Fatal(err)
	}
	for range 2 {
		e := newProbe(t, r, dir, root, execAllow)
		if got := e.Execute(context.Background(), "alpha", WorkerStatus); got != (Outcome{Code: "unavailable"}) {
			t.Fatal(got)
		}
		if got := e.Execute(context.Background(), "beta", WorkerStatus); got.State != "ready" {
			t.Fatal(got)
		}
	}
}

func TestWorkerHangAndReap(t *testing.T) {
	r, dir, root := workerFixture(t)
	python, err := exec.LookPath("python3")
	if err != nil {
		t.Fatal(err)
	}
	w := probe{python, filepath.Join(dir, "worker_coordinator.py"), root}
	ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
	defer cancel()
	if state, err := w.run(ctx, "alpha", "hang"); state != "" || !errors.Is(err, errWorker) || ctx.Err() != nil {
		t.Fatal("watchdog did not handle hang")
	}
	e := newProbe(t, r, dir, root, execAllow)
	if got := e.Execute(ctx, "alpha", WorkerStatus); got.State != "ready" {
		t.Fatal(got)
	}
}

func TestReadyMarker(t *testing.T) {
	var out marker
	for _, b := range []byte(readyMarker) {
		if _, err := out.Write([]byte{b}); err != nil {
			t.Fatal(err)
		}
	}
	if out.matched != len(readyMarker) {
		t.Fatal("incomplete")
	}
	if _, err := out.Write([]byte("extra")); err == nil {
		t.Fatal("accepted trailing bytes")
	}
	for _, data := range []string{"wrong", readyMarker + readyMarker} {
		var m marker
		if _, err := m.Write([]byte(data)); err == nil {
			t.Fatal("accepted unexpected output")
		}
	}
}

// A test-only watchdog blocks on the real control pipe. It emits a cleanup
// marker only after EOF, so supervisor death or a timed-out wait cannot pass.
func TestWorkerShutdownPropagatesDisconnect(t *testing.T) {
	r, dir, root := workerFixture(t)
	stage := t.TempDir()
	for _, name := range []string{"worker_coordinator.py", "worker_ledger.py", "worker_presence.py"} {
		data, err := os.ReadFile(filepath.Join(dir, name))
		if err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(stage, name), data, 0600); err != nil {
			t.Fatal(err)
		}
	}
	script := `import sys
from pathlib import Path
Path(__file__).with_name("waiting").touch()
if sys.stdin.buffer.read(1) == b"":
    print("MESH_WATCHDOG_UNAVAILABLE_REAPED")
sys.exit(1)
`
	if err := os.WriteFile(filepath.Join(stage, "worker_watchdog.py"), []byte(script), 0600); err != nil {
		t.Fatal(err)
	}
	e := newProbe(t, r, stage, root, execAllow)
	// Only the explicit shutdown may end this call, even on a busy machine.
	e.timeout = 30 * time.Second
	done := make(chan Outcome, 1)
	go func() { done <- e.Execute(context.Background(), "alpha", WorkerStatus) }()
	wait, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	for {
		if _, err := os.Stat(filepath.Join(stage, "waiting")); err == nil {
			break
		}
		select {
		case got := <-done:
			t.Fatal("exited before disconnect", got)
		case <-wait.Done():
			t.Fatal("no watchdog")
		case <-time.After(5 * time.Millisecond):
		}
	}
	// This second executor has an independent in-process admission map.
	// While the original watchdog is alive, only the state shared through
	// the instance directory (presence lock and durable ledger) can refuse
	// a second process for alpha. Beta must still work.
	next := newProbe(t, r, dir, root, execAllow)
	if got := next.Execute(wait, "alpha", WorkerStatus); got != (Outcome{Code: "unavailable"}) {
		t.Fatal("second executor bypassed an active durable lease", got)
	}
	if got := next.Execute(wait, "beta", WorkerStatus); got != (Outcome{Code: "ok", State: "ready"}) {
		t.Fatal("active alpha lease blocked the unrelated instance", got)
	}
	select {
	case got := <-done:
		t.Fatal("original invocation stopped before explicit shutdown", got)
	default:
	}
	if !e.Shutdown(wait) {
		t.Fatal("worker did not drain")
	}
	if got := <-done; got != (Outcome{Code: "canceled"}) {
		t.Fatal(got)
	}
	db := filepath.Join(root, "alpha", "worker.sqlite3")
	count := exec.CommandContext(wait, "python3", "-I", "-B", "-c",
		"import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute('SELECT COUNT(*) FROM starts').fetchone()[0])", db)
	if result, err := count.Output(); err != nil || string(result) != "1\n" {
		t.Fatal("denied second process charged a launch", err)
	}
	// After confirmed cleanup, the other executor can use the slot.
	if got := next.Execute(wait, "alpha", WorkerStatus); got.State != "ready" {
		t.Fatal(got)
	}
}

func TestWorkerRefusesLostLedger(t *testing.T) {
	r, dir, root := workerFixture(t)
	e := newProbe(t, r, dir, root, execAllow)
	db := filepath.Join(root, "alpha", "worker.sqlite3")
	if err := os.Remove(db); err != nil {
		t.Fatal(err)
	}
	if got := e.Execute(context.Background(), "alpha", WorkerStatus); got != (Outcome{Code: "unavailable"}) {
		t.Fatal(got)
	}
	if _, err := os.Stat(db); !errors.Is(err, os.ErrNotExist) {
		t.Fatal("lost ledger recreated")
	}
}

func TestWorkerLimitIsSharedAcrossPrograms(t *testing.T) {
	r, dir, root := workerFixture(t)
	e := newProbe(t, r, dir, root, execAllow)
	var taken []*os.File
	for n := range 4 {
		f, err := os.OpenFile(filepath.Join(root, fmt.Sprintf("worker.slot.%d", n)), os.O_RDWR|os.O_CREATE, 0o600)
		if err != nil {
			t.Fatal(err)
		}
		defer f.Close()
		// Another program sharing this state root holds every slot.
		if err := syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
			t.Fatal(err)
		}
		taken = append(taken, f)
	}
	// More refusals than the failure circuit allows failures.
	for range 5 {
		if got := e.Execute(context.Background(), "alpha", WorkerStatus); got != (Outcome{Code: "unavailable"}) {
			t.Fatal("ran without a slot", got)
		}
	}
	taken[2].Close()
	for _, instance := range []string{"alpha", "beta"} {
		if got := e.Execute(context.Background(), instance, WorkerStatus); got != (Outcome{Code: "ok", State: "ready"}) {
			t.Fatal(instance, got)
		}
	}
}
