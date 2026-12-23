// SPDX-License-Identifier: Apache-2.0
package identity

import (
	"context"
	"crypto/rand"
	"crypto/rsa"
	"crypto/x509"
	"encoding/json"
	"errors"
	"maps"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/GoreeCloud/identity/integrations/oidc/accesstoken"
	registry "github.com/GoreeCloud/mesh/examples/mesh-core-go"
	"github.com/go-jose/go-jose/v4"
	"github.com/go-jose/go-jose/v4/jwt"
)

const (
	scope     = "mesh.status.read"
	tokenType = "at+jwt"
)

var (
	signingKey, strangerKey = newKey(), newKey()
	meshKey                 = newClientKey()
)

func newClientKey() *accesstoken.ClientKey {
	key, err := accesstoken.NewClientKey()
	if err != nil {
		panic(err)
	}
	return key
}

func newKey() *rsa.PrivateKey {
	key, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		panic(err)
	}
	return key
}

type claims map[string]any

// issuer is a disposable HTTPS Identity stand-in with synthetic keys.
type issuer struct {
	*httptest.Server
	mu       sync.Mutex
	keys     []jose.JSONWebKey
	live     claims
	override map[string]http.HandlerFunc
	keyReads atomic.Int64
	checks   atomic.Int64
	used     map[string]bool // Proofs seen so far. Each works once.
}

// signedIn accepts only a new proof made with key, and no shared secret.
func signedIn(r *http.Request, key *accesstoken.ClientKey, id, issuer string, used map[string]bool) bool {
	if _, _, basic := r.BasicAuth(); basic || r.Method != http.MethodPost || r.URL.RawQuery != "" || r.PostFormValue("client_secret") != "" || r.PostFormValue("client_id") != id {
		return false
	}
	raw, err := accesstoken.PublicKeys(key)
	var keys jose.JSONWebKeySet
	proof, parsed := jwt.ParseSigned(r.PostFormValue("client_assertion"), []jose.SignatureAlgorithm{jose.ES256})
	if err != nil || parsed != nil || json.Unmarshal(raw, &keys) != nil {
		return false
	}
	var got jwt.Claims
	if proof.Claims(keys.Keys[0].Key, &got) != nil || got.Validate(jwt.Expected{Issuer: id, Subject: id, AnyAudience: jwt.Audience{issuer}}) != nil || got.ID == "" || used[got.ID] {
		return false
	}
	used[got.ID] = true
	return true
}

func public(id string, key *rsa.PrivateKey) jose.JSONWebKey {
	return jose.JSONWebKey{Key: &key.PublicKey, KeyID: id, Algorithm: "RS256", Use: "sig"}
}

func (i *issuer) set(change func()) {
	i.mu.Lock()
	defer i.mu.Unlock()
	change()
}

func newIssuer(t *testing.T) *issuer {
	t.Helper()
	i := &issuer{keys: []jose.JSONWebKey{public("current", signingKey)}, override: map[string]http.HandlerFunc{}, used: map[string]bool{}}
	i.Server = httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		i.mu.Lock()
		defer i.mu.Unlock()
		name := r.URL.Path[strings.LastIndex(r.URL.Path, "/")+1:]
		switch name {
		case "certs":
			i.keyReads.Add(1)
		case "introspect":
			i.checks.Add(1)
		}
		if h := i.override[name]; h != nil {
			h(w, r)
			return
		}
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		var out any
		switch name {
		case "openid-configuration":
			out = claims{"issuer": i.name(), "jwks_uri": i.name() + "/certs", "introspection_endpoint": i.name() + "/introspect"}
		case "certs":
			out = jose.JSONWebKeySet{Keys: i.keys}
		case "introspect":
			if !signedIn(r, meshKey, "mesh-api", i.name(), i.used) || r.PostFormValue("token") == "" {
				w.WriteHeader(http.StatusUnauthorized)
				return
			}
			out = i.live
		}
		_ = json.NewEncoder(w).Encode(out)
	}))
	t.Cleanup(i.Close)
	return i
}

func (i *issuer) name() string { return i.URL + "/realms/personal" }

func (i *issuer) config() Config {
	roots := x509.NewCertPool()
	roots.AddCert(i.Certificate())
	return Config{Issuer: i.name(), Audience: "mesh-api", Key: meshKey, RootCAs: roots,
		Callers: map[string]CallerType{"mesh-desktop": Person, "relay-worker": Service}}
}

