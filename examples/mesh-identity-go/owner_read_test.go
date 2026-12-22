// SPDX-License-Identifier: Apache-2.0
package identity

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	registry "github.com/GoreeCloud/mesh/examples/mesh-core-go"
)

const ownerCredential = "synthetic-owner-credential-0123456789"

// owner is a stand-in for Wardveil that records what Mesh sends to it.
type owner struct {
	*httptest.Server
	mu       sync.Mutex
	requests []string
	during   func()
}

func newOwner(t *testing.T) *owner {
	t.Helper()
	o := &owner{}
	o.Server = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(r.Body)
		o.mu.Lock()
		o.requests = append(o.requests, fmt.Sprint(r.Method, " ", r.URL, " ", r.Header, " ", string(body)))
		during := o.during
		o.mu.Unlock()
		if r.Header.Get("Authorization") != "Bearer "+ownerCredential {
			w.WriteHeader(http.StatusForbidden)
			return
		}
		if during != nil {
			during()
		}
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		_, _ = fmt.Fprintf(w, `{"schema_version":"wardveil.status.v1","state":"ok","observed_at":"%s"}`+"\n",
			time.Now().UTC().Format("2006-01-02T15:04:05.000Z"))
	}))
	t.Cleanup(o.Close)
	return o
}

func (o *owner) seen() []string {
	o.mu.Lock()
	defer o.mu.Unlock()
	return slices.Clone(o.requests)
}

// fetchFrom is test-only: one fixed loopback owner and its own credential.
func fetchFrom(url, credential string) registry.OwnerFetch {
	client := &http.Client{
		Transport:     &http.Transport{Proxy: nil, DisableKeepAlives: true},
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
	return func(ctx context.Context, _ registry.Descriptor) (int, []byte, error) {
		req, err := http.NewRequestWithContext(ctx, http.MethodGet, url+"/v1/status", nil)
		if err != nil {
			return 0, nil, err
		}
		req.Header.Set("Authorization", "Bearer "+credential)
		res, err := client.Do(req)
		if err != nil {
			return 0, nil, err
		}
		defer res.Body.Close()
		if res.Header.Get("Content-Type") != "application/json; charset=utf-8" {
			return 0, nil, errors.New("unexpected content type")
		}
		body, err := io.ReadAll(io.LimitReader(res.Body, 257))
		return res.StatusCode, body, err
	}
}

type path struct {
	*registry.Executor
	catalog *registry.CatalogPublication
	owner   atomic.Bool // The owner's separate decision.
}

func entry(instance string) registry.Descriptor {
	return registry.Descriptor{Instance: instance, ID: registry.OwnerStatus, Version: "0.2"}
}

// newPath builds the whole read: Identity, Mesh decision, owner decision,
// owner request and confined worker. Subject 1 may read only "alpha".
func newPath(t *testing.T, i *issuer, v *Verifier, fetch registry.OwnerFetch) *path {
	t.Helper()
	return newPathWith(t, v.Policy(scope, true, i.allow), fetch)
}

// allow is Mesh's own decision in these tests.
func (i *issuer) allow(who Principal, d registry.Descriptor) bool {
	return who.Issuer == i.name() && (who.Subject == "subject-1" && d.Instance == "alpha" || who.Subject == "subject-2" && d.Instance == "beta")
}

func newPathWith(t *testing.T, mesh registry.ExecutionPolicy, fetch registry.OwnerFetch) *path {
	t.Helper()
	if runtime.GOOS != "linux" || runtime.GOARCH != "amd64" {
		t.Skip("confined worker needs Linux x86-64")
	}
	dir, err := filepath.Abs("../worker-recovery")
	if err != nil {
		t.Fatal(err)
	}
	root := t.TempDir()
	for _, instance := range []string{"alpha", "beta"} {
		if err := exec.Command("python3", "-I", "-B", filepath.Join(dir, "worker_coordinator.py"), "--initialize", filepath.Join(root, instance)).Run(); err != nil {
			t.Fatal(err)
		}
	}
	p := &path{}
	p.owner.Store(true)
	if p.catalog, err = registry.NewCatalogPublication([]registry.Descriptor{entry("alpha"), entry("beta")}); err != nil {
		t.Fatal(err)
	}
	decide := func(context.Context, registry.Descriptor) (bool, error) { return p.owner.Load(), nil }
	if p.Executor, err = registry.NewOwnerStatusExecutor(p.catalog, mesh, decide, fetch, dir, root, 2, 2*time.Second); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		ctx, cancel := context.WithTimeout(context.Background(), 6*time.Second)
		defer cancel()
		if !p.Shutdown(ctx) {
			t.Error("executor did not drain")
		}
	})
	return p
}

