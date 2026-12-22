// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"fmt"
	"testing"
)

func full(n int) []Descriptor {
	out := make([]Descriptor, n)
	for i := range out {
		out[i] = Descriptor{ID: fmt.Sprintf("fixture.tool.t%d", i), Instance: "alpha", Version: "0.2"}
	}
	return out
}

func TestRegistryAcceptsExactlyTheLimit(t *testing.T) {
	reg, err := New(full(MaxEntries))
	if err != nil {
		t.Fatal(err)
	}
	if got := reg.Discover("alpha", func(Descriptor) (bool, error) { return true, nil }); len(got) != MaxEntries {
		t.Fatalf("discovered %d of %d", len(got), MaxEntries)
	}
	if reg, err := New(full(MaxEntries + 1)); reg != nil || err != ErrInvalidRegistry {
		t.Fatal("one entry over the limit was accepted")
	}
}

// A full catalog must still go through revision, publication and replacement.
func TestFullCatalogCanBePublishedAndReplaced(t *testing.T) {
	entries := full(MaxEntries)
	p, err := NewCatalogPublication(entries)
	if err != nil {
		t.Fatal(err)
	}
	first, err := p.Current()
	if err != nil {
		t.Fatal(err)
	}
	next, changes, err := p.Publish(first, entries[1:])
	if err != nil || len(changes.Removed) != 1 || len(changes.Unchanged) != MaxEntries-1 {
		t.Fatal("replacement failed", err)
	}
	if _, _, err := p.Publish(next, full(MaxEntries+1)); err == nil {
		t.Fatal("oversized replacement was accepted")
	}
	if got := p.Discover("alpha", func(Descriptor) (bool, error) { return true, nil }); len(got) != MaxEntries-1 {
		t.Fatalf("a refused replacement changed the catalog: %d", len(got))
	}
}

func BenchmarkDiscoverFullCatalog(b *testing.B) {
	reg, err := New(full(MaxEntries))
	if err != nil {
		b.Fatal(err)
	}
	for b.Loop() {
		reg.Discover("alpha", func(Descriptor) (bool, error) { return true, nil })
	}
}
