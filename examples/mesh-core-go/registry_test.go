// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"errors"
	"reflect"
	"strings"
	"sync"
	"testing"
)

func descriptor(instance, id string) Descriptor {
	return Descriptor{Instance: instance, ID: id, Version: "0.2"}
}

func allow(Descriptor) (bool, error) { return true, nil }

func TestBoundedImmutableDiscovery(t *testing.T) {
	a := descriptor("fixture-a", "fixture.alpha.status")
	b := descriptor("fixture-a", "fixture.beta.status")
	c := descriptor("fixture-b", a.ID)
	input := []Descriptor{b, c, a}
	r, err := New(input)
	if err != nil {
		t.Fatal(err)
	}
	input[0] = c
	if got := r.Discover("fixture-a", allow); !reflect.DeepEqual(got, []Descriptor{a, b}) {
		t.Fatalf("unexpected sorted discovery: %v", got)
	}
	got := r.Discover("fixture-a", allow)
	got[0] = c
	if got := r.Discover("fixture-a", allow); !reflect.DeepEqual(got, []Descriptor{a, b}) {
		t.Fatal("mutable registry projection")
	}
	if got := r.Discover("fixture-b", allow); !reflect.DeepEqual(got, []Descriptor{c}) {
		t.Fatal("instance boundary")
	}
}

func TestPolicyAndUnknownDeny(t *testing.T) {
	a := descriptor("fixture-a", "fixture.alpha.status")
	b := descriptor("fixture-b", a.ID)
	r, err := New([]Descriptor{a, b})
	if err != nil {
		t.Fatal(err)
	}
	for _, policy := range []Policy{
		nil,
		func(Descriptor) (bool, error) { return false, nil },
		func(Descriptor) (bool, error) { return true, errors.New("unavailable") },
		func(Descriptor) (bool, error) { panic("unavailable") },
	} {
		if len(r.Discover("fixture-a", policy)) != 0 {
			t.Fatal("unexpected policy grant")
		}
	}
	calls := 0
	policy := func(d Descriptor) (bool, error) {
		calls++
		if d.Instance != "fixture-a" {
			t.Fatal("foreign descriptor reached policy")
		}
		return true, nil
	}
	for _, name := range []string{"", "unknown", "fixture-a\n"} {
		if len(r.Discover(name, policy)) != 0 {
			t.Fatal("unexpected unknown grant")
		}
	}
	if calls != 0 || len(r.Discover("fixture-a", policy)) != 1 || calls != 1 {
		t.Fatal("policy scope")
	}
}

func TestRejectInvalidAndDuplicate(t *testing.T) {
	for _, id := range []string{"", "one.two", "a..c", "a.b.c-", "a.b.C", "a.b.1", "a.b.c\n", "a.b." + strings.Repeat("c", 97)} {
		if _, err := New([]Descriptor{descriptor("fixture-a", id)}); !errors.Is(err, ErrInvalidRegistry) {
			t.Fatal("invalid identifier accepted")
		}
	}
	for _, instance := range []string{"", "1", "A", "a-", strings.Repeat("a", 65)} {
		if _, err := New([]Descriptor{descriptor(instance, "a.b.c")}); !errors.Is(err, ErrInvalidRegistry) {
			t.Fatal("invalid instance accepted")
		}
	}
	d := descriptor("fixture-a", "a.b.c")
	for _, entries := range [][]Descriptor{{d, d}, {{ID: d.ID, Instance: d.Instance, Version: "0.1"}}, make([]Descriptor, MaxEntries+1)} {
		if _, err := New(entries); !errors.Is(err, ErrInvalidRegistry) {
			t.Fatal("invalid registry accepted")
		}
	}
}

func TestConcurrentReadOnlyDiscovery(t *testing.T) {
	d := descriptor("fixture-a", "a.b.c")
	r, err := New([]Descriptor{d})
	if err != nil {
		t.Fatal(err)
	}
	var wg sync.WaitGroup
	for range 16 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for range 32 {
				got := r.Discover("fixture-a", allow)
				if len(got) != 1 || got[0] != d {
					t.Error("inconsistent discovery")
					return
				}
				got[0].ID = "changed"
			}
		}()
	}
	wg.Wait()
}

func TestEmptyAndNil(t *testing.T) {
	r, err := New(nil)
	if err != nil || len(r.Discover("fixture-a", allow)) != 0 {
		t.Fatal("empty catalog")
	}
	var empty *Registry
	if len(empty.Discover("fixture-a", allow)) != 0 {
		t.Fatal("nil catalog")
	}
}
