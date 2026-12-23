// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"context"
	"os"
	"time"
)

// OwnerStatus is the only capability of an owner status executor.
const OwnerStatus = "fixture.owner.status"

const (
	maxOwnerBody   = 256
	degradedMarker = "MESH_WORKER_DEGRADED\n"
)

// OwnerFetch returns the HTTP status and complete body of one owner response.
// The trusted host fixes the destination, credential and limits, and must honor
// cancellation. The body is untrusted: this package only checks its length.
type OwnerFetch func(context.Context, Descriptor) (code int, body []byte, err error)

// NewOwnerStatusExecutor fetches one wardveil.status.v1 response per admitted
// call, then has a confined worker parse it. The worker can answer only ready,
// degraded or unavailable. Fetching starts after both policies allow the call.
// Withdrawal cancels the fetch and stops the worker. Linux x86-64 only.
func NewOwnerStatusExecutor(p *CatalogPublication, mesh, owner ExecutionPolicy, fetch OwnerFetch, recoveryDir, stateRoot string, limit int, timeout time.Duration) (*Executor, error) {
	if p.snapshot() == nil || fetch == nil {
		return nil, ErrInvalidExecutor
	}
	return newWorkerExecutor(p, mesh, owner, recoveryDir, stateRoot, limit, timeout, OwnerStatus,
		func(w probe, ctx context.Context, d Descriptor) (string, error) {
			code, body, err := fetch(ctx, d)
			// An owner failure is not a worker failure: do not charge a launch.
			if err != nil || ctx.Err() != nil || (code != 200 && code != 503) || len(body) == 0 || len(body) > maxOwnerBody {
				return "", errWorker
			}
			return w.project(ctx, d.Instance, code, body)
		})
}

// report keeps at most one short marker. Longer output fails the launch.
type report []byte

func (r *report) Write(p []byte) (int, error) {
	if len(*r)+len(p) > len(degradedMarker) {
		return 0, errWorker
	}
	*r = append(*r, p...)
	return len(p), nil
}

func (w probe) project(ctx context.Context, instance string, code int, body []byte) (string, error) {
	source, feed, err := os.Pipe()
	if err != nil {
		return "", errWorker
	}
	defer source.Close()
	frame := append([]byte("200\n"), body...)
	if code == 503 {
		copy(frame, "503")
	}
	// The frame is far smaller than a pipe buffer, so this cannot block.
	_, err = feed.Write(frame)
	if feed.Close() != nil || err != nil {
		return "", errWorker
	}
	var output report
	if w.start(ctx, instance, "status", source, &output) != nil {
		return "", errWorker
	}
	switch string(output) {
	case readyMarker:
		return "ready", nil
	case degradedMarker:
		return "degraded", nil
	}
	return "", errWorker
}
