// SPDX-License-Identifier: Apache-2.0
package main

import (
	"bytes"
	"context"
	"crypto/rand"
	"crypto/rsa"
	"encoding/json"
	"encoding/pem"
	"fmt"
	"io"
	"maps"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/GoreeCloud/identity/integrations/oidc/accesstoken"
	"github.com/go-jose/go-jose/v4"
)

type object map[string]any

// world is a stand-in for Identity and Wardveil, with synthetic keys.
type world struct {
	t               *testing.T
	key             *rsa.PrivateKey
	identity, owner *httptest.Server

	mu          sync.Mutex
	ended       map[string]bool // Token IDs that Identity no longer accepts.
	down        bool            // Identity does not answer.
	ownerStatus int
	during      func()   // Runs while the owner answers.
	seen        []string // Tokens the owner received.
	exchanged   string
}

func newWorld(t *testing.T) *world {
	t.Helper()
	key, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		t.Fatal(err)
	}
	w := &world{t: t, key: key, ended: map[string]bool{}, ownerStatus: 200}
	w.identity = httptest.NewTLSServer(http.HandlerFunc(w.serveIdentity))
	w.owner = httptest.NewServer(http.HandlerFunc(w.serveOwner))
	t.Cleanup(w.identity.Close)
	t.Cleanup(w.owner.Close)
	return w
}

func (w *world) issuer() string { return w.identity.URL + "/realms/trial" }

func (w *world) set(change func()) {
	w.mu.Lock()
	defer w.mu.Unlock()
	change()
}

func (w *world) token(changes object) string {
	w.t.Helper()
	now := time.Now().Unix()
	c := object{"iss": w.issuer(), "aud": "mesh-api", "sub": "person-1", "client_id": "trial-app", "azp": "trial-app",
		"scope": "openid mesh.status.read", "jti": "original", "iat": now, "exp": now + 300, "auth_time": now}
	maps.Copy(c, changes)
	signer, err := jose.NewSigner(jose.SigningKey{Algorithm: jose.RS256, Key: w.key}, (&jose.SignerOptions{}).WithHeader("kid", "k").WithType("at+jwt"))
	if err != nil {
		w.t.Fatal(err)
	}
	body, _ := json.Marshal(c)
	signed, err := signer.Sign(body)
	if err != nil {
		w.t.Fatal(err)
	}
	text, _ := signed.CompactSerialize()
	return text
}

func (w *world) serveIdentity(out http.ResponseWriter, r *http.Request) {
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.down {
		out.WriteHeader(http.StatusBadGateway)
		return
	}
	var answer any
	// The stand-in reads claims only from tokens it signed itself.
	claims := func(token string) object {
		parsed, err := jose.ParseSigned(token, []jose.SignatureAlgorithm{jose.RS256})
		c := object{}
		if err == nil {
			if payload, err := parsed.Verify(&w.key.PublicKey); err == nil {
				_ = json.Unmarshal(payload, &c)
			}
		}
		return c
	}
	if _, _, basic := r.BasicAuth(); r.Method == http.MethodPost && (basic || r.PostFormValue("client_assertion") == "") {
		out.WriteHeader(http.StatusUnauthorized)
		return
	}
	switch strings.TrimPrefix(r.URL.Path, "/realms/trial") {
	case "/.well-known/openid-configuration":
		answer = object{"issuer": w.issuer(), "jwks_uri": w.issuer() + "/certs", "introspection_endpoint": w.issuer() + "/introspect", "token_endpoint": w.issuer() + "/token"}
	case "/certs":
		answer = jose.JSONWebKeySet{Keys: []jose.JSONWebKey{{Key: &w.key.PublicKey, KeyID: "k", Algorithm: "RS256", Use: "sig"}}}
	case "/introspect":
		c := claims(r.PostFormValue("token"))
		id, _ := c["jti"].(string)
		c["active"] = id != "" && !w.ended[id]
		answer = c
	case "/token":
		c := claims(r.PostFormValue("subject_token"))
		maps.Copy(c, object{"aud": "wardveil-api", "client_id": "mesh-api", "azp": "mesh-api", "scope": "wardveil.status.read", "jti": "exchanged"})
		w.exchanged = w.token(c)
		answer = object{"access_token": w.exchanged, "token_type": "Bearer", "issued_token_type": "urn:ietf:params:oauth:token-type:access_token"}
	}
	out.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(out).Encode(answer)
}

