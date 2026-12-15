// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"context"
	"errors"
	"time"
)

var ErrInvalidExecutor = errors.New("invalid fixture executor")

// ExecutionPolicy is a trusted, context-aware fixture decision. Two separate
// decisions model Mesh and owner policy; neither is actual authentication.
type ExecutionPolicy func(context.Context, Descriptor) (bool, error)

// ReadStatus is a trusted, read-only synthetic callback. Only fixed status
// values are returned. It must honor cancellation; it is not a sandbox.
type ReadStatus func(context.Context, Descriptor) (string, error)

type Outcome struct {
	Code  string
	State string
}

type Executor struct {
	registry *Registry
	mesh     ExecutionPolicy
	owner    ExecutionPolicy
	read     ReadStatus
	slots    chan struct{}
	timeout  time.Duration
}

// NewExecutor binds a trusted local registry and callbacks. No caller can
// supply a callback, destination, operation, payload or timeout to Execute.
func NewExecutor(r *Registry, mesh, owner ExecutionPolicy, read ReadStatus, limit int, timeout time.Duration) (*Executor, error) {
	if r == nil || mesh == nil || owner == nil || read == nil || limit < 1 || limit > 4 ||
		timeout < 10*time.Millisecond || timeout > 2*time.Second {
		return nil, ErrInvalidExecutor
	}
	return &Executor{registry: r, mesh: mesh, owner: owner, read: read,
		slots: make(chan struct{}, limit), timeout: timeout}, nil
}

func contextOutcome(ctx context.Context) Outcome {
	if errors.Is(ctx.Err(), context.DeadlineExceeded) {
		return Outcome{Code: "deadline"}
	}
	return Outcome{Code: "canceled"}
}

// Execute is for trusted local callers only. Instance and capability must
// already be derived from authenticated host context in a future integration.
// A slot covers policy and read callbacks until they actually return, even
// after the caller has timed out. A stalled callback can exhaust capacity.
func (e *Executor) Execute(parent context.Context, instance, id string) Outcome {
	unavailable := Outcome{Code: "unavailable"}
	if e == nil || e.registry == nil || parent == nil {
		return unavailable
	}
	if parent.Err() != nil {
		return contextOutcome(parent)
	}
	if !validInstance(instance) || !identifier(id) {
		return unavailable
	}
	var selected Descriptor
	for _, d := range e.registry.entries {
		if d.Instance == instance && d.ID == id {
			selected = d
			break
		}
	}
	if selected.ID == "" {
		return unavailable
	}
	ctx, cancel := context.WithTimeout(parent, e.timeout)
	defer cancel()
	select {
	case e.slots <- struct{}{}:
	default:
		return Outcome{Code: "busy"}
	}
	result := make(chan Outcome, 1)
	go func() {
		out := unavailable
		defer func() {
			if recover() != nil {
				out = unavailable
			}
			<-e.slots
			result <- out
		}()
		check := func(policy ExecutionPolicy) bool {
			if ctx.Err() != nil {
				return false
			}
			ok, err := policy(ctx, selected)
			return ok && err == nil && ctx.Err() == nil
		}
		if !check(e.mesh) || !check(e.owner) || ctx.Err() != nil {
			return
		}
		state, err := e.read(ctx, selected)
		if err != nil || (state != "ready" && state != "degraded") {
			return
		}
		// Recheck both decisions before exposing the projection. This does
		// not roll back a completed read or establish actual revocation.
		if !check(e.mesh) || !check(e.owner) || ctx.Err() != nil {
			return
		}
		out = Outcome{Code: "ok", State: state}
	}()
	select {
	case <-ctx.Done():
		return contextOutcome(ctx)
	case out := <-result:
		if ctx.Err() != nil {
			return contextOutcome(ctx)
		}
		return out
	}
}
