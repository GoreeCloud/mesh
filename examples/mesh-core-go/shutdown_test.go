// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"context"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func TestShutdownIdleAndConcurrent(t *testing.T) {
	var reads atomic.Int32
	e := fixtureExecutor(t, execAllow, execAllow, func(context.Context, Descriptor) (string, error) { reads.Add(1); return "ready", nil }, 1, time.Second)
	var wg sync.WaitGroup
	for range 16 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if !e.Shutdown(context.Background()) {
				t.Error("idle executor not drained")
			}
		}()
	}
	wg.Wait()
	if got := execute(e, context.Background()); got != (Outcome{Code: "closed"}) {
		t.Fatal(got)
	}
	if reads.Load() != 0 {
		t.Fatal("closed admission ran read")
	}
}

func TestShutdownRetainsActiveUntilReturn(t *testing.T) {
	entered, release, noticed := make(chan struct{}), make(chan struct{}), make(chan struct{})
	e := fixtureExecutor(t, execAllow, execAllow, func(ctx context.Context, _ Descriptor) (string, error) {
		close(entered)
		<-ctx.Done()
		close(noticed)
		<-release
		return "ready", nil
	}, 1, 2*time.Second)
	var once sync.Once
	releaseRead := func() { once.Do(func() { close(release) }) }
	defer releaseRead()
	done := make(chan Outcome, 1)
	go func() { done <- execute(e, context.Background()) }()
	select {
	case <-entered:
	case <-time.After(time.Second):
		t.Fatal("not admitted")
	}
	wait, cancel := context.WithTimeout(context.Background(), 50*time.Millisecond)
	defer cancel()
	if e.Shutdown(wait) {
		t.Fatal("reported drain before callback return")
	}
	select {
	case <-noticed:
	case <-time.After(time.Second):
		t.Fatal("no cancellation")
	}
	select {
	case got := <-done:
		if got != (Outcome{Code: "canceled"}) {
			t.Fatal(got)
		}
	case <-time.After(time.Second):
		t.Fatal("caller did not return")
	}
	if got := execute(e, context.Background()); got != (Outcome{Code: "closed"}) {
		t.Fatal(got)
	}
	if e.Shutdown(wait) {
		t.Fatal("still active")
	}
	releaseRead()
	final, stop := context.WithTimeout(context.Background(), time.Second)
	defer stop()
	if !e.Shutdown(final) {
		t.Fatal("released callback did not drain")
	}
}

func TestShutdownCooperativeDrain(t *testing.T) {
	entered := make(chan struct{})
	e := fixtureExecutor(t, execAllow, execAllow, func(ctx context.Context, _ Descriptor) (string, error) {
		close(entered)
		<-ctx.Done()
		return "ready", nil
	}, 1, time.Second)
	done := make(chan Outcome, 1)
	go func() { done <- execute(e, context.Background()) }()
	select {
	case <-entered:
	case <-time.After(time.Second):
		t.Fatal("not admitted")
	}
	wait, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	if !e.Shutdown(wait) {
		t.Fatal("cooperative callback did not drain")
	}
	if got := <-done; got != (Outcome{Code: "canceled"}) {
		t.Fatal(got)
	}
	if !e.Shutdown(wait) {
		t.Fatal("repeat drain")
	}
}

func TestShutdownPolicyCancellation(t *testing.T) {
	entered := make(chan struct{})
	var reads atomic.Int32
	policy := func(ctx context.Context, _ Descriptor) (bool, error) { close(entered); <-ctx.Done(); return true, nil }
	e := fixtureExecutor(t, policy, execAllow, func(context.Context, Descriptor) (string, error) { reads.Add(1); return "ready", nil }, 1, time.Second)
	done := make(chan Outcome, 1)
	go func() { done <- execute(e, context.Background()) }()
	select {
	case <-entered:
	case <-time.After(time.Second):
		t.Fatal("policy not admitted")
	}
	wait, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	if !e.Shutdown(wait) {
		t.Fatal("policy not drained")
	}
	if got := <-done; got != (Outcome{Code: "canceled"}) {
		t.Fatal(got)
	}
	if reads.Load() != 0 {
		t.Fatal("read after canceled policy")
	}
}
