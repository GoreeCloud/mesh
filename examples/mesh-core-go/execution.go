// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"context"
	"errors"
	"sync"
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

type admission struct {
	instance string
	cancel   context.CancelFunc
}

type Executor struct {
	onePerInstance bool
	registry       catalog
	mesh           ExecutionPolicy
	owner          ExecutionPolicy
	read           ReadStatus
	limit          int
	mu             sync.Mutex
	closed         bool
	active         map[*admission]struct{}
	drained        chan struct{}
	timeout        time.Duration
}

// NewExecutor binds a trusted local registry and callbacks. No caller can
// supply a callback, destination, operation, payload or timeout to Execute.
func NewExecutor(r *Registry, mesh, owner ExecutionPolicy, read ReadStatus, limit int, timeout time.Duration) (*Executor, error) {
	if r == nil {
		return nil, ErrInvalidExecutor
	}
	return newExecutor(r, mesh, owner, read, limit, timeout)
}

// NewPublishedExecutor resolves every call against the currently published
// catalog. Withdrawing an entry cancels its admitted work and suppresses the
// result, including when equal metadata is published again before it returns.
func NewPublishedExecutor(p *CatalogPublication, mesh, owner ExecutionPolicy, read ReadStatus, limit int, timeout time.Duration) (*Executor, error) {
	if p.snapshot() == nil {
		return nil, ErrInvalidExecutor
	}
	return newExecutor(p, mesh, owner, read, limit, timeout)
}

func newExecutor(c catalog, mesh, owner ExecutionPolicy, read ReadStatus, limit int, timeout time.Duration) (*Executor, error) {
	if mesh == nil || owner == nil || read == nil || limit < 1 || limit > 4 ||
		timeout < 10*time.Millisecond || timeout > 2*time.Second {
		return nil, ErrInvalidExecutor
	}
	return &Executor{registry: c, mesh: mesh, owner: owner, read: read,
		limit: limit, active: make(map[*admission]struct{}), drained: make(chan struct{}), timeout: timeout}, nil
}

func contextOutcome(ctx context.Context) Outcome {
	if errors.Is(ctx.Err(), context.DeadlineExceeded) {
		return Outcome{Code: "deadline"}
	}
	return Outcome{Code: "canceled"}
}

// Shutdown permanently closes admission and requests cancellation of admitted
// work. It returns false on an expired wait context unless all callbacks have
// actually returned. Repeated and concurrent calls are safe; no reopening.
// Only cooperative callbacks are supported; this cannot kill a stalled worker.
func (e *Executor) Shutdown(wait context.Context) bool {
	if e == nil || e.registry == nil || wait == nil {
		return false
	}
	e.mu.Lock()
	if !e.closed {
		e.closed = true
		for call := range e.active {
			call.cancel()
		}
		if len(e.active) == 0 {
			close(e.drained)
		}
	}
	drained := e.drained
	e.mu.Unlock()
	select {
	case <-drained:
		return true
	default:
	}
	select {
	case <-drained:
		return true
	case <-wait.Done():
		select {
		case <-drained:
			return true
		default:
			return false
		}
	}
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
	selected, listed, ok := e.registry.lookup(instance, id)
	if !ok {
		return unavailable
	}
	ctx, cancel := context.WithTimeout(parent, e.timeout)
	defer cancel()
	defer context.AfterFunc(listed, cancel)()
	// Withdrawal cancels ctx asynchronously, so check the listing directly.
	live := func() bool { return listed.Err() == nil && ctx.Err() == nil }
	e.mu.Lock()
	if e.closed {
		e.mu.Unlock()
		return Outcome{Code: "closed"}
	}
	if listed.Err() != nil {
		e.mu.Unlock()
		return unavailable
	}
	if ctx.Err() != nil {
		e.mu.Unlock()
		return contextOutcome(ctx)
	}
	if len(e.active) >= e.limit {
		e.mu.Unlock()
		return Outcome{Code: "busy"}
	}
	// Check the instance budget before starting either policy. The bounded
	// active set has at most four entries, including canceled calls draining.
	if e.onePerInstance {
		for call := range e.active {
			if call.instance == instance {
				e.mu.Unlock()
				return Outcome{Code: "busy"}
			}
		}
	}
	ticket := &admission{instance, cancel}
	e.active[ticket] = struct{}{}
	e.mu.Unlock()
	result := make(chan Outcome, 1)
	go func() {
		out := unavailable
		defer func() {
			if recover() != nil {
				out = unavailable
			}
			e.mu.Lock()
			delete(e.active, ticket)
			if e.closed && len(e.active) == 0 {
				close(e.drained)
			}
			e.mu.Unlock()
			result <- out
		}()
		check := func(policy ExecutionPolicy) bool {
			if !live() {
				return false
			}
			ok, err := policy(ctx, selected)
			return ok && err == nil && live()
		}
		if !check(e.mesh) || !check(e.owner) || !live() {
			return
		}
		state, err := e.read(ctx, selected)
		if err != nil || (state != "ready" && state != "degraded") {
			return
		}
		// Recheck both decisions before exposing the projection. This does
		// not roll back a completed read or establish actual revocation.
		if !check(e.mesh) || !check(e.owner) || !live() {
			return
		}
		out = Outcome{Code: "ok", State: state}
	}()
	out := unavailable
	select {
	case <-ctx.Done():
	case out = <-result:
	}
	// A withdrawn entry looks the same as one that was never listed.
	if listed.Err() != nil {
		return unavailable
	}
	if ctx.Err() != nil {
		return contextOutcome(ctx)
	}
	return out
}