// Mesh can act for its callers, so a shared secret must never be enough.
func TestMeshSignsInOnlyWithItsOwnKey(t *testing.T) {
	i := newIssuer(t)
	for name, change := range map[string]func(*Config){
		"no credential": func(c *Config) { c.Key = nil },
		"shared secret": func(c *Config) { c.Key, c.Secret = nil, "synthetic" },
		"both":          func(c *Config) { c.Secret = "synthetic" },
	} {
		c := i.config()
		change(&c)
		if v, err := Connect(t.Context(), c); v != nil || !errors.Is(err, ErrConfiguration) {
			t.Errorf("%s: %v", name, err)
		}
	}
	c := i.config()
	c.Key = newClientKey() // Not registered with Identity.
	v, err := Connect(t.Context(), c)
	if err != nil {
		t.Fatal(err)
	}
	i.live = with(i.person(), claims{"active": true})
	_, err = v.VerifyOnline(t.Context(), sign(t, i.person(), nil, signingKey), scope)
	denied(t, err, Unavailable, "introspection")
}

func (i *issuer) connect(t *testing.T) *Verifier {
	t.Helper()
	v, err := Connect(t.Context(), i.config())
	if err != nil {
		t.Fatal(err)
	}
	return v
}

func (i *issuer) person() claims {
	now := time.Now().Unix()
	return claims{"iss": i.name(), "aud": "mesh-api", "sub": "subject-1", "client_id": "mesh-desktop", "azp": "mesh-desktop",
		"scope": "openid " + scope, "jti": "token-1", "iat": now, "exp": now + 300, "auth_time": now - 60}
}

func (i *issuer) service() claims {
	return with(i.person(), claims{"sub": "subject-2", "client_id": "relay-worker", "azp": "relay-worker", "auth_time": nil})
}

// with copies c. A nil value removes the claim.
func with(c, changes claims) claims {
	c = maps.Clone(c)
	for name, value := range changes {
		if value == nil {
			delete(c, name)
		} else {
			c[name] = value
		}
	}
	return c
}

func sign(t *testing.T, payload any, header map[jose.HeaderKey]any, key *rsa.PrivateKey) string {
	t.Helper()
	options := (&jose.SignerOptions{}).WithHeader("kid", "current").WithType(tokenType)
	for name, value := range header {
		if value == nil {
			delete(options.ExtraHeaders, name)
		} else {
			options.WithHeader(name, value)
		}
	}
	signer, err := jose.NewSigner(jose.SigningKey{Algorithm: jose.RS256, Key: key}, options)
	if err != nil {
		t.Fatal(err)
	}
	body, ok := payload.([]byte)
	if !ok {
		if body, err = json.Marshal(payload); err != nil {
			t.Fatal(err)
		}
	}
	object, err := signer.Sign(body)
	if err != nil {
		t.Fatal(err)
	}
	token, err := object.CompactSerialize()
	if err != nil {
		t.Fatal(err)
	}
	return token
}

func denied(t *testing.T, err error, code, reason string) {
	t.Helper()
	var d *Denied
	if !errors.As(err, &d) || d.Code != code || d.Reason != reason {
		t.Fatalf("got %#v, want %s/%s", err, code, reason)
	}
	want := map[string]int{InvalidToken: 401, InsufficientScope: 403, Unavailable: 503}[code]
	if d.Status() != want || err.Error() != code {
		t.Fatalf("status %d, text %q", d.Status(), err)
	}
}

func TestAcceptsPersonAndService(t *testing.T) {
	i := newIssuer(t)
	v := i.connect(t)
	person := i.person() // Built once, so that a clock tick cannot change it.
	p, err := v.Verify(t.Context(), sign(t, person, nil, signingKey), scope)
	if err != nil || p.Issuer != i.name() || p.Subject != "subject-1" || p.ClientID != "mesh-desktop" || p.CallerType != Person ||
		p.TokenID != "token-1" || strings.Join(p.Scopes, " ") != "openid "+scope || p.ExpiresAt.Unix() != person["exp"] {
		t.Fatalf("%+v %v", p, err)
	}
	p, err = v.Verify(t.Context(), sign(t, i.service(), nil, signingKey), scope)
	if err != nil || p.CallerType != Service {
		t.Fatalf("%+v %v", p, err)
	}
	if _, err = v.Verify(t.Context(), sign(t, with(i.person(), claims{"aud": []string{"mesh-api"}}), nil, signingKey), scope); err != nil {
		t.Fatal(err)
	}
}