func (w *world) serveOwner(out http.ResponseWriter, r *http.Request) {
	w.mu.Lock()
	w.seen = append(w.seen, strings.TrimPrefix(r.Header.Get("Authorization"), "Bearer "))
	during, status := w.during, w.ownerStatus
	w.mu.Unlock()
	if during != nil {
		during()
	}
	out.Header().Set("Content-Type", "application/json; charset=utf-8")
	out.WriteHeader(status)
	state := map[int]string{200: "ok", 503: "degraded"}[status]
	if state == "" {
		_, _ = io.WriteString(out, `{"error":"access denied"}`+"\n")
		return
	}
	_, _ = fmt.Fprintf(out, `{"schema_version":"wardveil.status.v1","state":"%s","observed_at":"%s"}`+"\n", state, time.Now().UTC().Format("2006-01-02T15:04:05.000Z"))
}

// configure writes a complete private configuration and returns its path.
func (w *world) configure(changes object) string {
	w.t.Helper()
	dir := w.t.TempDir()
	if err := os.Chmod(dir, 0o700); err != nil {
		w.t.Fatal(err)
	}
	must := func(err error) {
		w.t.Helper()
		if err != nil {
			w.t.Fatal(err)
		}
	}
	ca, key, state := filepath.Join(dir, "ca.pem"), filepath.Join(dir, "mesh.key"), filepath.Join(dir, "workers")
	must(os.WriteFile(ca, pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: w.identity.Certificate().Raw}), 0o600))
	own, err := accesstoken.NewClientKey()
	must(err)
	must(own.Save(key))
	must(os.Mkdir(state, 0o700))
	recovery, err := filepath.Abs("../../../worker-recovery")
	must(err)
	must(exec.Command("python3", "-I", "-B", filepath.Join(recovery, "worker_coordinator.py"), "--initialize", filepath.Join(state, instance)).Run())
	c := object{"issuer": w.issuer(), "ca_file": ca, "key_file": key, "callers": object{"trial-app": "person"}, "allow": []string{"person-1", "person-2"},
		"owner_url": w.owner.URL, "recovery_dir": recovery, "state_root": state, "socket": filepath.Join(dir, "mesh.sock")}
	maps.Copy(c, changes)
	raw, _ := json.Marshal(c)
	path := filepath.Join(dir, "mesh.json")
	must(os.WriteFile(path, raw, 0o600))
	return path
}

func socketOf(t *testing.T, path string) string {
	t.Helper()
	c, err := load(path)
	if err != nil {
		t.Fatal(err)
	}
	return c.Socket
}

// start runs the whole command and returns a caller, its log and a stop.
func start(t *testing.T, path string) (func(headers http.Header, method, target string) (int, string), *safeBuffer, func() error) {
	t.Helper()
	socket, log := socketOf(t, path), &safeBuffer{}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() { done <- run(ctx, path, log) }()
	for deadline := time.Now().Add(10 * time.Second); !strings.Contains(log.String(), `"ready"`); time.Sleep(10 * time.Millisecond) {
		select {
		case err := <-done:
			t.Fatal("did not start", err)
		default:
		}
		if time.Now().After(deadline) {
			t.Fatal("start timed out")
		}
	}
	client := &http.Client{Transport: &http.Transport{DisableKeepAlives: true, DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
		return (&net.Dialer{}).DialContext(ctx, "unix", socket)
	}}}
	call := func(headers http.Header, method, target string) (int, string) {
		t.Helper()
		request, err := http.NewRequest(method, "http://mesh"+target, nil)
		if err != nil {
			t.Fatal(err)
		}
		if headers != nil {
			request.Header = headers
		}
		response, err := client.Do(request)
		if err != nil {
			t.Fatal(err)
		}
		defer response.Body.Close()
		body, _ := io.ReadAll(response.Body)
		return response.StatusCode, strings.TrimSpace(string(body))
	}
	stopped := false
	stop := func() error {
		stopped = true
		cancel()
		return <-done
	}
	t.Cleanup(func() {
		if !stopped {
			if err := stop(); err != nil {
				t.Error(err)
			}
		}
	})
	return call, log, stop
}

