// SPDX-License-Identifier: Apache-2.0
package main

import (
	"bytes"
	"crypto/rand"
	"crypto/rsa"
	"encoding/json"
	"encoding/pem"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/GoreeCloud/identity/integrations/oidc/accesstoken"
	"github.com/go-jose/go-jose/v4"
)

const credential = "synthetic-owner-credential-0123456789"

func TestRunRefusesOtherIssuers(t *testing.T) {
	for _, issuer := range []string{"", "https://identity.example.invalid/realms/identity-access-mesh-ci",
		"https://127.0.0.1:18765/realms/master", "http://127.0.0.1:18765/realms/identity-access-mesh-ci"} {
		in := strings.NewReader(fmt.Sprintf(`{"issuer":%q}`, issuer))
		if err := run(in, io.Discard, fixtureIssuer); err == nil || err.Error() != "only the disposable fixture issuer is accepted" {
			t.Fatal(issuer, err)
		}
	}
}

func TestOwnerConfigurationIsLoopbackOnly(t *testing.T) {
	good := ownerConfig{URL: "http://127.0.0.1:18799", Credential: credential, RecoveryDir: "/fixture", StateRoot: "/fixture",
		Scope: "mesh.status.read", Allow: map[string]string{"mesh-desktop": "alpha"}}
	for name, change := range map[string]func(*ownerConfig){
		"other host":       func(c *ownerConfig) { c.URL = "http://192.0.2.1:18799" },
		"host name":        func(c *ownerConfig) { c.URL = "http://localhost:18799" },
		"with path":        func(c *ownerConfig) { c.URL += "/v1/events" },
		"no port":          func(c *ownerConfig) { c.URL = "http://127.0.0.1" },
		"short credential": func(c *ownerConfig) { c.Credential = "short" },
		"no credential":    func(c *ownerConfig) { c.Credential = "" },
		"both credentials": func(c *ownerConfig) { c.Forward = "wardveil.status.read" },
		"no exchange":      func(c *ownerConfig) { c.Credential, c.Forward = "", "wardveil.status.read" },
		"relative worker":  func(c *ownerConfig) { c.RecoveryDir = "fixture" },
		"relative state":   func(c *ownerConfig) { c.StateRoot = "fixture" },
		"no scope":         func(c *ownerConfig) { c.Scope = "" },
		"nobody allowed":   func(c *ownerConfig) { c.Allow = nil },
		"invalid instance": func(c *ownerConfig) { c.Allow = map[string]string{"mesh-desktop": "Alpha"} },
	} {
		c := good
		change(&c)
		if o, err := newOwnerRead(nil, c); err == nil {
			t.Error(name, o)
		}
	}
}

// TestProtectedReadConversation drives the command the way the Identity
// fixture does, with stand-ins for Identity and the owner.
func TestProtectedReadConversation(t *testing.T) {
	t.Run("own credential", func(t *testing.T) { protectedReadConversation(t, "") })
	t.Run("exchanged token", func(t *testing.T) { protectedReadConversation(t, "wardveil.status.read") })
}

