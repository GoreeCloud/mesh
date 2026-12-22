// SPDX-License-Identifier: Apache-2.0
package identity

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"

	"github.com/GoreeCloud/identity/integrations/oidc/accesstoken"
	registry "github.com/GoreeCloud/mesh/examples/mesh-core-go"
)

const ownerScope = "wardveil.status.read"

// swaps makes the stand-in offer exchange. It answers with c, signed.
func (i *issuer) swaps(t *testing.T, c claims, extra claims) *[]url.Values {
	t.Helper()
	var forms []url.Values
	token := sign(t, c, nil, signingKey)
	i.set(func() {
		i.override["openid-configuration"] = func(w http.ResponseWriter, _ *http.Request) {
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(claims{"issuer": i.name(), "jwks_uri": i.name() + "/certs",
				"introspection_endpoint": i.name() + "/introspect", "token_endpoint": i.name() + "/token"})
		}
		i.override["token"] = func(w http.ResponseWriter, r *http.Request) {
			id, password, _ := r.BasicAuth()
			if r.Method != http.MethodPost || r.URL.RawQuery != "" || id != "mesh-api" || password != "synthetic+secret%2Fwith%2Breserved" {
				w.WriteHeader(http.StatusUnauthorized)
				return
			}
			_ = r.ParseForm()
			forms = append(forms, r.PostForm)
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(with(claims{"access_token": token, "issued_token_type": "urn:ietf:params:oauth:token-type:access_token", "token_type": "Bearer"}, extra))
		}
	})
	return &forms
}

func swapped(c claims) claims {
	return with(c, claims{"aud": "wardveil-api", "client_id": "mesh-api", "azp": "mesh-api", "scope": ownerScope, "jti": "token-2"})
}

func TestForwardKeepsTheCallerAndNamesOneOwner(t *testing.T) {
	i := newIssuer(t)
	person := i.person()
	original := sign(t, person, nil, signingKey)
	forms := i.swaps(t, swapped(person), nil)
	_, ownerToken, err := i.connect(t).Forward(scope, ownerScope, i.allow)
	if err != nil {
		t.Fatal(err)
	}
	_, err = ownerToken(t.Context())
	denied(t, err, InvalidToken, "size")
	if len(*forms) != 0 {
		t.Fatal("an anonymous call was exchanged")
	}
	token, err := ownerToken(WithToken(t.Context(), original))
	if err != nil || token == "" || token == original || len(*forms) != 1 || (*forms)[0].Get("audience") != "wardveil-api" {
		t.Fatal("unexpected exchange", err)
	}
	i.swaps(t, with(swapped(person), claims{"sub": "subject-2"}), nil)
	_, err = ownerToken(WithToken(t.Context(), original))
	denied(t, err, Unavailable, "exchange_mismatch")
}

func TestForwardConfiguration(t *testing.T) {
	i := newIssuer(t)
	i.swaps(t, swapped(i.person()), nil)
	v := i.connect(t)
	for _, forwards := range []string{"", "mesh.status.read", "wardveil.status.write"} {
		if policy, token, err := v.Forward(scope, forwards, i.allow); policy != nil || token != nil || !errors.Is(err, ErrConfiguration) {
			t.Errorf("accepted %q", forwards)
		}
	}
	if _, _, err := v.Forward(scope, ownerScope, nil); !errors.Is(err, ErrConfiguration) {
		t.Error("accepted a missing Mesh decision")
	}
	if _, _, err := (*Verifier)(nil).Forward(scope, ownerScope, i.allow); !errors.Is(err, ErrConfiguration) {
		t.Error("accepted a missing verifier")
	}
}

