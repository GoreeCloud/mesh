// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"context"
	"errors"
	"os/exec"
	"path/filepath"
	"reflect"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

var (
	listedA = descriptor("fixture-a", "fixture.alpha.status")
	listedB = descriptor("fixture-b", "fixture.alpha.status")
)

func publication(t *testing.T, entries ...Descriptor) *CatalogPublication {
	t.Helper()
	p, err := NewCatalogPublication(entries)
	if err != nil {
		t.Fatal(err)
	}
	return p
}

func current(t *testing.T, p *CatalogPublication) RevisionID {
	t.Helper()
	id, err := p.Current()
	if err != nil {
		t.Fatal(err)
	}
	return id
}

func publish(t *testing.T, p *CatalogPublication, entries ...Descriptor) RevisionID {
	t.Helper()
	id, _, err := p.Publish(current(t, p), entries)
	if err != nil {
		t.Fatal(err)
	}
	return id
}

func published(t *testing.T, p *CatalogPublication, mesh ExecutionPolicy, read ReadStatus) *Executor {
	t.Helper()
	e, err := NewPublishedExecutor(p, mesh, execAllow, read, 2, 2*time.Second)
	if err != nil {
		t.Fatal(err)
	}
	return e
}

func ready(context.Context, Descriptor) (string, error) { return "ready", nil }

func await(t *testing.T, c <-chan struct{}, what string) {
	t.Helper()
	select {
	case <-c:
	case <-time.After(3 * time.Second):
		t.Fatal(what)
	}
}

func outcome(t *testing.T, c <-chan Outcome) Outcome {
	t.Helper()
	select {
	case got := <-c:
		return got
	case <-time.After(5 * time.Second):
		t.Fatal("no outcome")
		return Outcome{}
	}
}

func drained(t *testing.T, e *Executor) {
	t.Helper()
	ctx, cancel := context.WithTimeout(context.Background(), 6*time.Second)
	defer cancel()
	if !e.Shutdown(ctx) {
		t.Fatal("executor did not drain")
	}
}

func TestPublicationCompareAndSwap(t *testing.T) {
	p := publication(t, listedA)
	first := current(t, p)
	id, changes, err := p.Publish(first, []Descriptor{listedA})
	if err != nil || id != first || len(changes.Unchanged) != 1 {
		t.Fatal("no-op changed the publication")
	}
	id, changes, err = p.Publish(first, []Descriptor{listedB})
	if err != nil || id.Generation != 2 || id != current(t, p) ||
		!reflect.DeepEqual(changes, CatalogChanges{Added: []Descriptor{listedB}, Removed: []Descriptor{listedA}}) {
		t.Fatal("replacement not published")
	}
	for _, tc := range []struct {
		expected RevisionID
		entries  []Descriptor
		want     error
	}{
		{first, []Descriptor{listedA}, ErrStaleRevision},
		{RevisionID{Generation: 2, Digest: first.Digest}, nil, ErrStaleRevision},
		{id, []Descriptor{listedA, listedA}, ErrInvalidRevision},
	} {
		got, diff, err := p.Publish(tc.expected, tc.entries)
		if !errors.Is(err, tc.want) || got != (RevisionID{}) || !reflect.DeepEqual(diff, CatalogChanges{}) || current(t, p) != id {
			t.Fatal("refused publication had an effect")
		}
		e := published(t, p, execAllow, ready)
		if e.Execute(context.Background(), "fixture-b", listedB.ID).State != "ready" ||
			e.Execute(context.Background(), "fixture-a", listedA.ID) != (Outcome{Code: "unavailable"}) {
			t.Fatal("refused publication changed admission")
		}
	}
}

func TestPublicationRejectsUnusableValues(t *testing.T) {
	if p, err := NewCatalogPublication([]Descriptor{listedA, listedA}); p != nil || !errors.Is(err, ErrInvalidRevision) {
		t.Fatal("invalid catalog published")
	}
	allow := func(Descriptor) (bool, error) { return true, nil }
	for _, p := range []*CatalogPublication{nil, {}} {
		if _, err := p.Current(); !errors.Is(err, ErrInvalidRevision) {
			t.Fatal("unusable identity")
		}
		if _, _, err := p.Publish(RevisionID{}, nil); !errors.Is(err, ErrInvalidRevision) {
			t.Fatal("unusable publish")
		}
		if got := p.Discover("fixture-a", allow); got == nil || len(got) != 0 {
			t.Fatal("unusable discovery")
		}
		if e, err := NewPublishedExecutor(p, execAllow, execAllow, ready, 1, time.Second); e != nil || !errors.Is(err, ErrInvalidExecutor) {
			t.Fatal("unusable executor")
		}
		if e, err := NewPublishedWorkerExecutor(p, execAllow, execAllow, "/fixture", "/fixture", 1, time.Second); e != nil || !errors.Is(err, ErrInvalidExecutor) {
			t.Fatal("unusable worker executor")
		}
	}
	if e, err := NewExecutor(nil, execAllow, execAllow, ready, 1, time.Second); e != nil || !errors.Is(err, ErrInvalidExecutor) {
		t.Fatal("nil registry accepted")
	}
}