func TestRefusalsReachMeshUnchanged(t *testing.T) {
	i := newIssuer(t)
	v := i.connect(t)
	for reason, c := range map[string]struct {
		changes claims
		code    string
	}{
		"audience":            {claims{"aud": "relay-api"}, InvalidToken},
		"unregistered_client": {claims{"client_id": "other", "azp": "other"}, InvalidToken},
		"unsupported":         {claims{"act": claims{"sub": "x"}}, InvalidToken},
		"scope":               {claims{"scope": "openid"}, InsufficientScope},
	} {
		_, err := v.Verify(t.Context(), sign(t, with(i.person(), c.changes), nil, signingKey), scope)
		denied(t, err, c.code, reason)
	}
	i.set(func() { i.live = claims{"active": false} })
	_, err := v.VerifyOnline(t.Context(), sign(t, i.person(), nil, signingKey), scope)
	denied(t, err, InvalidToken, "inactive")
}

func TestMeshAcceptsNoIntermediary(t *testing.T) {
	c := newIssuer(t).config()
	c.Callers["relay-api"] = accesstoken.Intermediary
	if _, err := Connect(t.Context(), c); !errors.Is(err, ErrConfiguration) {
		t.Fatal("an exchanged token could travel further", err)
	}
	if v, err := Connect(t.Context(), Config{}); v != nil || !errors.Is(err, ErrConfiguration) {
		t.Fatal(v, err)
	}
}

func TestExecutorPolicy(t *testing.T) {
	i := newIssuer(t)
	v := i.connect(t)
	c := i.person()
	i.set(func() {
		i.live = claims{"active": true, "iss": i.name(), "sub": c["sub"], "client_id": c["client_id"], "jti": c["jti"], "scope": c["scope"]}
	})
	catalog, err := registry.New([]registry.Descriptor{{ID: "fixture.owner.status", Instance: "alpha", Version: "0.2"}})
	if err != nil {
		t.Fatal(err)
	}
	reads, revoke, ownerAllows := 0, false, true
	owner := func(context.Context, registry.Descriptor) (bool, error) { return ownerAllows, nil }
	read := func(ctx context.Context, _ registry.Descriptor) (string, error) {
		reads++
		if revoke {
			i.set(func() { i.live = claims{"active": false} })
		}
		return "ready", nil
	}
	allow := func(p Principal, d registry.Descriptor) bool {
		return p.Subject == "subject-1" && d.Instance == "alpha"
	}
	run := func(ctx context.Context, decide Decision) string {
		t.Helper()
		e, err := registry.NewExecutor(catalog, v.Policy(scope, true, decide), owner, read, 1, 2*time.Second)
		if err != nil {
			t.Fatal(err)
		}
		reads = 0
		out := e.Execute(ctx, "alpha", "fixture.owner.status")
		return out.Code + "/" + out.State
	}
	expect := func(name, got, want string, wantReads int) {
		t.Helper()
		if got != want || reads != wantReads {
			t.Fatalf("%s: %s after %d reads, want %s after %d", name, got, reads, want, wantReads)
		}
	}
	signed := WithToken(t.Context(), sign(t, c, nil, signingKey))
	expect("allowed", run(signed, allow), "ok/ready", 1)
	expect("no token", run(t.Context(), allow), "unavailable/", 0)
	expect("wrong audience", run(WithToken(t.Context(), sign(t, with(c, claims{"aud": "relay-api"}), nil, signingKey)), allow), "unavailable/", 0)
	expect("Mesh refuses", run(signed, func(Principal, registry.Descriptor) bool { return false }), "unavailable/", 0)
	expect("no Mesh decision", run(signed, nil), "unavailable/", 0)
	entry := registry.Descriptor{ID: "fixture.owner.status", Instance: "alpha", Version: "0.2"}
	if ok, err := v.Policy(scope, false, nil)(signed, entry); ok || err != nil {
		t.Fatal(ok, err)
	}
	asked := func(Principal, registry.Descriptor) bool {
		t.Error("Mesh was asked about an unverified caller")
		return true
	}
	expect("unverified caller", run(WithToken(t.Context(), sign(t, c, nil, strangerKey)), asked), "unavailable/", 0)
	ownerAllows = false
	expect("owner refuses", run(signed, allow), "unavailable/", 0)
	ownerAllows, revoke = true, true
	expect("revoked during the read", run(signed, allow), "unavailable/", 1)
}
