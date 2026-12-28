// SPDX-License-Identifier: Apache-2.0
package server

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/rsa"
	"crypto/sha256"
	"crypto/x509"
	"encoding/base64"
	"encoding/json"
	"encoding/pem"
	"math/big"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func writeKey(t *testing.T, key any) string {
	t.Helper()
	data, err := x509.MarshalPKCS8PrivateKey(key)
	if err != nil {
		t.Fatal(err)
	}
	dir, _ := filepath.EvalSymlinks(t.TempDir())
	file := filepath.Join(dir, "key")
	os.WriteFile(file, pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: data}), 0o600)
	return file
}

func newKey(t *testing.T) *ecdsa.PrivateKey {
	t.Helper()
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	return key
}

// An entrance for an app: the Gateway has a name and a key of its own, and tokens come from the app.
func appWeb(t *testing.T) (*web, *ecdsa.PrivateKey) {
	return appWebWithMFA(t, false)
}

func appWebWithMFA(t *testing.T, requireMFA bool) (*web, *ecdsa.PrivateKey) {
	r, p, key := newRig(t, "ok"), newIDP(t), newKey(t)
	roots := x509.NewCertPool()
	roots.AddCert(p.Certificate())
	h := p.config(t)
	h.ClientID, h.AppID, h.SecretFile, h.KeyFile, h.Scope, h.RequireMFA = "aimesh-api", "aimesh-android", "", writeKey(t, key), "aimesh.tools.read", &requireMFA
	s, err := newSite(r.g, h, roots)
	if err != nil {
		t.Fatal(err)
	}
	return &web{r, p, s}, key
}

func app(a map[string]any) {
	a["aud"], a["client_id"], a["scope"], a["amr"] = "aimesh-api", "aimesh-android", "openid aimesh.tools.read", nil
}

func TestKeyProvesWhoAsksAndTheAppIsLetIn(t *testing.T) {
	w, key := appWeb(t)
	w.idp.set(app, nil)
	w.want("find", `{"q":"notes"}`, true)
	seen := map[string]bool{}
	for range 2 {
		if out := w.post(rpc("tools/call", good+`,"name":"read","arguments":{"id":"notes.list_notes"}`)); out.Code != 200 {
			t.Fatal(out.Code, out.Body)
		}
		w.idp.mu.Lock()
		form, err := url.ParseQuery(w.idp.form)
		_, _, basic := w.idp.last.BasicAuth()
		w.idp.mu.Unlock()
		if err != nil || basic || form.Get("client_id") != "aimesh-api" || form.Get("client_assertion_type") != "urn:ietf:params:oauth:client-assertion-type:jwt-bearer" {
			t.Fatal(form, basic)
		}
		parts := strings.Split(form.Get("client_assertion"), ".")
		if len(parts) != 3 || seen[parts[1]] {
			t.Fatal("a proof was used twice")
		}
		seen[parts[1]] = true
		var head map[string]string
		var body map[string]any
		for i, into := range []any{&head, &body} {
			data, _ := base64.RawURLEncoding.DecodeString(parts[i])
			if json.Unmarshal(data, into) != nil {
				t.Fatal(string(data))
			}
		}
		signature, _ := base64.RawURLEncoding.DecodeString(parts[2])
		digest := sha256.Sum256([]byte(parts[0] + "." + parts[1]))
		if len(signature) != 64 || !ecdsa.Verify(&key.PublicKey, digest[:], new(big.Int).SetBytes(signature[:32]), new(big.Int).SetBytes(signature[32:])) {
			t.Fatal("the signature is wrong")
		}
		if head["alg"] != "ES256" || body["iss"] != "aimesh-api" || body["sub"] != "aimesh-api" || body["aud"] != w.idp.URL+"/o/mesh/" || body["exp"].(float64)-body["iat"].(float64) != proofLasts.Seconds() || len(body["jti"].(string)) < 20 {
			t.Fatal(head, body)
		}
	}
}

func TestAppEntranceRefusesEveryOtherSignIn(t *testing.T) {
	w, _ := appWeb(t)
	now := time.Now().Unix()
	for name, c := range map[string]struct {
		key  string
		to   any
		code int
	}{
		"the Gateway's own name": {"client_id", "aimesh-api", 401}, "another app": {"client_id", "ai-android", 401}, "Claude": {"client_id", "mesh-client", 401},
		"for another service": {"aud", "ai-api", 401}, "for two services": {"aud", []string{"aimesh-api", "ai-api"}, 401}, "for the app": {"aud", "aimesh-android", 401},
		"another person": {"sub", "someone", 403}, "another right": {"scope", "openid ai.data.read", 403}, "only signed in": {"scope", "openid", 403},
		"ended": {"active", false, 401}, "expired": {"exp", now - 1, 401},
	} {
		w.idp.set(func(a map[string]any) { app(a); a[c.key] = c.to }, nil)
		if out := w.post(rpc("tools/call", good+`,"name":"read","arguments":{"id":"notes.list_notes"}`)); out.Code != c.code || strings.Contains(out.Body.String(), "notes") {
			t.Fatal(name, out.Code, out.Body)
		}
	}
}

func TestKeyFailsClosed(t *testing.T) {
	p := newIDP(t)
	file := writeKey(t, newKey(t))
	good := p.config(t)
	good.ClientID, good.AppID, good.SecretFile, good.KeyFile = "api", "app", "", file
	if _, err := newSignIn(good, nil); err != nil {
		t.Fatal(err)
	}
	other, _ := ecdsa.GenerateKey(elliptic.P384(), rand.Reader)
	long, _ := rsa.GenerateKey(rand.Reader, 2048)
	twice := file + "-twice"
	data, _ := os.ReadFile(file)
	os.WriteFile(twice, append(data, data...), 0o600)
	open := file + "-open"
	os.WriteFile(open, data, 0o640)
	os.Chmod(open, 0o640) // whatever the umask is
	for name, change := range map[string]func(*HTTP){
		"both": func(h *HTTP) { h.SecretFile = file }, "neither": func(h *HTTP) { h.KeyFile = "" }, "no app": func(h *HTTP) { h.AppID = "" },
		"the app is the Gateway": func(h *HTTP) { h.AppID = h.ClientID }, "no file": func(h *HTTP) { h.KeyFile += "x" }, "readable by others": func(h *HTTP) { h.KeyFile = open },
		"two keys": func(h *HTTP) { h.KeyFile = twice }, "another curve": func(h *HTTP) { h.KeyFile = writeKey(t, other) }, "another kind": func(h *HTTP) { h.KeyFile = writeKey(t, long) },
	} {
		h := good
		change(&h)
		if _, err := newSignIn(h, nil); err == nil {
			t.Fatal("accepted:", name)
		}
	}
	h := p.config(t)
	h.AppID = "app"
	if _, err := newSignIn(h, nil); err == nil {
		t.Fatal("an app beside a shared secret was accepted")
	}
	public, err := PublicKey(file)
	if err != nil || strings.Contains(public, `"d"`) || !strings.Contains(public, `"kid"`) {
		t.Fatal(public, err)
	}
	if _, err := PublicKey(open); err == nil {
		t.Fatal("the public half of an open key was shown")
	}
}