func (p *path) read(t *testing.T, token, instance string) registry.Outcome {
	t.Helper()
	ctx := t.Context()
	if token != "" {
		ctx = WithToken(ctx, token)
	}
	return p.Execute(ctx, instance, registry.OwnerStatus)
}

var (
	allowed = registry.Outcome{Code: "ok", State: "ready"}
	hidden  = registry.Outcome{Code: "unavailable"}
)

func (i *issuer) activate(c claims) {
	i.set(func() {
		i.live = claims{"active": true, "iss": c["iss"], "sub": c["sub"], "client_id": c["client_id"], "jti": c["jti"], "scope": c["scope"]}
	})
}

func TestOwnerReadNeedsEveryDecision(t *testing.T) {
	i, o := newIssuer(t), newOwner(t)
	p := newPath(t, i, i.connect(t), fetchFrom(o.URL, ownerCredential))
	person, service := i.person(), i.service()
	now := time.Now().Unix()
	i.activate(person)
	for name, token := range map[string]string{
		"no token":     "",
		"not a token":  "opaque",
		"forged":       sign(t, person, nil, strangerKey),
		"other Space":  sign(t, with(person, claims{"iss": i.URL + "/realms/restricted"}), nil, signingKey),
		"other target": sign(t, with(person, claims{"aud": "relay-api"}), nil, signingKey),
		"other scope":  sign(t, with(person, claims{"scope": "openid"}), nil, signingKey),
		"other client": sign(t, with(person, claims{"client_id": "stranger", "azp": "stranger"}), nil, signingKey),
		"expired":      sign(t, with(person, claims{"iat": now - 200, "exp": now - 6}), nil, signingKey),
	} {
		if got := p.read(t, token, "alpha"); got != hidden {
			t.Error(name, got)
		}
	}
	if i.checks.Load() != 0 {
		t.Error("an unusable token was sent to Identity")
	}
	token := sign(t, person, nil, signingKey)
	if got := p.read(t, token, "beta"); got != hidden {
		t.Error("caller read another instance", got)
	}
	p.owner.Store(false)
	if got := p.read(t, token, "alpha"); got != hidden {
		t.Error("owner refusal ignored", got)
	}
	p.owner.Store(true)
	i.set(func() { i.live = claims{"active": false} })
	if got := p.read(t, token, "alpha"); got != hidden {
		t.Error("revoked token accepted", got)
	}
	i.set(func() {
		i.override["introspect"] = func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(http.StatusBadGateway) }
	})
	if got := p.read(t, token, "alpha"); got != hidden {
		t.Error("Identity outage became an acceptance", got)
	}
	i.set(func() { delete(i.override, "introspect") })
	if seen := o.seen(); len(seen) != 0 {
		t.Fatal("a refused call reached the owner", len(seen))
	}

	i.activate(person)
	if got := p.read(t, token, "alpha"); got != allowed {
		t.Fatal("person refused", got)
	}
	i.activate(service)
	if got := p.read(t, sign(t, service, nil, signingKey), "beta"); got != allowed {
		t.Fatal("service refused", got)
	}
	// The owner sees only Mesh's own credential, never the caller or token.
	seen := o.seen()
	if len(seen) != 2 {
		t.Fatal("unexpected owner requests", len(seen))
	}
	for _, request := range seen {
		if !strings.Contains(request, ownerCredential) || strings.Contains(request, token) || strings.Contains(request, "subject-") || strings.Contains(request, "mesh-desktop") {
			t.Fatal("caller data reached the owner")
		}
	}
}

