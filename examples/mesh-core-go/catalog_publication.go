// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"context"
	"sync"
)

// catalog resolves one exact entry. The returned context ends when that
// particular listing is withdrawn, even if equal metadata is listed again.
type catalog interface {
	lookup(instance, id string) (Descriptor, context.Context, bool)
}

// A standalone registry is immutable, so its listings are never withdrawn.
func (r *Registry) lookup(instance, id string) (Descriptor, context.Context, bool) {
	for _, d := range r.entries {
		if d.Instance == instance && d.ID == id {
			return d, context.Background(), true
		}
	}
	return Descriptor{}, nil, false
}

type listing struct {
	entry    Descriptor
	active   context.Context
	withdraw context.CancelFunc
}

func newListing(d Descriptor) *listing {
	ctx, cancel := context.WithCancel(context.Background())
	return &listing{entry: d, active: ctx, withdraw: cancel}
}

func listingKey(d Descriptor) [2]string { return [2]string{d.Instance, d.ID} }

// CatalogPublication holds the one current revision of a local catalog.
// It is process-local metadata: not a grant, a signature or durable state.
// The zero value is unusable and lists nothing.
type CatalogPublication struct {
	mu       sync.Mutex
	current  *CatalogRevision
	listings map[[2]string]*listing
}

// NewCatalogPublication publishes the first revision of a new local sequence.
func NewCatalogPublication(entries []Descriptor) (*CatalogPublication, error) {
	first, err := NewCatalogRevision(entries)
	if err != nil {
		return nil, err
	}
	p := &CatalogPublication{current: first, listings: make(map[[2]string]*listing, len(first.entries))}
	for _, d := range first.entries {
		p.listings[listingKey(d)] = newListing(d)
	}
	return p, nil
}

func (p *CatalogPublication) snapshot() *CatalogRevision {
	if p == nil {
		return nil
	}
	p.mu.Lock()
	defer p.mu.Unlock()
	return p.current
}

// Current returns the identity a trusted host must present to replace it.
func (p *CatalogPublication) Current() (RevisionID, error) {
	return p.snapshot().ID()
}

// Publish replaces the complete catalog only if expected is still current.
// Exactly one of several concurrent writers sharing a base can change it.
// Removed entries are withdrawn before Publish returns: bound executors refuse
// them, cancel their admitted work and do not disclose its result. Publish does
// not wait for callbacks to return; use Executor.Shutdown to observe a drain.
// Identical content is a no-op. On error the current catalog is unchanged.
func (p *CatalogPublication) Publish(expected RevisionID, entries []Descriptor) (RevisionID, CatalogChanges, error) {
	if p == nil {
		return RevisionID{}, CatalogChanges{}, ErrInvalidRevision
	}
	p.mu.Lock()
	defer p.mu.Unlock()
	next, changes, err := p.current.PlanReplacement(expected, entries)
	if err != nil {
		return RevisionID{}, CatalogChanges{}, err
	}
	// Removals first, so a changed descriptor can reuse the same key.
	for _, d := range changes.Removed {
		key := listingKey(d)
		p.listings[key].withdraw()
		delete(p.listings, key)
	}
	for _, d := range changes.Added {
		p.listings[listingKey(d)] = newListing(d)
	}
	p.current = next
	return next.id, changes, nil
}

func (p *CatalogPublication) lookup(instance, id string) (Descriptor, context.Context, bool) {
	p.mu.Lock()
	defer p.mu.Unlock()
	l, ok := p.listings[[2]string{instance, id}]
	if !ok {
		return Descriptor{}, nil, false
	}
	return l.entry, l.active, true
}

// Discover applies Registry.Discover to the current revision. The host policy
// runs without holding the publication lock. An entry withdrawn while policy
// was running is omitted. The result can become stale after it is returned.
func (p *CatalogPublication) Discover(instance string, policy Policy) []Descriptor {
	out := make([]Descriptor, 0)
	if p == nil || !validInstance(instance) || policy == nil {
		return out
	}
	p.mu.Lock()
	var candidates []*listing
	if p.current != nil {
		for _, d := range p.current.entries {
			if d.Instance == instance {
				candidates = append(candidates, p.listings[listingKey(d)])
			}
		}
	}
	p.mu.Unlock()
	allowed := candidates[:0]
	for _, l := range candidates {
		if l.active.Err() == nil && permitted(policy, l.entry) {
			allowed = append(allowed, l)
		}
	}
	// One final check for all entries, after every policy call has returned.
	p.mu.Lock()
	defer p.mu.Unlock()
	for _, l := range allowed {
		if l.active.Err() == nil {
			out = append(out, l.entry)
		}
	}
	return out
}