func protectedReadConversation(t *testing.T, forward string) {
	if runtime.GOOS != "linux" || runtime.GOARCH != "amd64" {
		t.Skip("confined worker needs Linux x86-64")
	}
	key, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		t.Fatal(err)
	}
	var live atomic.Bool
	live.Store(true)
	var token, exchanged string
	var issuer *httptest.Server
	issuer = httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method == http.MethodPost {
			if _, _, basic := r.BasicAuth(); basic || r.PostFormValue("client_id") != "mesh-api" || strings.Count(r.PostFormValue("client_assertion"), ".") != 2 {
				w.WriteHeader(http.StatusBadRequest)
				return
			}
		}
		w.Header().Set("Content-Type", "application/json")
		name := issuer.URL + "/realms/fixture"
		var out any
		switch r.URL.Path {
		case "/realms/fixture/.well-known/openid-configuration":
			out = map[string]any{"issuer": name, "jwks_uri": name + "/certs", "introspection_endpoint": name + "/introspect", "token_endpoint": name + "/token"}
		case "/realms/fixture/certs":
			out = jose.JSONWebKeySet{Keys: []jose.JSONWebKey{{Key: &key.PublicKey, KeyID: "k", Algorithm: "RS256", Use: "sig"}}}
		case "/realms/fixture/introspect":
			out = map[string]any{"active": live.Load(), "iss": name, "sub": "s", "client_id": "mesh-desktop", "jti": "j", "scope": "mesh.status.read"}
		}
		if r.URL.Path == "/realms/fixture/token" && r.PostFormValue("subject_token") == token && live.Load() {
			out = map[string]any{"access_token": exchanged, "token_type": "Bearer", "issued_token_type": "urn:ietf:params:oauth:token-type:access_token"}
		}
		_ = json.NewEncoder(w).Encode(out)
	}))
	defer issuer.Close()
	owner := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer "+map[bool]string{true: credential, false: exchanged}[forward == ""] {
			w.WriteHeader(http.StatusForbidden)
			return
		}
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		_, _ = fmt.Fprintf(w, `{"schema_version":"wardveil.status.v1","state":"ok","observed_at":"%s"}`+"\n", time.Now().UTC().Format("2006-01-02T15:04:05.000Z"))
	}))
	defer owner.Close()

	now := time.Now().Unix()
	signer, err := jose.NewSigner(jose.SigningKey{Algorithm: jose.RS256, Key: key}, (&jose.SignerOptions{}).WithHeader("kid", "k").WithType("at+jwt"))
	if err != nil {
		t.Fatal(err)
	}
	issue := func(audience, client, scope, id string) string {
		body, _ := json.Marshal(map[string]any{"iss": issuer.URL + "/realms/fixture", "aud": audience, "sub": "s", "client_id": client,
			"azp": client, "scope": scope, "jti": id, "iat": now, "exp": now + 300, "auth_time": now})
		object, err := signer.Sign(body)
		if err != nil {
			t.Fatal(err)
		}
		text, _ := object.CompactSerialize()
		return text
	}
	token, exchanged = issue("mesh-api", "mesh-desktop", "mesh.status.read", "j"), issue("wardveil-api", "mesh-api", "wardveil.status.read", "k")

	root := t.TempDir()
	recovery, err := filepath.Abs("../../../worker-recovery")
	if err != nil {
		t.Fatal(err)
	}
	if err := exec.Command("python3", "-I", "-B", filepath.Join(recovery, "worker_coordinator.py"), "--initialize", filepath.Join(root, "alpha")).Run(); err != nil {
		t.Fatal(err)
	}
	ca := filepath.Join(t.TempDir(), "ca.pem")
	if err := os.WriteFile(ca, pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: issuer.Certificate().Raw}), 0o600); err != nil {
		t.Fatal(err)
	}

	keyFile := filepath.Join(t.TempDir(), "mesh.key")
	if own, err := accesstoken.NewClientKey(); err != nil || own.Save(keyFile) != nil {
		t.Fatal("no key for Mesh")
	}

	inRead, inWrite := io.Pipe()
	outRead, outWrite := io.Pipe()
	var transcript bytes.Buffer
	done := make(chan error, 1)
	go func() {
		err := run(inRead, io.MultiWriter(outWrite, &transcript), regexp.MustCompile("^"+regexp.QuoteMeta(issuer.URL)+"/realms/fixture$"))
		outWrite.CloseWithError(io.EOF)
		done <- err
	}()
	send, receive := json.NewEncoder(inWrite), json.NewDecoder(outRead)
	ask := func(message any) map[string]any {
		t.Helper()
		if err := send.Encode(message); err != nil {
			t.Fatal(err)
		}
		var answer map[string]any
		if err := receive.Decode(&answer); err != nil {
			t.Fatal(err)
		}
		return answer
	}
	expect := func(got map[string]any, want string) {
		t.Helper()
		text, _ := json.Marshal(got)
		if string(text) != want {
			t.Fatalf("got %s, want %s", text, want)
		}
	}
	owned := map[string]any{"url": owner.URL, "recoveryDir": recovery, "stateRoot": root, "scope": "mesh.status.read", "allow": map[string]string{"mesh-desktop": "alpha"}}
	if forward == "" {
		owned["credential"] = credential
	} else {
		owned["forward"] = forward
	}
	expect(ask(map[string]any{"issuer": issuer.URL + "/realms/fixture", "audience": "mesh-api", "key": keyFile, "caFile": ca,
		"callers": map[string]string{"mesh-desktop": "person"}, "owner": owned}), `{"ready":true}`)
	expect(ask(map[string]any{"read": "alpha"}), `{"outcome":"unavailable","ownerRequests":0}`)
	expect(ask(map[string]any{"token": token, "read": "beta"}), `{"outcome":"unavailable","ownerRequests":0}`)
	expect(ask(map[string]any{"token": token, "read": "alpha"}), `{"outcome":"ok","ownerRequests":1,"state":"ready"}`)
	expect(ask(map[string]any{"token": token, "read": "alpha", "hold": true}), `{"held":true}`)
	expect(ask(map[string]any{"resume": true}), `{"outcome":"ok","ownerRequests":2,"state":"ready"}`)
	expect(ask(map[string]any{"token": token, "read": "alpha", "hold": true}), `{"held":true}`)
	live.Store(false)
	expect(ask(map[string]any{"resume": true}), `{"outcome":"unavailable","ownerRequests":3}`)
	inWrite.Close()
	if err := <-done; err != nil {
		t.Fatal(err)
	}
	if text := transcript.String(); strings.Contains(text, token) || strings.Contains(text, exchanged) || strings.Contains(text, credential) || strings.Contains(text, keyFile) {
		t.Fatal("a token or credential was printed")
	}
}

func TestReadWithoutOwnerIsRefused(t *testing.T) {
	var c conversation
	if err := c.protectedRead(check{Read: "alpha"}); err == nil {
		t.Fatal("read accepted without an owner")
	}
}
