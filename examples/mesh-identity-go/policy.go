// SPDX-License-Identifier: Apache-2.0
package identity

import (
	"context"

	registry "github.com/GoreeCloud/mesh/examples/mesh-core-go"
)

type tokenKey struct{}

// WithToken attaches a caller's token for Policy. The token cannot be read back
// from the context outside this package, so an owner fetch cannot forward it.
// Exchange can only swap it for a token that names the owner.
func WithToken(ctx context.Context, token string) context.Context {
	return context.WithValue(ctx, tokenKey{}, token)
}

// Decision is Mesh's own authorization. It runs only for a verified caller.
type Decision func(Principal, registry.Descriptor) bool

// Policy builds the Mesh decision for an executor: the caller must hold a valid
// token with this scope, and Mesh must allow that caller. The executor runs it
// before the read and again before disclosure, so with online set, a token
// revoked during the read hides the result. The owner decision stays separate.
func (v *Verifier) Policy(scope string, online bool, allow Decision) registry.ExecutionPolicy {
	return func(ctx context.Context, d registry.Descriptor) (bool, error) {
		token, ok := ctx.Value(tokenKey{}).(string)
		if !ok || allow == nil {
			return false, nil
		}
		verify := v.Verify
		if online {
			verify = v.VerifyOnline
		}
		principal, err := verify(ctx, token, scope)
		if err != nil {
			return false, err
		}
		return allow(principal, d), nil
	}
}
