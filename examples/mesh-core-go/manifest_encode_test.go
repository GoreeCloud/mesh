// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"bytes"
	"fmt"
	"reflect"
	"strings"
	"testing"
)

func TestEncodeManifestRoundTrip(t *testing.T) {
	a := Descriptor{Instance: "a", ID: "fixture.alpha.status", Version: "0.2"}
	b := Descriptor{Instance: "b", ID: "fixture.alpha.status", Version: "0.2"}
	c := Descriptor{Instance: "a", ID: "fixture.zeta.status", Version: "0.2"}
	input := []Descriptor{b, c, a}
	data, err := EncodeManifest(input)
	if err != nil {
		t.Fatal(err)
	}
	want := `{"schema":"gc.mesh.local-registry.v1","entries":[{"instance":"a","id":"fixture.alpha.status","version":"0.2"},{"instance":"a","id":"fixture.zeta.status","version":"0.2"},{"instance":"b","id":"fixture.alpha.status","version":"0.2"}]}`
	if string(data) != want || !reflect.DeepEqual(input, []Descriptor{b, c, a}) {
		t.Fatal("unexpected output or input mutation")
	}
	other, err := EncodeManifest([]Descriptor{a, b, c})
	if err != nil || !bytes.Equal(data, other) {
		t.Fatal("output depends on input order", err)
	}
	reg, err := ReadManifest(bytes.NewReader(data))
	if err != nil {
		t.Fatal(err)
	}
	allow := func(Descriptor) (bool, error) { return true, nil }
	if len(reg.Discover("a", nil)) != 0 || !reflect.DeepEqual(reg.Discover("a", allow), []Descriptor{a, c}) || !reflect.DeepEqual(reg.Discover("b", allow), []Descriptor{b}) {
		t.Fatal("round trip changed discovery semantics")
	}
	data[0] = '!'
	if string(other) != want {
		t.Fatal("shared output buffer")
	}
}

func TestEncodeManifestEmptyAndCapacity(t *testing.T) {
	for _, entries := range [][]Descriptor{nil, {}} {
		data, err := EncodeManifest(entries)
		if err != nil || string(data) != `{"schema":"gc.mesh.local-registry.v1","entries":[]}` {
			t.Fatal("empty encoding", err)
		}
		if _, err := ReadManifest(bytes.NewReader(data)); err != nil {
			t.Fatal(err)
		}
	}
	entries := make([]Descriptor, MaxEntries)
	for i := range entries {
		entries[i] = Descriptor{Instance: fmt.Sprintf("%s%04d", strings.Repeat("a", 60), i), ID: "a.b." + strings.Repeat("c", 96), Version: "0.2"}
	}
	if len(entries[0].Instance) != 64 || len(entries[0].ID) != 100 {
		t.Fatal("fixture entries are not at their longest valid size")
	}
	data, err := EncodeManifest(entries)
	if err != nil || len(data) > MaxManifestBytes {
		t.Fatal("maximum valid catalog", err)
	}
	reg, err := ReadManifest(bytes.NewReader(data))
	if err != nil || len(reg.entries) != MaxEntries {
		t.Fatal("maximum round trip", err)
	}
}

func TestEncodeManifestRejectsInvalidEntries(t *testing.T) {
	valid := Descriptor{Instance: "a", ID: "fixture.alpha.status", Version: "0.2"}
	for _, tc := range []struct {
		name    string
		entries []Descriptor
	}{
		{"duplicate", []Descriptor{valid, valid}},
		{"version", []Descriptor{valid, {Instance: "b", ID: valid.ID, Version: "0.3"}}},
		{"invalid instance", []Descriptor{{Instance: "", ID: valid.ID, Version: valid.Version}}},
		{"invalid ID", []Descriptor{{Instance: "a", ID: "invalid", Version: valid.Version}}},
		{"excess entries", make([]Descriptor, MaxEntries+1)},
	} {
		t.Run(tc.name, func(t *testing.T) {
			data, err := EncodeManifest(tc.entries)
			if data != nil || err != ErrInvalidManifest {
				t.Fatal("invalid input returned output or unexpected error", err)
			}
		})
	}
}
