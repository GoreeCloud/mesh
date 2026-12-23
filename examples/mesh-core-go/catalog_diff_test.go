// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"errors"
	"reflect"
	"testing"
)

func TestCompareCatalogs(t *testing.T) {
	a := descriptor("alpha", "fixture.a.status")
	b := descriptor("beta", a.ID)
	c := descriptor("alpha", "fixture.c.status")
	d := descriptor("gamma", a.ID)
	old := []Descriptor{b, a}
	next := []Descriptor{d, c, b}
	want := CatalogChanges{Added: []Descriptor{c, d}, Removed: []Descriptor{a}, Unchanged: []Descriptor{b}}
	got, err := CompareCatalogs(old, next)
	if err != nil || !reflect.DeepEqual(got, want) {
		t.Fatalf("unexpected changes: %v, %v", got, err)
	}
	got.Added[0] = a
	got.Removed[0] = d
	got.Unchanged[0] = c
	if !reflect.DeepEqual(old, []Descriptor{b, a}) || !reflect.DeepEqual(next, []Descriptor{d, c, b}) {
		t.Fatal("input changed")
	}
	got, err = CompareCatalogs([]Descriptor{a, b}, []Descriptor{b, c, d})
	if err != nil || !reflect.DeepEqual(got, want) {
		t.Fatal("comparison depends on input order or earlier output")
	}
}

func TestCompareCatalogsEmptyAndInvalid(t *testing.T) {
	d := descriptor("alpha", "fixture.a.status")
	got, err := CompareCatalogs(nil, nil)
	if err != nil || !reflect.DeepEqual(got, CatalogChanges{}) {
		t.Fatal("empty comparison")
	}
	for _, input := range [][]Descriptor{{d, d}, {{ID: d.ID, Instance: d.Instance, Version: "0.1"}}, make([]Descriptor, MaxEntries+1)} {
		for _, pair := range [][2][]Descriptor{{input, {d}}, {{d}, input}} {
			got, err := CompareCatalogs(pair[0], pair[1])
			if !errors.Is(err, ErrInvalidRegistry) || !reflect.DeepEqual(got, CatalogChanges{}) {
				t.Fatal("invalid comparison returned partial state")
			}
		}
	}
	got, err = CompareCatalogs(nil, []Descriptor{d})
	if err != nil || !reflect.DeepEqual(got, CatalogChanges{Added: []Descriptor{d}}) {
		t.Fatal("initial catalog")
	}
	got, err = CompareCatalogs([]Descriptor{d}, nil)
	if err != nil || !reflect.DeepEqual(got, CatalogChanges{Removed: []Descriptor{d}}) {
		t.Fatal("empty replacement")
	}
}

func TestCompareCatalogsMaximum(t *testing.T) {
	old := make([]Descriptor, MaxEntries)
	next := make([]Descriptor, MaxEntries)
	for i := range old {
		old[i] = descriptor("alpha", "fixture.status."+string(rune('a'+i/676))+string(rune('a'+i/26%26))+string(rune('a'+i%26)))
		next[MaxEntries-1-i] = old[i]
	}
	got, err := CompareCatalogs(old, next)
	if err != nil || len(got.Added) != 0 || len(got.Removed) != 0 || !reflect.DeepEqual(got.Unchanged, old) {
		t.Fatal("maximum catalog comparison")
	}
}