func TestRevocationDuringOwnerReadHidesTheAnswer(t *testing.T) {
	i, o := newIssuer(t), newOwner(t)
	p := newPath(t, i, i.connect(t), fetchFrom(o.URL, ownerCredential))
	person := i.person()
	token := sign(t, person, nil, signingKey)
	i.activate(person)
	o.during = func() { i.set(func() { i.live = claims{"active": false} }) }
	if got := p.read(t, token, "alpha"); got != hidden {
		t.Fatal("answer disclosed after revocation", got)
	}
	if len(o.seen()) != 1 || i.checks.Load() != 2 {
		t.Fatal("expected one read between two checks", len(o.seen()), i.checks.Load())
	}
}

func TestWithdrawalDuringOwnerReadHidesTheAnswer(t *testing.T) {
	i, o := newIssuer(t), newOwner(t)
	p := newPath(t, i, i.connect(t), fetchFrom(o.URL, ownerCredential))
	person := i.person()
	i.activate(person)
	o.during = func() {
		id, err := p.catalog.Current()
		if err == nil {
			_, _, err = p.catalog.Publish(id, []registry.Descriptor{entry("beta")})
		}
		if err != nil {
			t.Error(err)
		}
	}
	if got := p.read(t, sign(t, person, nil, signingKey), "alpha"); got != hidden || len(o.seen()) != 1 {
		t.Fatal("answer disclosed after withdrawal", got)
	}
}

// TestIdentityOwnerReadFromWardveil uses the reviewed Wardveil binary when CI
// gives its path. Identity is still the stand-in.
func TestIdentityOwnerReadFromWardveil(t *testing.T) {
	binary := os.Getenv("MESH_WARDVEIL_BINARY")
	if binary == "" {
		t.Skip("no reviewed Wardveil binary")
	}
	credential := func() string {
		b := make([]byte, 32)
		if _, err := rand.Read(b); err != nil {
			t.Fatal(err)
		}
		return hex.EncodeToString(b)
	}
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	addr := l.Addr().String()
	l.Close()
	status, data := credential(), t.TempDir()
	cmd := exec.Command(binary)
	cmd.Dir = data
	cmd.Env = []string{"WARDVEIL_LISTEN=" + addr, "WARDVEIL_DATA_DIR=" + filepath.Join(data, "journal"),
		"WARDVEIL_INGEST_TOKEN=" + credential(), "WARDVEIL_READ_TOKEN=" + credential(), "WARDVEIL_STATUS_TOKEN=" + status}
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	defer func() { _ = cmd.Process.Kill(); _ = cmd.Wait() }()
	fetch := fetchFrom("http://"+addr, status)
	for deadline := time.Now().Add(10 * time.Second); ; time.Sleep(50 * time.Millisecond) {
		if code, _, err := fetch(t.Context(), registry.Descriptor{}); err == nil && code == http.StatusOK {
			break
		}
		if time.Now().After(deadline) {
			t.Fatal("Wardveil did not start")
		}
	}
	i := newIssuer(t)
	p := newPath(t, i, i.connect(t), fetch)
	person := i.person()
	token := sign(t, person, nil, signingKey)
	i.activate(person)
	if got := p.read(t, token, "alpha"); got != allowed {
		t.Fatal("verified caller refused", got)
	}
	if got := p.read(t, "", "alpha"); got != hidden {
		t.Fatal("anonymous caller served", got)
	}
	i.set(func() { i.live = claims{"active": false} })
	if got := p.read(t, token, "alpha"); got != hidden {
		t.Fatal("revoked caller served", got)
	}
	// An Identity token is not a Wardveil credential.
	if code, _, err := fetchFrom("http://"+addr, token)(t.Context(), registry.Descriptor{}); err == nil && code == http.StatusOK {
		t.Fatal("Wardveil accepted an Identity token")
	}
}
