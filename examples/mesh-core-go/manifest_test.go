// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"bytes"
	"errors"
	"fmt"
	"io"
	"strings"
	"testing"
)

func manifest(entries string) string {
	return `{"schema":"gc.mesh.local-registry.v1","entries":[` + entries + `]}`
}

const sampleManifestEntry = `{"instance":"a","id":"fixture.owner.status","version":"0.2"}`

func TestManifestReusesImmutableRegistryAndDiscoveryPolicy(t *testing.T) {
	b := strings.Replace(sampleManifestEntry, `"a"`, `"b"`, 1)
	reg, err := ReadManifest(strings.NewReader(manifest(b + "," + sampleManifestEntry)))
	if err != nil {
		t.Fatal(err)
	}
	if got := reg.Discover("a", nil); len(got) != 0 {
		t.Fatal("manifest granted discovery")
	}
	got := reg.Discover("a", func(Descriptor) (bool, error) { return true, nil })
	want := Descriptor{ID: "fixture.owner.status", Instance: "a", Version: "0.2"}
	if len(got) != 1 || got[0] != want {
		t.Fatal(got)
	}
	got[0].ID = "changed"
	if again := reg.Discover("a", func(Descriptor) (bool, error) { return true, nil }); len(again) != 1 || again[0] != want {
		t.Fatal(again)
	}
}

func TestManifestRejectsMalformedOrAmbiguousMetadata(t *testing.T) {
	for _, tc := range []struct{ name, input string }{
		{"missing", `{"schema":"gc.mesh.local-registry.v1"}`},
		{"schema", `{"schema":"other","entries":[]}`},
		{"duplicate root", `{"schema":"gc.mesh.local-registry.v1","entries":[],"entries":[]}`},
		{"duplicate entry field", manifest(`{"instance":"a","id":"fixture.owner.status","\u0069d":"fixture.other.status","version":"0.2"}`)},
		{"unknown", manifest(`{"instance":"a","id":"fixture.owner.status","version":"0.2","origin":"local"}`)},
		{"duplicate pair", manifest(sampleManifestEntry + "," + sampleManifestEntry)},
		{"invalid identifier", manifest(strings.Replace(sampleManifestEntry, "fixture.owner.status", "invalid", 1))},
		{"unsupported version", manifest(strings.Replace(sampleManifestEntry, "0.2", "0.3", 1))},
		{"trailing object", manifest("") + "{}"},
		{"trailing corrupt", manifest("") + "invalid"},
		{"not array", `{"schema":"gc.mesh.local-registry.v1","entries":null}`},
		{"not string", manifest(`{"instance":"a","id":"fixture.owner.status","version":0.2}`)},
		{"invalid UTF8", strings.Replace(sampleManifestEntry, "status", string([]byte{0xff}), 1)},
	} {
		t.Run(tc.name, func(t *testing.T) {
			reg, err := ReadManifest(strings.NewReader(tc.input))
			if reg != nil || !errors.Is(err, ErrInvalidManifest) {
				t.Fatal("retained invalid metadata", err)
			}
		})
	}
}

func TestManifestInputAndEntryBoundaries(t *testing.T) {
	source := manifest("")
	padded := source + strings.Repeat(" ", MaxManifestBytes-len(source))
	for _, extra := range []string{"", " "} {
		r := strings.NewReader(padded + extra + strings.Repeat(" ", MaxManifestBytes))
		if _, err := ReadManifest(strings.NewReader(padded + extra)); (extra == "") != (err == nil) {
			t.Fatal("wrong byte boundary", err)
		}
		if _, err := ReadManifest(r); !errors.Is(err, ErrInvalidManifest) || r.Len() != len(extra)+MaxManifestBytes-1 {
			t.Fatal("byte rejection did not bound reads", err, r.Len())
		}
	}

	entries := make([]string, MaxEntries+1)
	for i := range entries {
		entries[i] = fmt.Sprintf(`{"instance":"unit-%d","id":"fixture.owner.status","version":"0.2"}`, i)
	}
	if reg, err := ReadManifest(strings.NewReader(manifest(strings.Join(entries[:MaxEntries], ",")))); err != nil || len(reg.entries) != MaxEntries {
		t.Fatal("at-capacity catalog rejected", err)
	}
	if reg, err := ReadManifest(strings.NewReader(manifest(strings.Join(entries, ",")))); reg != nil || !errors.Is(err, ErrInvalidManifest) {
		t.Fatal("oversized catalog returned metadata", err)
	}
}

type readFailure struct{}

func (readFailure) Read(_ []byte) (int, error) { return 0, io.ErrUnexpectedEOF }

func TestManifestReaderErrorsAreRedacted(t *testing.T) {
	r := io.MultiReader(bytes.NewBufferString(manifest("")), readFailure{})
	if reg, err := ReadManifest(r); reg != nil || err != ErrInvalidManifest {
		t.Fatal("partial or raw I/O result", err)
	}
	if reg, err := ReadManifest(nil); reg != nil || err != ErrInvalidManifest {
		t.Fatal("nil reader accepted", err)
	}
}
