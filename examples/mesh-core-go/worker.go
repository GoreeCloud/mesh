// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"context"
	"errors"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"time"
)

const WorkerStatus = "fixture.worker.status"

var errWorker = errors.New("worker unavailable")

// NewWorkerExecutor is a Linux-only synthetic readiness probe. The trusted host
// supplies absolute paths to the reviewed worker-recovery directory and a
// private state root with a separate 0700 subdirectory for each instance.
// There is no general owner command, request body or caller-selected mode.
func NewWorkerExecutor(r *Registry, mesh, owner ExecutionPolicy, recoveryDir, stateRoot string, limit int, timeout time.Duration) (*Executor, error) {
	if r == nil || len(r.entries) == 0 {
		return nil, ErrInvalidExecutor
	}
	for _, d := range r.entries {
		if d.ID != WorkerStatus {
			return nil, ErrInvalidExecutor
		}
	}
	return newWorkerExecutor(r, mesh, owner, recoveryDir, stateRoot, limit, timeout, WorkerStatus, probe.ready)
}

// NewPublishedWorkerExecutor is the same probe bound to a publication, which
// may be empty or list other capabilities. Only WorkerStatus starts a process.
// Withdrawal requests supervised cleanup of a running worker, as cancellation
// does. The ledger records that interrupted launch as a failure.
func NewPublishedWorkerExecutor(p *CatalogPublication, mesh, owner ExecutionPolicy, recoveryDir, stateRoot string, limit int, timeout time.Duration) (*Executor, error) {
	if p.snapshot() == nil {
		return nil, ErrInvalidExecutor
	}
	return newWorkerExecutor(p, mesh, owner, recoveryDir, stateRoot, limit, timeout, WorkerStatus, probe.ready)
}

func newWorkerExecutor(c catalog, mesh, owner ExecutionPolicy, recoveryDir, stateRoot string, limit int, timeout time.Duration, id string, read func(probe, context.Context, Descriptor) (string, error)) (*Executor, error) {
	if runtime.GOOS != "linux" || !filepath.IsAbs(recoveryDir) || !filepath.IsAbs(stateRoot) {
		return nil, ErrInvalidExecutor
	}
	python, err := exec.LookPath("python3")
	if err != nil || !filepath.IsAbs(python) {
		return nil, ErrInvalidExecutor
	}
	worker := probe{python, filepath.Join(recoveryDir, "worker_coordinator.py"), stateRoot}
	e, err := newExecutor(c, mesh, owner, func(ctx context.Context, d Descriptor) (string, error) {
		if d.ID != id {
			return "", errWorker
		}
		return read(worker, ctx, d)
	}, limit, timeout)
	if err != nil {
		return nil, err
	}
	e.onePerInstance = true
	return e, nil
}

type probe struct {
	python, script, root string
}

const readyMarker = "MESH_WORKER_READY\n"

// Compare incrementally. Neither store nor forward unexpected child output.
type marker struct{ matched int }

func (m *marker) Write(p []byte) (int, error) {
	if len(p) > len(readyMarker)-m.matched || string(p) != readyMarker[m.matched:m.matched+len(p)] {
		return 0, errWorker
	}
	m.matched += len(p)
	return len(p), nil
}

func (w probe) ready(ctx context.Context, d Descriptor) (string, error) {
	return w.run(ctx, d.Instance, "ok")
}

func (w probe) run(ctx context.Context, instance, mode string) (string, error) {
	var output marker
	if err := w.start(ctx, instance, mode, nil, &output); err != nil || output.matched != len(readyMarker) {
		return "", errWorker
	}
	return "ready", nil
}

// start runs one supervised launch to completion. A source, if any, becomes
// the coordinator's descriptor 3 and stays open for the caller to close.
func (w probe) start(ctx context.Context, instance, mode string, source *os.File, output io.Writer) error {
	cmd := exec.CommandContext(ctx, w.python, "-I", "-B", w.script, filepath.Join(w.root, instance), mode)
	cmd.Env = []string{"LANG=C.UTF-8"}
	cmd.Stdout = output
	if source != nil {
		cmd.ExtraFiles = []*os.File{source}
	}
	control, err := cmd.StdinPipe()
	if err != nil {
		return errWorker
	}
	defer control.Close()
	// First request supervised cleanup. Bound the grace period if the
	// coordinator itself stalls. Killing it never authorizes lease clearance.
	cmd.Cancel = control.Close
	cmd.WaitDelay = 3 * time.Second
	if cmd.Run() != nil || ctx.Err() != nil {
		return errWorker
	}
	return nil
}
