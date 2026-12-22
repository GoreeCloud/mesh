// SPDX-License-Identifier: Apache-2.0

// Package identity uses GoreeCloud Identity access tokens in Mesh.
//
// Identity's shared module performs every token check, under the service
// access-token profile that Identity owns. This package adds what belongs to
// Mesh: its own decision, and calls to an owning service for a caller.
// Development only: no real issuer or caller uses it.
package identity

import (
	"context"

	"github.com/GoreeCloud/identity/integrations/oidc/accesstoken"
)

type (
	// Config is supplied by the trusted host. Never derive any of it from a token.
	Config = accesstoken.Config
	// CallerType is assigned by Mesh's own registry, never by a token.
	CallerType = accesstoken.CallerType
	// Principal is a verified caller. Issuer and Subject together identify it.
	Principal = accesstoken.Principal
	// Denied is the error for a refused token. It never contains token data.
	Denied = accesstoken.Denied
)

const (
	Person  = accesstoken.Person
	Service = accesstoken.Service

	InvalidToken      = accesstoken.InvalidToken
	InsufficientScope = accesstoken.InsufficientScope
	Unavailable       = accesstoken.Unavailable
)

// ErrConfiguration reports a host mistake, not a property of a token.
var ErrConfiguration = accesstoken.ErrConfiguration

// Verifier trusts exactly one issuer and answers for Mesh only.
type Verifier struct{ tokens *accesstoken.Verifier }

// Connect reads the issuer's own metadata and returns a verifier for it. Mesh
// accepts no intermediary, because an exchanged token must not travel further.
// Mesh signs in to Identity only with its own key, never with a shared secret.
func Connect(ctx context.Context, c Config) (*Verifier, error) {
	if c.Key == nil || c.Secret != "" {
		return nil, ErrConfiguration
	}
	for _, caller := range c.Callers {
		if caller == accesstoken.Intermediary {
			return nil, ErrConfiguration
		}
	}
	tokens, err := accesstoken.Connect(ctx, c)
	if err != nil {
		return nil, err
	}
	return &Verifier{tokens}, nil
}

// Verify checks a token without asking Identity whether it was revoked. A
// revoked token can still pass until it expires. Use it only for low-impact
// reads, and VerifyOnline for everything else.
func (v *Verifier) Verify(ctx context.Context, token, scope string) (Principal, error) {
	return v.tokens.Verify(ctx, token, scope)
}

// VerifyOnline also asks Identity whether the token is still live. Any failure
// to get a clear answer is a refusal.
func (v *Verifier) VerifyOnline(ctx context.Context, token, scope string) (Principal, error) {
	return v.tokens.VerifyOnline(ctx, token, scope)
}
