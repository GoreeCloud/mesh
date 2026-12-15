// SPDX-License-Identifier: Apache-2.0
package registry

// CatalogChanges describes metadata differences, not an admission decision.
// Every slice contains independent values in registry sort order.
type CatalogChanges struct {
	Added, Removed, Unchanged []Descriptor
}

// CompareCatalogs validates two explicitly supplied complete catalogs before
// comparing them. Invalid input returns no partial changes. It does not expose
// an existing registry, modify an executor, or grant discovery or execution.
func CompareCatalogs(previous, proposed []Descriptor) (CatalogChanges, error) {
	old, err := New(previous)
	if err != nil {
		return CatalogChanges{}, err
	}
	next, err := New(proposed)
	if err != nil {
		return CatalogChanges{}, err
	}
	before := make(map[Descriptor]struct{}, len(old.entries))
	after := make(map[Descriptor]struct{}, len(next.entries))
	for _, d := range old.entries {
		before[d] = struct{}{}
	}
	for _, d := range next.entries {
		after[d] = struct{}{}
	}
	var changes CatalogChanges
	for _, d := range old.entries {
		if _, ok := after[d]; !ok {
			changes.Removed = append(changes.Removed, d)
		}
	}
	for _, d := range next.entries {
		if _, ok := before[d]; ok {
			changes.Unchanged = append(changes.Unchanged, d)
		} else {
			changes.Added = append(changes.Added, d)
		}
	}
	return changes, nil
}