type safeBuffer struct {
	mu sync.Mutex
	b  bytes.Buffer
}

func (s *safeBuffer) Write(p []byte) (int, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.b.Write(p)
}

func (s *safeBuffer) String() string {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.b.String()
}

func bearer(token string) http.Header { return http.Header{"Authorization": {"Bearer " + token}} }

func needsWorker(t *testing.T) {
	t.Helper()
	if runtime.GOOS != "linux" || runtime.GOARCH != "amd64" {
		t.Skip("confined worker needs Linux x86-64")
	}
}

const (
	ready       = `{"state":"ready"}`
	signIn      = `{"error":"sign_in_required"}`
	notAllowed  = `{"error":"not_allowed"}`
	unavailable = `{"error":"temporarily_unavailable"}`
)

func TestEveryCallerGetsTheRightAnswer(t *testing.T) {
	needsWorker(t)
	w := newWorld(t)
	path := w.configure(nil)
	call, log, stop := start(t, path)
	person := w.token(nil)
	expect := func(name string, headers http.Header, wantStatus int, want string, wantOwner int) {
		t.Helper()
		w.set(func() { w.seen = nil })
		status, body := call(headers, "GET", route)
		w.mu.Lock()
		defer w.mu.Unlock()
		if status != wantStatus || body != want || len(w.seen) != wantOwner {
			t.Errorf("%s: %d %s after %d owner requests\n%s", name, status, body, len(w.seen), log)
		}
	}
	expect("listed person", bearer(person), 200, ready, 1)
	w.mu.Lock()
	if len(w.seen) != 1 || w.seen[0] != w.exchanged || w.seen[0] == person {
		t.Error("the owner must see only the exchanged token")
	}
	w.mu.Unlock()

	expect("anonymous", nil, 401, signIn, 0)
	expect("two tokens", http.Header{"Authorization": {"Bearer " + person, "Bearer " + person}}, 401, signIn, 0)
	expect("other scheme", http.Header{"Authorization": {"Basic " + person}}, 401, signIn, 0)
	expect("not a token", bearer("opaque"), 401, signIn, 0)
	expect("expired", bearer(w.token(object{"iat": time.Now().Unix() - 200, "exp": time.Now().Unix() - 10})), 401, signIn, 0)
	expect("other service", bearer(w.token(object{"aud": "relay-api"})), 401, signIn, 0)
	expect("without the permission", bearer(w.token(object{"scope": "openid"})), 403, notAllowed, 0)
	expect("unknown person", bearer(w.token(object{"sub": "person-3"})), 403, notAllowed, 0)

	w.set(func() { w.ownerStatus = 503 })
	expect("degraded owner", bearer(person), 200, `{"state":"degraded"}`, 1)
	w.set(func() { w.ownerStatus = 403 })
	expect("refused by the owner", bearer(w.token(object{"sub": "person-2"})), 403, notAllowed, 1)
	w.set(func() { w.ownerStatus = 401 })
	expect("owner cannot use the token", bearer(person), 503, unavailable, 1)
	w.set(func() { w.ownerStatus = 200; w.during = func() { w.set(func() { w.ended["original"] = true }) } })
	expect("signed out during the read", bearer(person), 401, signIn, 1)
	w.set(func() { w.during = nil })
	expect("signed out before the read", bearer(person), 401, signIn, 0)
	w.set(func() { delete(w.ended, "original"); w.down = true })
	expect("Identity is down", bearer(person), 503, unavailable, 0)
	w.set(func() { w.down = false })
	expect("Identity is back", bearer(person), 200, ready, 1)

	for _, c := range []struct {
		method, target string
		want           int
	}{{"POST", route, 404}, {"GET", "/", 404}, {"GET", route + "/", 404}, {"GET", route + "?all", 400}, {"GET", route + "?", 400}} {
		if status, _ := call(bearer(person), c.method, c.target); status != c.want {
			t.Error(c.method, c.target, status)
		}
	}
	if err := stop(); err != nil {
		t.Fatal(err)
	}
	for _, secret := range []string{person, w.exchanged, "eyJ", "person-1", "person-2", "person-3", "trial-app"} {
		if strings.Contains(log.String(), secret) {
			t.Error("the log names a caller or holds a token")
		}
	}
	for _, reason := range []string{"no_token", "expired", "audience", "scope", "not_allowed", "owner_refused", "owner_rejected_token", "inactive", "introspection"} {
		if !strings.Contains(log.String(), `"reason":"`+reason+`"`) {
			t.Error("the log misses", reason)
		}
	}
	if _, err := os.Lstat(socketOf(t, path)); !os.IsNotExist(err) {
		t.Error("the socket was left behind", err)
	}
}