func TestPublicationConcurrentWritersHaveOneWinner(t *testing.T) {
	p := publication(t)
	base := current(t, p)
	var wins, stale atomic.Int32
	var wg sync.WaitGroup
	start := make(chan struct{})
	for i := range 16 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			<-start
			d := descriptor("fixture-"+string(rune('a'+i)), "fixture.alpha.status")
			switch _, _, err := p.Publish(base, []Descriptor{d}); {
			case err == nil:
				wins.Add(1)
			case errors.Is(err, ErrStaleRevision):
				stale.Add(1)
			}
		}()
	}
	close(start)
	wg.Wait()
	if wins.Load() != 1 || stale.Load() != 15 || current(t, p).Generation != 2 {
		t.Fatal("lost update", wins.Load(), stale.Load())
	}
}

func TestPublicationDiscoverOmitsEntryWithdrawnDuringPolicy(t *testing.T) {
	second := descriptor("fixture-a", "fixture.beta.status")
	p := publication(t, listedA, second, listedB)
	allow := func(Descriptor) (bool, error) { return true, nil }
	if got := p.Discover("fixture-a", allow); !reflect.DeepEqual(got, []Descriptor{listedA, second}) {
		t.Fatal(got)
	}
	// The first entry is withdrawn only after its own policy call has allowed it.
	got := p.Discover("fixture-a", func(d Descriptor) (bool, error) {
		if d == second {
			publish(t, p, second, listedB)
		}
		return true, nil
	})
	if !reflect.DeepEqual(got, []Descriptor{second}) {
		t.Fatal("withdrawn entry discovered", got)
	}
	if got := p.Discover("fixture-a", nil); len(got) != 0 {
		t.Fatal("nil policy allowed discovery")
	}
}

func TestWithdrawalCancelsAdmittedWork(t *testing.T) {
	p := publication(t, listedA, listedB)
	entered, release := make(chan struct{}, 2), make(chan struct{})
	e := published(t, p, execAllow, func(ctx context.Context, d Descriptor) (string, error) {
		entered <- struct{}{}
		if d == listedA {
			<-ctx.Done()
		} else {
			<-release
		}
		return "ready", nil
	})
	withdrawn, kept := make(chan Outcome, 1), make(chan Outcome, 1)
	go func() { withdrawn <- e.Execute(context.Background(), "fixture-a", listedA.ID) }()
	go func() { kept <- e.Execute(context.Background(), "fixture-b", listedB.ID) }()
	await(t, entered, "not admitted")
	await(t, entered, "not admitted")
	publish(t, p, listedB)
	if got := outcome(t, withdrawn); got != (Outcome{Code: "unavailable"}) {
		t.Fatal(got)
	}
	// Unchanged entries keep their admission across the same publication.
	close(release)
	if got := outcome(t, kept); got != (Outcome{Code: "ok", State: "ready"}) {
		t.Fatal(got)
	}
	drained(t, e)
}

func TestRepublishedEntryDoesNotReviveEarlierWork(t *testing.T) {
	p := publication(t, listedA)
	var reads atomic.Int32
	// Withdraw and restore equal metadata while the first read is running, and
	// ignore cancellation. Only a call admitted afterwards can be disclosed.
	e := published(t, p, execAllow, func(context.Context, Descriptor) (string, error) {
		if reads.Add(1) == 1 {
			publish(t, p)
			publish(t, p, listedA)
		}
		return "ready", nil
	})
	if got := execute(e, context.Background()); got != (Outcome{Code: "unavailable"}) {
		t.Fatal("stale admission disclosed", got)
	}
	if got := execute(e, context.Background()); got != (Outcome{Code: "ok", State: "ready"}) {
		t.Fatal(got)
	}
	drained(t, e)
}

func TestWithdrawalDuringPolicyPreventsRead(t *testing.T) {
	p := publication(t, listedA)
	var reads atomic.Int32
	e := published(t, p, func(context.Context, Descriptor) (bool, error) {
		publish(t, p)
		return true, nil
	}, func(context.Context, Descriptor) (string, error) { reads.Add(1); return "ready", nil })
	if got := execute(e, context.Background()); got != (Outcome{Code: "unavailable"}) {
		t.Fatal(got)
	}
	drained(t, e)
	if reads.Load() != 0 {
		t.Fatal("read started after withdrawal")
	}
}

