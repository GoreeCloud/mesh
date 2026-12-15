// SPDX-License-Identifier: Apache-2.0
package registry

import "encoding/json"

// EncodeManifest encodes explicit host-supplied descriptors in deterministic
// instance/ID order. It is not a registry export, policy decision, signature,
// or Nexus wire message. No files or connections are opened.
func EncodeManifest(entries []Descriptor) ([]byte, error) {
	validated, err := New(entries)
	if err != nil {
		return nil, ErrInvalidManifest
	}
	type entry struct {
		Instance string `json:"instance"`
		ID       string `json:"id"`
		Version  string `json:"version"`
	}
	wire := struct {
		Schema  string  `json:"schema"`
		Entries []entry `json:"entries"`
	}{Schema: ManifestSchema, Entries: make([]entry, len(validated.entries))}
	for i, d := range validated.entries {
		wire.Entries[i] = entry{Instance: d.Instance, ID: d.ID, Version: d.Version}
	}
	data, err := json.Marshal(wire)
	if err != nil || len(data) > MaxManifestBytes {
		return nil, ErrInvalidManifest
	}
	return data, nil
}
