// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"io"
	"reflect"
	"strings"
	"testing"
	"testing/iotest"
)

// Exercise ordinary reader behavior and equivalent local JSON representations.
// All data is synthetic; the registry is an offline metadata fixture.
func TestManifestEquivalentReaderEncodings(t *testing.T) {
	const compact = `{"schema":"gc.mesh.local-registry.v1","entries":[{"instance":"local","id":"fixture.zeta.status","version":"0.2"},{"instance":"local","id":"fixture.alpha.status","version":"0.2"}]}`
	const formatted = `{
		"entries": [
			{"version":"0.2","id":"fixture.alpha.status","instance":"local"},
			{"id":"fixture.zeta.status","instance":"local","version":"0.2"}
		],
		"schema":"gc.mesh.local-registry.v1"
	}`
	want := []Descriptor{
		{ID: "fixture.alpha.status", Instance: "local", Version: "0.2"},
		{ID: "fixture.zeta.status", Instance: "local", Version: "0.2"},
	}
	for _, encoding := range []struct{ name, input string }{
		{"compact", compact},
		{"formatted", formatted},
	} {
		for _, reader := range []struct {
			name string
			wrap func(io.Reader) io.Reader
		}{
			{"ordinary", func(r io.Reader) io.Reader { return r }},
			{"one-byte", iotest.OneByteReader},
			{"half", iotest.HalfReader},
			{"data-with-eof", iotest.DataErrReader},
		} {
			t.Run(encoding.name+"/"+reader.name, func(t *testing.T) {
				reg, err := ReadManifest(reader.wrap(strings.NewReader(encoding.input)))
				if err != nil {
					t.Fatal(err)
				}
				got := reg.Discover("local", func(Descriptor) (bool, error) { return true, nil })
				if !reflect.DeepEqual(got, want) {
					t.Fatalf("unexpected sorted metadata: %v", got)
				}
			})
		}
	}
}
