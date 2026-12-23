// SPDX-License-Identifier: Apache-2.0
// Package registry is a development-only, immutable capability index.
package registry

import (
	"errors"
	"sort"
	"strings"
)

// MaxEntries bounds one catalog. MaxManifestBytes must hold this many entries
// at their longest valid size.
const MaxEntries = 1024

var ErrInvalidRegistry = errors.New("invalid capability registry")

// Descriptor is local routing metadata, not a Nexus wire descriptor or grant.
type Descriptor struct {
	ID       string
	Instance string
	Version  string
}

// Registry contains only reviewed, host-supplied metadata. It stores no secrets,
// origins, owner payloads, or executable callbacks.
type Registry struct {
	entries []Descriptor
}

// Policy is supplied by the trusted host. A true result permits discovery only,
// never owner invocation. Nil, errors and panics deny.
type Policy func(Descriptor) (bool, error)

func identifier(value string) bool {
	if len(value) == 0 || len(value) > 100 {
		return false
	}
	parts := strings.Split(value, ".")
	if len(parts) < 3 {
		return false
	}
	for _, part := range parts {
		if len(part) == 0 || part[0] < 'a' || part[0] > 'z' || part[len(part)-1] == '-' {
			return false
		}
		for _, c := range part {
			if !(c >= 'a' && c <= 'z' || c >= '0' && c <= '9' || c == '-') {
				return false
			}
		}
	}
	return true
}

func validInstance(value string) bool {
	if len(value) == 0 || len(value) > 64 || value[0] < 'a' || value[0] > 'z' {
		return false
	}
	for _, c := range value {
		if !(c >= 'a' && c <= 'z' || c >= '0' && c <= '9' || c == '-') {
			return false
		}
	}
	return value[len(value)-1] != '-'
}

// New snapshots a bounded host-provided catalog. Duplicate instance/ID pairs
// are rejected, including version conflicts; different instances stay distinct.
func New(entries []Descriptor) (*Registry, error) {
	if len(entries) > MaxEntries {
		return nil, ErrInvalidRegistry
	}
	copied := make([]Descriptor, len(entries))
	seen := make(map[[2]string]struct{}, len(entries))
	for i, d := range entries {
		if !identifier(d.ID) || !validInstance(d.Instance) || d.Version != "0.2" {
			return nil, ErrInvalidRegistry
		}
		key := [2]string{d.Instance, d.ID}
		if _, exists := seen[key]; exists {
			return nil, ErrInvalidRegistry
		}
		seen[key] = struct{}{}
		copied[i] = d
	}
	sort.Slice(copied, func(i, j int) bool {
		if copied[i].Instance == copied[j].Instance {
			return copied[i].ID < copied[j].ID
		}
		return copied[i].Instance < copied[j].Instance
	})
	return &Registry{entries: copied}, nil
}

func permitted(policy Policy, d Descriptor) (ok bool) {
	defer func() {
		if recover() != nil {
			ok = false
		}
	}()
	if policy == nil {
		return false
	}
	allowed, err := policy(d)
	return err == nil && allowed
}

// Discover returns a fresh sorted projection for one explicitly selected
// instance. The host must enforce policy independently of caller-supplied input.
// The callback must be local, bounded, synchronous and concurrency-safe.
func (r *Registry) Discover(instance string, policy Policy) []Descriptor {
	out := make([]Descriptor, 0)
	if r == nil || !validInstance(instance) || policy == nil {
		return out
	}
	for _, d := range r.entries {
		if d.Instance == instance && permitted(policy, d) {
			out = append(out, d)
		}
	}
	return out
}
