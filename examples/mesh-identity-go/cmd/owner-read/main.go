// SPDX-License-Identifier: Apache-2.0

// Command owner-read answers one question for a signed-in caller: is Wardveil
// working? It is for a private trial with made-up accounts, not a release.
//
// It listens on a private Unix socket and serves GET /v1/wardveil/status. The
// caller sends an Identity access token. Mesh checks it online and decides,
// swaps it for one that only Wardveil accepts, and Wardveil decides for itself.
// Mesh checks the caller again before it answers.
//
// The log holds a time, a result and a fixed reason. It never names a caller.
package main

import (
	"bytes"
	"context"
	"crypto/x509"
	"encoding/json"
	"errors"
	"io"
	"log/slog"
	"net"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"sync"
	"syscall"
	"time"

	"github.com/GoreeCloud/identity/integrations/oidc/accesstoken"
	registry "github.com/GoreeCloud/mesh/examples/mesh-core-go"
	identity "github.com/GoreeCloud/mesh/examples/mesh-identity-go"
)

const (
	route    = "/v1/wardveil/status"
	audience = "mesh-api"
	scope    = "mesh.status.read"
	forwards = "wardveil.status.read"
	instance = "trial"

	readTimeout = 2 * time.Second
	atOnce      = 2
)

// loopbackOwner keeps the exchanged token on this machine.
var loopbackOwner = regexp.MustCompile(`^http://127\.0\.0\.1:[1-9][0-9]{3,4}$`)

type config struct {
	Issuer      string                         `json:"issuer"`       // One Identity Space.
	CAFile      string                         `json:"ca_file"`      // Its certificate authority.
	KeyFile     string                         `json:"key_file"`     // Mesh's own key. No shared secret is accepted.
	Callers     map[string]identity.CallerType `json:"callers"`      // Apps and services that may call.
	Allow       []string                       `json:"allow"`        // Subjects that Mesh allows.
	OwnerURL    string                         `json:"owner_url"`    // Wardveil on this machine.
	RecoveryDir string                         `json:"recovery_dir"` // Mesh's worker-recovery folder.
	StateRoot   string                         `json:"state_root"`   // Holds the "trial" worker state.
	Socket      string                         `json:"socket"`
}

