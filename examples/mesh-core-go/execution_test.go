// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"context"
	"errors"
	"sync/atomic"
	"testing"
	"time"
)

func execAllow(context.Context, Descriptor) (bool, error) { return true, nil }

func fixtureExecutor(t *testing.T, mesh, owner ExecutionPolicy, read ReadStatus, limit int, timeout time.Duration) *Executor {
	t.Helper()
	r, err := New([]Descriptor{
		descriptor("fixture-a", "fixture.alpha.status"),
		descriptor("fixture-b", "fixture.alpha.status"),
	})
	if err != nil {
		t.Fatal(err)
	}
	e, err := NewExecutor(r, mesh, owner, read, limit, timeout)
	if err != nil {
		t.Fatal(err)
	}
	return e
}

func execute(e *Executor, ctx context.Context) Outcome {
	return e.Execute(ctx, "fixture-a", "fixture.alpha.status")
}

func TestExecutionDualPolicyAndProjection(t *testing.T) {
	var calls atomic.Int32
	read := func(_ context.Context, d Descriptor) (string, error) {
		calls.Add(1)
		if d.Instance != "fixture-a" {
			return "", errors.New("foreign instance")
		}
		return "ready", nil
	}
	deny := func(context.Context, Descriptor) (bool, error) { return false, nil }
	fault := func(context.Context, Descriptor) (bool, error) { return true, errors.New("fixture failure") }
	panics := func(context.Context, Descriptor) (bool, error) { panic("fixture failure") }
	for _, pair := range [][2]ExecutionPolicy{{deny, execAllow}, {execAllow, deny}, {fault, execAllow}, {execAllow, panics}} {
		e := fixtureExecutor(t, pair[0], pair[1], read, 1, time.Second)
		if got := execute(e, context.Background()); got != (Outcome{Code: "unavailable"}) {
			t.Fatalf("unexpected result %v", got)
		}
	}
	e := fixtureExecutor(t, execAllow, execAllow, read, 1, time.Second)
	for _, instance := range []string{"unknown", "fixture-a\n"} {
		if got := e.Execute(context.Background(), instance, "fixture.alpha.status"); got.Code != "unavailable" {
			t.Fatal(got)
		}
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if got := execute(e, ctx); got.Code != "canceled" {
		t.Fatal(got)
	}
	if calls.Load() != 0 {
		t.Fatal("read reached on denial")
	}
	if got := execute(e, context.Background()); got != (Outcome{Code: "ok", State: "ready"}) {
		t.Fatal(got)
	}
	if calls.Load() != 1 {
		t.Fatal("unexpected read count")
	}
}

func TestExecutionRedactionAndPostDecision(t *testing.T) {
	for _, read := range []ReadStatus{
		func(context.Context, Descriptor) (string, error) { return "unexpected private value", nil },
		func(context.Context, Descriptor) (string, error) { return "ready", errors.New("fixture failure") },
		func(context.Context, Descriptor) (string, error) { panic("fixture failure") },
	} {
		e := fixtureExecutor(t, execAllow, execAllow, read, 1, time.Second)
		if got := execute(e, context.Background()); got != (Outcome{Code: "unavailable"}) {
			t.Fatal(got)
		}
	}
	var decisions atomic.Int32
	owner := func(context.Context, Descriptor) (bool, error) { return decisions.Add(1) == 1, nil }
	e := fixtureExecutor(t, execAllow, owner, func(context.Context, Descriptor) (string, error) { return "ready", nil }, 1, time.Second)
	if got := execute(e, context.Background()); got != (Outcome{Code: "unavailable"}) || decisions.Load() != 2 {
		t.Fatal(got)
	}
}

func TestExecutionCancellationRetainsSlotUntilReturn(t *testing.T) {
	entered, release := make(chan struct{}), make(chan struct{})
	var calls atomic.Int32
	read := func(context.Context, Descriptor) (string, error) {
		if calls.Add(1) == 1 {
			close(entered)
			<-release
		}
		return "ready", nil
	}
	e := fixtureExecutor(t, execAllow, execAllow, read, 1, 2*time.Second)
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	done := make(chan Outcome, 1)
	go func() { done <- execute(e, ctx) }()
	select {
	case <-entered:
	case <-time.After(time.Second):
		close(release)
		t.Fatal("read did not enter")
	}
	cancel()
	select {
	case got := <-done:
		if got != (Outcome{Code: "canceled"}) {
			close(release)
			t.Fatal(got)
		}
	case <-time.After(time.Second):
		close(release)
		t.Fatal("cancel did not return")
	}
	if got := execute(e, context.Background()); got.Code != "busy" {
		close(release)
		t.Fatal(got)
	}
	close(release)
	deadline := time.Now().Add(time.Second)
	for {
		got := execute(e, context.Background())
		if got == (Outcome{Code: "ok", State: "ready"}) {
			break
		}
		if got.Code != "busy" || time.Now().After(deadline) {
			t.Fatal(got)
		}
		time.Sleep(time.Millisecond)
	}
	if calls.Load() != 2 {
		t.Fatal("unexpected read count")
	}
}

func TestExecutionDeadlineAndRecovery(t *testing.T) {
	var calls atomic.Int32
	read := func(ctx context.Context, _ Descriptor) (string, error) {
		if calls.Add(1) == 1 {
			<-ctx.Done()
		}
		return "degraded", nil
	}
	e := fixtureExecutor(t, execAllow, execAllow, read, 1, 100*time.Millisecond)
	if got := execute(e, context.Background()); got != (Outcome{Code: "deadline"}) {
		t.Fatal(got)
	}
	deadline := time.Now().Add(time.Second)
	for {
		got := execute(e, context.Background())
		if got == (Outcome{Code: "ok", State: "degraded"}) {
			break
		}
		if got.Code != "busy" || time.Now().After(deadline) {
			t.Fatal(got)
		}
		time.Sleep(time.Millisecond)
	}
}

func TestExecutionInvalidConfiguration(t *testing.T) {
	r, _ := New(nil)
	read := func(context.Context, Descriptor) (string, error) { return "ready", nil }
	for _, limit := range []int{0, 5} {
		if _, err := NewExecutor(r, execAllow, execAllow, read, limit, time.Second); !errors.Is(err, ErrInvalidExecutor) {
			t.Fatal(err)
		}
	}
	for _, duration := range []time.Duration{0, 3 * time.Second} {
		if _, err := NewExecutor(r, execAllow, execAllow, read, 1, duration); !errors.Is(err, ErrInvalidExecutor) {
			t.Fatal(err)
		}
	}
	if _, err := NewExecutor(r, execAllow, nil, read, 1, time.Second); !errors.Is(err, ErrInvalidExecutor) {
		t.Fatal(err)
	}
	var empty *Executor
	if got := execute(empty, context.Background()); got.Code != "unavailable" {
		t.Fatal(got)
	}
}
