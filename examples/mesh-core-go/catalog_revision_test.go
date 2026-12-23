// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"crypto/sha256"
	"errors"
	"math"
	"reflect"
	"sync"
	"testing"
)

func revisionID(t *testing.T, r *CatalogRevision) RevisionID {
	t.Helper()
	id, err := r.ID()
	if err != nil {
		t.Fatal(err)
	}
	return id
}

func TestCatalogRevisionDeterministicAndImmutable(t *testing.T) {
	a := descriptor("alpha", "fixture.a.status")
	b := descriptor("beta", a.ID)
	input := []Descriptor{b, a}
	r, err := NewCatalogRevision(input)
	if err != nil {
		t.Fatal(err)
	}
	id := revisionID(t, r)
	encoded, err := EncodeManifest([]Descriptor{a, b})
	if err != nil || id.Generation != 1 || id.Digest != sha256.Sum256(encoded) {
		t.Fatal("unexpected revision identity")
	}
	input[0] = a
	other, err := NewCatalogRevision([]Descriptor{a, b})
	if err != nil || revisionID(t, other) != id {
		t.Fatal("input ordering changed identity")
	}
	next, changes, err := r.PlanReplacement(id, []Descriptor{a, b})
	if err != nil || next != r || len(changes.Unchanged) != 2 || len(changes.Added) != 0 || len(changes.Removed) != 0 {
		t.Fatal("no-op changed revision")
	}
	changes.Unchanged[0] = b
	_, changes, err = r.PlanReplacement(id, []Descriptor{a, b})
	if err != nil || !reflect.DeepEqual(changes.Unchanged, []Descriptor{a, b}) || revisionID(t, r) != id {
		t.Fatal("snapshot changed")
	}
}

func TestCatalogRevisionRejectsStaleAndRepeatedContent(t *testing.T) {
	a := descriptor("alpha", "fixture.a.status")
	b := descriptor("alpha", "fixture.b.status")
	r, err := NewCatalogRevision([]Descriptor{a})
	if err != nil {
		t.Fatal(err)
	}
	first := revisionID(t, r)
	next, changes, err := r.PlanReplacement(first, []Descriptor{b})
	if err != nil || !reflect.DeepEqual(changes, CatalogChanges{Added: []Descriptor{b}, Removed: []Descriptor{a}}) {
		t.Fatal("replacement comparison")
	}
	second := revisionID(t, next)
	if second.Generation != 2 || second.Digest == first.Digest {
		t.Fatal("revision not advanced")
	}
	again, _, err := next.PlanReplacement(second, []Descriptor{a})
	if err != nil {
		t.Fatal(err)
	}
	third := revisionID(t, again)
	if third.Generation != 3 || third.Digest != first.Digest || third == first {
		t.Fatal("repeated content confused with earlier revision")
	}
	for _, stale := range []RevisionID{first, second, {Generation: third.Generation, Digest: second.Digest}} {
		proposed, diff, err := again.PlanReplacement(stale, nil)
		if proposed != nil || !reflect.DeepEqual(diff, CatalogChanges{}) || !errors.Is(err, ErrStaleRevision) {
			t.Fatal("stale replacement accepted")
		}
	}
	if revisionID(t, r) != first || revisionID(t, next) != second {
		t.Fatal("earlier snapshots mutated")
	}
}

func TestCatalogRevisionInvalidAndOverflow(t *testing.T) {
	a := descriptor("alpha", "fixture.a.status")
	for _, r := range []*CatalogRevision{nil, {}} {
		if _, err := r.ID(); !errors.Is(err, ErrInvalidRevision) {
			t.Fatal("invalid revision identity")
		}
		if next, _, err := r.PlanReplacement(RevisionID{}, nil); next != nil || !errors.Is(err, ErrInvalidRevision) {
			t.Fatal("invalid revision accepted")
		}
	}
	for _, bad := range [][]Descriptor{{a, a}, make([]Descriptor, MaxEntries+1), {{ID: a.ID, Instance: a.Instance, Version: "0.1"}}} {
		if r, err := NewCatalogRevision(bad); r != nil || !errors.Is(err, ErrInvalidRevision) {
			t.Fatal("invalid initial catalog")
		}
		r, err := NewCatalogRevision(nil)
		if err != nil {
			t.Fatal(err)
		}
		if n, c, err := r.PlanReplacement(revisionID(t, r), bad); n != nil || !reflect.DeepEqual(c, CatalogChanges{}) || !errors.Is(err, ErrInvalidRevision) {
			t.Fatal("invalid replacement")
		}
	}
	r, err := makeRevision([]Descriptor{a}, math.MaxUint64)
	if err != nil {
		t.Fatal(err)
	}
	id := revisionID(t, r)
	if n, _, err := r.PlanReplacement(id, nil); n != nil || !errors.Is(err, ErrInvalidRevision) {
		t.Fatal("generation wrapped")
	}
	if n, _, err := r.PlanReplacement(id, []Descriptor{a}); n != r || err != nil {
		t.Fatal("valid no-op refused")
	}
}

func TestCatalogRevisionConcurrentPlanning(t *testing.T) {
	a := descriptor("alpha", "fixture.a.status")
	r, err := NewCatalogRevision(nil)
	if err != nil {
		t.Fatal(err)
	}
	id := revisionID(t, r)
	var wg sync.WaitGroup
	for range 16 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			next, diff, err := r.PlanReplacement(id, []Descriptor{a})
			if err != nil || next.id.Generation != 2 || len(diff.Added) != 1 {
				t.Error("inconsistent concurrent plan")
			}
		}()
	}
	wg.Wait()
	if revisionID(t, r) != id {
		t.Fatal("planning modified base")
	}
}