func load(path string) (c config, err error) {
	invalid := errors.New("invalid configuration")
	file, err := os.Open(path)
	if err != nil {
		return c, invalid
	}
	defer file.Close()
	info, err := file.Stat()
	if err != nil || !info.Mode().IsRegular() || info.Mode().Perm()&0o077 != 0 {
		return c, errors.New("the configuration must be a private regular file")
	}
	raw, err := io.ReadAll(io.LimitReader(file, 64*1024))
	if err != nil {
		return c, invalid
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	if decoder.Decode(&c) != nil || decoder.Decode(new(any)) != io.EOF {
		return c, invalid
	}
	for _, p := range []string{c.CAFile, c.KeyFile, c.RecoveryDir, c.StateRoot, c.Socket} {
		if !filepath.IsAbs(p) {
			return c, invalid
		}
	}
	if len(c.Allow) == 0 || slices.Contains(c.Allow, "") || !loopbackOwner.MatchString(c.OwnerURL) {
		return c, invalid
	}
	return c, nil
}

// refusal remembers why one call was refused. The executor hides the reason,
// but a caller must be able to tell "sign in again" from "not allowed".
type refusal struct {
	mu     sync.Mutex
	status int
	reason string
}

type refusalKey struct{}

// because records why this call is about to be refused.
func because(ctx context.Context, status int, reason string) {
	if r, ok := ctx.Value(refusalKey{}).(*refusal); ok {
		r.mu.Lock()
		defer r.mu.Unlock()
		r.status, r.reason = status, reason
	}
}

func becauseOf(ctx context.Context, err error) {
	var denied *identity.Denied
	if errors.As(err, &denied) {
		because(ctx, denied.Status(), denied.Reason)
		return
	}
	because(ctx, http.StatusServiceUnavailable, "configuration")
}

type service struct {
	executor *registry.Executor
	log      *slog.Logger
}

func newService(ctx context.Context, c config, log *slog.Logger) (*service, error) {
	pem, err := os.ReadFile(c.CAFile)
	roots := x509.NewCertPool()
	if err != nil || !roots.AppendCertsFromPEM(pem) {
		return nil, errors.New("certificate authority unavailable")
	}
	key, err := accesstoken.LoadClientKey(c.KeyFile)
	if err != nil {
		return nil, err
	}
	verifier, err := identity.Connect(ctx, identity.Config{Issuer: c.Issuer, Audience: audience, Key: key, Callers: c.Callers, RootCAs: roots})
	if err != nil {
		return nil, errors.New("Identity is unavailable or its settings are wrong")
	}
	decide, ownerToken, err := verifier.Forward(scope, forwards, func(p identity.Principal, _ registry.Descriptor) bool {
		return slices.Contains(c.Allow, p.Subject)
	})
	if err != nil {
		return nil, err
	}
	mesh := func(ctx context.Context, d registry.Descriptor) (bool, error) {
		ok, err := decide(ctx, d)
		if err != nil {
			becauseOf(ctx, err)
		} else if !ok {
			because(ctx, http.StatusForbidden, "not_allowed")
		}
		return ok, err
	}
	// Wardveil decides when it receives the request. Mesh cannot ask it earlier.
	owner := func(context.Context, registry.Descriptor) (bool, error) { return true, nil }
	catalog, err := registry.NewCatalogPublication([]registry.Descriptor{{ID: registry.OwnerStatus, Instance: instance, Version: "0.2"}})
	if err != nil {
		return nil, err
	}
	executor, err := registry.NewOwnerStatusExecutor(catalog, mesh, owner, fetch(c.OwnerURL, ownerToken), c.RecoveryDir, c.StateRoot, atOnce, readTimeout)
	if err != nil {
		return nil, err
	}
	return &service{executor, log}, nil
}

func fetch(url string, ownerToken identity.OwnerToken) registry.OwnerFetch {
	client := &http.Client{
		// No proxy: this request carries a token.
		Transport:     &http.Transport{Proxy: nil, DisableKeepAlives: true, DisableCompression: true},
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
	return func(ctx context.Context, _ registry.Descriptor) (int, []byte, error) {
		token, err := ownerToken(ctx)
		if err != nil {
			becauseOf(ctx, err)
			return 0, nil, err
		}
		request, err := http.NewRequestWithContext(ctx, http.MethodGet, url+"/v1/status", nil)
		if err != nil {
			return 0, nil, err
		}
		request.Header.Set("Authorization", "Bearer "+token)
		response, err := client.Do(request)
		if err != nil {
			because(ctx, http.StatusServiceUnavailable, "owner_unavailable")
			return 0, nil, err
		}
		defer response.Body.Close()
		switch response.StatusCode {
		case http.StatusForbidden:
			because(ctx, http.StatusForbidden, "owner_refused")
		case http.StatusUnauthorized:
			// Mesh accepted this caller a moment ago. Ask them to try again.
			because(ctx, http.StatusServiceUnavailable, "owner_rejected_token")
		}
		if response.Header.Get("Content-Type") != "application/json; charset=utf-8" {
			return 0, nil, errors.New("unexpected content type")
		}
		body, err := io.ReadAll(io.LimitReader(response.Body, 257))
		return response.StatusCode, body, err
	}
}

func (s *service) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	started := time.Now()
	status, state, reason := s.answer(r)
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	body := map[string]string{"state": state}
	if status != http.StatusOK {
		body = map[string]string{"error": map[int]string{400: "bad_request", 401: "sign_in_required", 403: "not_allowed", 404: "not_found"}[status]}
		if body["error"] == "" {
			body["error"] = "temporarily_unavailable"
		}
	}
	if status == http.StatusUnauthorized {
		w.Header().Set("WWW-Authenticate", "Bearer")
	}
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(body)
	s.log.Info("read", "status", status, "state", state, "reason", reason, "ms", time.Since(started).Milliseconds())
}

func (s *service) answer(r *http.Request) (status int, state, reason string) {
	if r.Method != http.MethodGet || r.URL.Path != route {
		return http.StatusNotFound, "", "route"
	}
	if r.URL.RawQuery != "" || r.URL.ForceQuery || r.ContentLength > 0 || len(r.TransferEncoding) != 0 {
		return http.StatusBadRequest, "", "request"
	}
	values := r.Header.Values("Authorization")
	if len(values) != 1 {
		return http.StatusUnauthorized, "", "no_token"
	}
	token, ok := strings.CutPrefix(values[0], "Bearer ")
	if !ok || token == "" || strings.ContainsAny(token, " \t") {
		return http.StatusUnauthorized, "", "no_token"
	}
	why := &refusal{}
	ctx := identity.WithToken(context.WithValue(r.Context(), refusalKey{}, why), token)
	outcome := s.executor.Execute(ctx, instance, registry.OwnerStatus)
	if outcome.Code == "ok" {
		return http.StatusOK, outcome.State, ""
	}
	why.mu.Lock()
	defer why.mu.Unlock()
	if why.status != 0 {
		return why.status, "", why.reason
	}
	return http.StatusServiceUnavailable, "", outcome.Code
}

// listen makes a socket that only this account can use. It replaces a socket
// left behind by a crash, but never a file or a socket that still answers.
func listen(path string) (net.Listener, error) {
	folder, err := os.Stat(filepath.Dir(path))
	if err != nil || !folder.IsDir() || folder.Mode().Perm()&0o077 != 0 {
		return nil, errors.New("the socket needs an existing private folder")
	}
	if info, err := os.Lstat(path); err == nil {
		if info.Mode().Type() != os.ModeSocket {
			return nil, errors.New("the socket path is taken by another file")
		}
		if c, err := net.DialTimeout("unix", path, time.Second); err == nil {
			c.Close()
			return nil, errors.New("another service is using the socket")
		}
		if err := os.Remove(path); err != nil {
			return nil, errors.New("the old socket cannot be removed")
		}
	}
	return net.Listen("unix", path)
}

func run(ctx context.Context, path string, out io.Writer) error {
	c, err := load(path)
	if err != nil {
		return err
	}
	starting, cancel := context.WithTimeout(ctx, 15*time.Second)
	defer cancel()
	s, err := newService(starting, c, slog.New(slog.NewJSONHandler(out, nil)))
	if err != nil {
		return err
	}
	l, err := listen(c.Socket)
	if err != nil {
		return err
	}
	server := &http.Server{Handler: s, ReadHeaderTimeout: 2 * time.Second, ReadTimeout: 5 * time.Second,
		WriteTimeout: 10 * time.Second, IdleTimeout: 30 * time.Second, MaxHeaderBytes: accesstoken.MaxTokenBytes + 4096}
	failed := make(chan error, 1)
	go func() { failed <- server.Serve(l) }()
	s.log.Info("ready")
	select {
	case err = <-failed:
	case <-ctx.Done():
		err = nil
	}
	// Finish running reads, including their worker, so that none is orphaned.
	stopping, done := context.WithTimeout(context.Background(), 8*time.Second)
	defer done()
	_ = server.Shutdown(stopping)
	if !s.executor.Shutdown(stopping) && err == nil {
		err = errors.New("a read did not stop in time")
	}
	return err
}

func main() {
	if len(os.Args) != 3 || os.Args[1] != "-config" {
		os.Stderr.WriteString("usage: owner-read -config FILE\n")
		os.Exit(2)
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	if err := run(ctx, os.Args[2], os.Stdout); err != nil {
		os.Stderr.WriteString("owner-read: " + err.Error() + "\n")
		os.Exit(1)
	}
}