// The exchanged token still works at the owner after the original is revoked.
// The decision that comes with it must hide the answer.
func TestForwardAlwaysChecksTheOriginalAgain(t *testing.T) {
	i := newIssuer(t)
	person := i.person()
	i.swaps(t, swapped(person), nil)
	i.activate(person)
	policy, ownerToken, err := i.connect(t).Forward(scope, ownerScope, i.allow)
	if err != nil {
		t.Fatal(err)
	}
	var seen []string
	owner := decidingOwner(t, i, func(Principal) bool { return true }, &seen)
	p := newPathWith(t, policy, func(ctx context.Context, d registry.Descriptor) (int, []byte, error) {
		token, err := ownerToken(ctx)
		if err != nil {
			return 0, nil, err
		}
		code, body, err := fetchFrom(owner.URL, token)(ctx, d)
		i.set(func() { i.live = claims{"active": false} })
		if code != http.StatusOK {
			t.Error("the owner refused", code)
		}
		return code, body, err
	})
	if got := p.read(t, sign(t, person, nil, signingKey), "alpha"); got != hidden || len(seen) != 1 {
		t.Fatal("answer disclosed after revocation", got)
	}
}

// decidingOwner is a stand-in for an owner that checks the exchanged token and
// decides for itself. It has no Mesh credential.
func decidingOwner(t *testing.T, i *issuer, may func(Principal) bool, seen *[]string) *httptest.Server {
	config := i.config()
	config.Audience, config.Callers = "wardveil-api", map[string]CallerType{"mesh-api": accesstoken.Intermediary}
	v, err := accesstoken.Connect(t.Context(), config)
	if err != nil {
		t.Fatal(err)
	}
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		token := strings.TrimPrefix(r.Header.Get("Authorization"), "Bearer ")
		*seen = append(*seen, token)
		who, err := v.Verify(r.Context(), token, ownerScope)
		if err != nil || !may(who) {
			w.WriteHeader(http.StatusForbidden)
			return
		}
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		_, _ = fmt.Fprintf(w, `{"schema_version":"wardveil.status.v1","state":"ok","observed_at":"%s"}`+"\n", time.Now().UTC().Format("2006-01-02T15:04:05.000Z"))
	}))
	t.Cleanup(s.Close)
	return s
}

func TestOwnerDecidesForTheRealCaller(t *testing.T) {
	i := newIssuer(t)
	person := i.person()
	original := sign(t, person, nil, signingKey)
	forms := i.swaps(t, swapped(person), nil)
	i.activate(person)
	policy, ownerToken, err := i.connect(t).Forward(scope, ownerScope, i.allow)
	if err != nil {
		t.Fatal(err)
	}
	var seen []string
	permitted := true
	owner := decidingOwner(t, i, func(p Principal) bool { return permitted && p.Subject == "subject-1" }, &seen)
	p := newPathWith(t, policy, func(ctx context.Context, d registry.Descriptor) (int, []byte, error) {
		token, err := ownerToken(ctx)
		if err != nil {
			return 0, nil, err
		}
		return fetchFrom(owner.URL, token)(ctx, d)
	})
	if got := p.read(t, original, "alpha"); got != allowed {
		t.Fatal("caller refused", got)
	}
	if len(seen) != 1 || seen[0] == original || len(*forms) != 1 {
		t.Fatal("the owner must see only the exchanged token")
	}
	permitted = false
	if got := p.read(t, original, "alpha"); got != hidden || len(seen) != 2 {
		t.Fatal("the owner's refusal was ignored", got)
	}
	// Mesh's own refusal comes first: nothing is exchanged or sent.
	if got := p.read(t, original, "beta"); got != hidden || len(*forms) != 2 || len(seen) != 2 {
		t.Fatal("a refused call was exchanged", got)
	}
	i.set(func() {
		i.override["token"] = func(w http.ResponseWriter, _ *http.Request) {
			w.WriteHeader(http.StatusBadRequest)
			_, _ = io.WriteString(w, `{"error":"invalid_request"}`)
		}
	})
	if got := p.read(t, original, "alpha"); got != hidden || len(seen) != 2 {
		t.Fatal("a failed exchange reached the owner", got)
	}
}
