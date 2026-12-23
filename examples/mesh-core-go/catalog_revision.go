// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"crypto/sha256"
	"errors"
	"math"
)

var ErrInvalidRevision = errors.New("invalid catalog revision")
var ErrStaleRevision = errors.New("stale catalog revision")

// RevisionID identifies a local snapshot, not its source or authority.
// Generation is meaningful only within a host-managed revision sequence.
type RevisionID struct {
	Generation uint64
	Digest     [sha256.Size]byte
}

// CatalogRevision is an immutable metadata snapshot, separate from executors.
// Its zero value is invalid. No active registry is replaced by this type.
type CatalogRevision struct {
	id      RevisionID
	entries []Descriptor
}

// NewCatalogRevision creates the initial revision of a local sequence.
func NewCatalogRevision(entries []Descriptor) (*CatalogRevision, error) {
	return makeRevision(entries, 1)
}

func makeRevision(entries []Descriptor, generation uint64) (*CatalogRevision, error) {
	validated, err := New(entries)
	if err != nil || generation == 0 {
		return nil, ErrInvalidRevision
	}
	encoded, err := EncodeManifest(validated.entries)
	if err != nil {
		return nil, ErrInvalidRevision
	}
	return &CatalogRevision{
		id:      RevisionID{Generation: generation, Digest: sha256.Sum256(encoded)},
		entries: validated.entries,
	}, nil
}

// ID returns a value copy, never a mutable reference to snapshot state.
func (r *CatalogRevision) ID() (RevisionID, error) {
	if r == nil || r.id.Generation == 0 {
		return RevisionID{}, ErrInvalidRevision
	}
	return r.id, nil
}

// PlanReplacement validates a proposed complete catalog against this exact
// snapshot. It returns an immutable successor and comparison, or no result.
// It does not publish the successor or serialize independent writers.
// The host must compare against its actual current revision at publication.
func (r *CatalogRevision) PlanReplacement(expected RevisionID, entries []Descriptor) (*CatalogRevision, CatalogChanges, error) {
	id, err := r.ID()
	if err != nil {
		return nil, CatalogChanges{}, err
	}
	if id != expected {
		return nil, CatalogChanges{}, ErrStaleRevision
	}
	next, err := makeRevision(entries, id.Generation)
	if err != nil {
		return nil, CatalogChanges{}, err
	}
	changes, err := CompareCatalogs(r.entries, next.entries)
	if err != nil {
		return nil, CatalogChanges{}, ErrInvalidRevision
	}
	if len(changes.Added) == 0 && len(changes.Removed) == 0 {
		return r, changes, nil
	}
	if id.Generation == math.MaxUint64 {
		return nil, CatalogChanges{}, ErrInvalidRevision
	}
	next.id.Generation++
	return next, changes, nil
}