func TestWithdrawnCallbackRetainsSlotUntilReturn(t *testing.T) {
	p := publication(t, listedA, listedB)
	entered, release := make(chan struct{}), make(chan struct{})
	e, err := NewPublishedExecutor(p, execAllow, execAllow, func(_ context.Context, d Descriptor) (string, error) {
		if d == listedA {
			close(entered)
			<-release
		}
		return "ready", nil
	}, 1, 2*time.Second)
	if err != nil {
		t.Fatal(err)
	}
	done := make(chan Outcome, 1)
	go func() { done <- execute(e, context.Background()) }()
	await(t, entered, "not admitted")
	publish(t, p, listedB)
	if got := outcome(t, done); got != (Outcome{Code: "unavailable"}) {
		t.Fatal(got)
	}
	if got := e.Execute(context.Background(), "fixture-b", listedB.ID); got.Code != "busy" {
		t.Fatal("slot released before the callback returned", got)
	}
	close(release)
	drained(t, e)
}

func TestPublicationConcurrentUse(t *testing.T) {
	p := publication(t, listedA)
	e := published(t, p, execAllow, ready)
	var wg sync.WaitGroup
	wg.Add(1)
	go func() {
		defer wg.Done()
		for i := range 200 {
			id, err := p.Current()
			if err != nil {
				t.Error(err)
				return
			}
			entries := []Descriptor{listedA}
			if i%2 == 0 {
				entries = nil
			}
			if _, _, err := p.Publish(id, entries); err != nil {
				t.Error(err)
				return
			}
		}
	}()
	for range 2 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for range 200 {
				switch got := execute(e, context.Background()); got {
				case Outcome{Code: "ok", State: "ready"}, Outcome{Code: "unavailable"}, Outcome{Code: "busy"}:
				default:
					t.Error("unexpected outcome", got)
				}
			}
		}()
	}
	wg.Wait()
	drained(t, e)
}

func TestWithdrawalStopsSupervisedWorker(t *testing.T) {
	_, dir, root := workerFixture(t)
	python, err := exec.LookPath("python3")
	if err != nil {
		t.Fatal(err)
	}
	alpha, beta := descriptor("alpha", WorkerStatus), descriptor("beta", WorkerStatus)
	p := publication(t, alpha, beta)
	w := probe{python, filepath.Join(dir, "worker_coordinator.py"), root}
	entered := make(chan struct{})
	readErr := make(chan error, 1)
	hanging := published(t, p, execAllow, func(ctx context.Context, d Descriptor) (string, error) {
		close(entered)
		state, err := w.run(ctx, d.Instance, "hang")
		readErr <- err
		return state, err
	})
	done := make(chan Outcome, 1)
	go func() { done <- hanging.Execute(context.Background(), "alpha", WorkerStatus) }()
	await(t, entered, "worker never started")
	// Let the real coordinator take its durable lease before withdrawal.
	launched := false
	for deadline := time.Now().Add(1500 * time.Millisecond); !launched && time.Now().Before(deadline); {
		out, err := exec.Command(python, "-I", "-B", "-c",
			"import sqlite3,sys; print(sqlite3.connect(sys.argv[1], timeout=1).execute('SELECT COUNT(*) FROM starts').fetchone()[0])",
			filepath.Join(root, "alpha", "worker.sqlite3")).Output()
		launched = err == nil && string(out) == "1\n"
	}
	if !launched {
		t.Fatal("no durable launch observed")
	}
	publish(t, p, beta)
	if got := outcome(t, done); got != (Outcome{Code: "unavailable"}) {
		t.Fatal(got)
	}
	drained(t, hanging)
	if err := <-readErr; !errors.Is(err, errWorker) {
		t.Fatal("withdrawn worker reported success")
	}
	e, err := NewPublishedWorkerExecutor(p, execAllow, execAllow, dir, root, 2, 2*time.Second)
	if err != nil {
		t.Fatal(err)
	}
	defer drained(t, e)
	if got := e.Execute(context.Background(), "alpha", WorkerStatus); got != (Outcome{Code: "unavailable"}) {
		t.Fatal("withdrawn worker admitted", got)
	}
	if got := e.Execute(context.Background(), "beta", WorkerStatus); got.State != "ready" {
		t.Fatal(got)
	}
	// Reaching ready again proves the interrupted lease was settled.
	publish(t, p, alpha, beta, descriptor("alpha", "fixture.other.status"))
	if got := e.Execute(context.Background(), "alpha", WorkerStatus); got.State != "ready" {
		t.Fatal(got)
	}
	if got := e.Execute(context.Background(), "alpha", "fixture.other.status"); got != (Outcome{Code: "unavailable"}) {
		t.Fatal("another capability reached the worker", got)
	}
}
