// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"unicode/utf8"
)

const ManifestSchema = "gc.mesh.local-registry.v1"
const MaxManifestBytes = 256 * 1024

var ErrInvalidManifest = errors.New("invalid local registry manifest")

// ReadManifest reads local routing metadata, not an owner registration,
// policy, credential, network locator, or Nexus wire message. The host
// chooses and bounds the input stream separately; a byte cap is not a timeout.
func ReadManifest(r io.Reader) (*Registry, error) {
	if r == nil {
		return nil, ErrInvalidManifest
	}
	data, err := io.ReadAll(io.LimitReader(r, MaxManifestBytes+1))
	if err != nil || len(data) > MaxManifestBytes || !utf8.Valid(data) {
		return nil, ErrInvalidManifest
	}
	d := json.NewDecoder(bytes.NewReader(data))
	var schema string
	var entries []Descriptor
	err = readFields(d, 2, func(key string) error {
		switch key {
		case "schema":
			schema, err = readString(d)
			return err
		case "entries":
			entries, err = readEntries(d)
			return err
		}
		return ErrInvalidManifest
	})
	if err != nil || schema != ManifestSchema {
		return nil, ErrInvalidManifest
	}
	if _, err := d.Token(); !errors.Is(err, io.EOF) {
		return nil, ErrInvalidManifest
	}
	registry, err := New(entries)
	if err != nil {
		return nil, ErrInvalidManifest
	}
	return registry, nil
}

func expectDelimiter(d *json.Decoder, want json.Delim) error {
	value, err := d.Token()
	if err != nil || value != want {
		return ErrInvalidManifest
	}
	return nil
}

// Token-level key checks prevent the default JSON last-value-wins behavior.
func readFields(d *json.Decoder, count int, consume func(string) error) error {
	if err := expectDelimiter(d, '{'); err != nil {
		return err
	}
	seen := make(map[string]bool, count)
	for d.More() {
		key, err := readString(d)
		if err != nil || seen[key] || len(seen) == count {
			return ErrInvalidManifest
		}
		seen[key] = true
		if err := consume(key); err != nil {
			return err
		}
	}
	if len(seen) != count {
		return ErrInvalidManifest
	}
	return expectDelimiter(d, '}')
}

func readString(d *json.Decoder) (string, error) {
	token, err := d.Token()
	s, ok := token.(string)
	if err != nil || !ok {
		return "", ErrInvalidManifest
	}
	return s, nil
}

func readEntries(d *json.Decoder) ([]Descriptor, error) {
	if err := expectDelimiter(d, '['); err != nil {
		return nil, err
	}
	var entries []Descriptor
	for d.More() {
		if len(entries) == MaxEntries {
			return nil, ErrInvalidManifest
		}
		var entry Descriptor
		err := readFields(d, 3, func(key string) error {
			value, err := readString(d)
			if err != nil {
				return err
			}
			switch key {
			case "id":
				entry.ID = value
			case "instance":
				entry.Instance = value
			case "version":
				entry.Version = value
			default:
				return ErrInvalidManifest
			}
			return nil
		})
		if err != nil {
			return nil, err
		}
		entries = append(entries, entry)
	}
	return entries, expectDelimiter(d, ']')
}