func TestStartsAgainAfterACrash(t *testing.T) {
	needsWorker(t)
	w := newWorld(t)
	path := w.configure(nil)
	socket := socketOf(t, path)
	old, err := net.ListenUnix("unix", &net.UnixAddr{Name: socket, Net: "unix"})
	if err != nil {
		t.Fatal(err)
	}
	if err := refused(t, path); err == nil || !strings.Contains(err.Error(), "another service") {
		t.Fatal("took a socket that is in use", err)
	}
	old.SetUnlinkOnClose(false) // As after a crash.
	old.Close()
	call, _, _ := start(t, path)
	if status, body := call(bearer(w.token(nil)), "GET", route); status != 200 || body != ready {
		t.Fatal(status, body)
	}
	info, err := os.Stat(socket)
	if err != nil || info.Mode().Type() != os.ModeSocket {
		t.Fatal(info, err)
	}
}

// refused starts the command, which must give up at once. It returns nil if the
// command started instead.
func refused(t *testing.T, path string) error {
	t.Helper()
	ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
	defer cancel()
	if err := run(ctx, path, io.Discard); ctx.Err() == nil {
		return err
	}
	return nil
}

func TestRefusesUnsafeConfiguration(t *testing.T) {
	needsWorker(t)
	w := newWorld(t)
	for name, changes := range map[string]object{
		"nobody allowed":   {"allow": []string{}},
		"empty subject":    {"allow": []string{""}},
		"no callers":       {"callers": object{}},
		"intermediary":     {"callers": object{"trial-app": "intermediary"}},
		"remote owner":     {"owner_url": "http://192.0.2.1:8787"},
		"owner with path":  {"owner_url": "http://127.0.0.1:8787/v1/events"},
		"relative key":     {"key_file": "mesh.key"},
		"missing key":      {"key_file": "/nonexistent"},
		"relative socket":  {"socket": "mesh.sock"},
		"shared folder":    {"socket": "/tmp/mesh-owner-read-test.sock"},
		"plain HTTP":       {"issuer": strings.Replace(w.issuer(), "https", "http", 1)},
		"shared secret":    {"secret": "synthetic"},
		"missing CA":       {"ca_file": "/nonexistent"},
		"missing recovery": {"recovery_dir": "relative"},
	} {
		if err := refused(t, w.configure(changes)); err == nil {
			t.Error("accepted", name)
		}
	}
	path := w.configure(nil)
	if err := os.Chmod(path, 0o640); err != nil {
		t.Fatal(err)
	}
	if err := refused(t, path); err == nil {
		t.Error("accepted a configuration that others can read")
	}
	// A file in the way is never replaced.
	path = w.configure(nil)
	if err := os.WriteFile(socketOf(t, path), []byte("keep"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := refused(t, path); err == nil {
		t.Error("replaced a file")
	}
	if kept, err := os.ReadFile(socketOf(t, path)); err != nil || string(kept) != "keep" {
		t.Error("the file changed", err)
	}
}
