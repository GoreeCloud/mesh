// SPDX-License-Identifier: Apache-2.0
package server

import (
	"context"
	"crypto/x509"
	"encoding/base64"
	"encoding/json"
	"errors"
	"io"
	"mime"
	"net"
	"net/http"
	"os"
	"strings"
	"sync"
	"syscall"
	"time"
)

const (
	wellKnown  = "/.well-known/oauth-protected-resource"
	maxWaiting = 8
)

// site serves the MCP endpoint and the public document that tells a client
// where to sign in. Nothing else is reachable.
type site struct {
	g      *Gateway
	signIn *signIn
	busy   chan struct{}
	mu     sync.Mutex
	logged time.Time
	hidden int
}

func newSite(g *Gateway, h HTTP, roots *x509.CertPool) (*site, error) {
	s, err := newSignIn(h, roots)
	if err != nil {
		return nil, err
	}
	s.report = func(problem string) { g.record("problem", "reason", problem) }
	return &site{g: g, signIn: s, busy: make(chan struct{}, maxWaiting)}, nil
}

func (s *site) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	c := s.signIn.config
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	switch {
	case !strings.EqualFold(r.Host, c.resource.Host):
		http.Error(w, "Unknown host", http.StatusMisdirectedRequest)
	case r.URL.Path == wellKnown || r.URL.Path == wellKnown+c.resource.Path:
		if r.Method != http.MethodGet {
			w.Header().Set("Allow", http.MethodGet)
			http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
			return
		}
		s.json(w, http.StatusOK, map[string]any{
			"resource": c.Resource, "resource_name": "GoreeCloud Mesh", "authorization_servers": []string{c.Issuer},
			"scopes_supported": s.scopes(), "bearer_methods_supported": []string{"header"},
		})
	case r.URL.Path == c.resource.Path:
		s.endpoint(w, r)
	default:
		http.NotFound(w, r)
	}
}

func (s *site) json(w http.ResponseWriter, status int, v any) {
	data, err := marshal(v)
	if err != nil {
		status, data = http.StatusInternalServerError, []byte("{}")
	}
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	w.Write(data)
}

func (s *site) endpoint(w http.ResponseWriter, r *http.Request) {
	// Browsers send Origin. No browser page has a reason to call this endpoint.
	if len(r.Header.Values("Origin")) > 0 {
		http.Error(w, "Browser requests are not accepted", http.StatusForbidden)
		return
	}
	may, refused := s.signIn.verify(r.Context(), r.Header.Values("Authorization"))
	if refused != nil {
		s.refuse(w, refused)
		return
	}
	if r.Method != http.MethodPost {
		w.Header().Set("Allow", http.MethodPost)
		http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
		return
	}
	select {
	case s.busy <- struct{}{}:
		defer func() { <-s.busy }()
	default:
		w.Header().Set("Retry-After", "2")
		http.Error(w, "Busy", http.StatusServiceUnavailable)
		return
	}
	if kind, _, err := mime.ParseMediaType(r.Header.Get("Content-Type")); err != nil || kind != "application/json" {
		http.Error(w, "Send application/json", http.StatusUnsupportedMediaType)
		return
	}
	body, err := io.ReadAll(http.MaxBytesReader(w, r.Body, maxFrame))
	if err != nil {
		http.Error(w, "The request is too large or incomplete", http.StatusRequestEntityTooLarge)
		return
	}
	ctx := context.WithValue(r.Context(), clientKey{}, client{"web", may, s.signIn.config.ClientName})
	status, answer := s.answer(ctx, r.Header, body)
	if status == http.StatusForbidden {
		s.refuse(w, &refusal{status, "act scope"})
		return
	}
	if r.Context().Err() != nil {
		return
	}
	if answer == nil {
		w.WriteHeader(status)
		return
	}
	s.json(w, status, answer)
}

// scopes are what a client should ask for.
func (s *site) scopes() []string {
	if c := s.signIn.config; c.ActScope != "" && s.g.writes {
		return []string{c.Scope, c.ActScope}
	}
	return []string{s.signIn.config.Scope}
}

func (s *site) refuse(w http.ResponseWriter, r *refusal) {
	c := s.signIn.config
	if r.reason != "no token" {
		s.note(r.reason)
	}
	challenge := `Bearer resource_metadata="https://` + c.resource.Host + wellKnown + c.resource.Path + `", scope="` + strings.Join(s.scopes(), " ") + `"`
	switch {
	case r.status == http.StatusUnauthorized && r.reason != "no token":
		challenge += `, error="invalid_token"`
	case r.reason == "scope" || r.reason == "act scope":
		challenge += `, error="insufficient_scope"`
	case r.status != http.StatusUnauthorized:
		challenge = ""
	}
	if challenge != "" {
		w.Header().Set("WWW-Authenticate", challenge)
	}
	if r.status == http.StatusTooManyRequests || r.status == http.StatusServiceUnavailable {
		w.Header().Set("Retry-After", "2")
	}
	http.Error(w, http.StatusText(r.status), r.status)
}

// note records a refusal at most once a second, so a flood cannot fill the log.
func (s *site) note(reason string) {
	s.mu.Lock()
	now := time.Now()
	if now.Sub(s.logged) < time.Second {
		s.hidden++
		s.mu.Unlock()
		return
	}
	hidden := s.hidden
	s.logged, s.hidden = now, 0
	s.mu.Unlock()
	s.g.record("refused", "reason", reason, "unlogged", hidden)
}

// answer handles one signed-in message. A nil answer means an empty body.
func (s *site) answer(ctx context.Context, h http.Header, body []byte) (int, any) {
	reply := func(status int, id json.RawMessage, f *failure) (int, any) {
		m := map[string]any{"jsonrpc": "2.0", "error": f}
		if len(id) > 0 {
			m["id"] = id
		}
		return status, m
	}
	var m message
	if !json.Valid(body) {
		return reply(http.StatusBadRequest, nil, &failure{Code: -32700, Message: "Invalid JSON"})
	}
	if json.Unmarshal(body, &m) != nil || m.Version != "2.0" || m.Method == "" {
		return reply(http.StatusBadRequest, nil, &failure{Code: -32600, Message: "Invalid request"})
	}
	if len(m.ID) == 0 {
		return http.StatusAccepted, nil // no notification needs any action here
	}
	if _, ok := validID(m.ID); !ok {
		return reply(http.StatusBadRequest, nil, &failure{Code: -32600, Message: "Invalid request"})
	}
	var p struct {
		Name            string                     `json:"name"`
		ProtocolVersion string                     `json:"protocolVersion"`
		Meta            map[string]json.RawMessage `json:"_meta"`
	}
	json.Unmarshal(m.Params, &p)
	if m.Method == "initialize" {
		// An older client. Tell it which revision to use instead.
		return reply(http.StatusBadRequest, m.ID, &failure{-32022, "Unsupported protocol version",
			map[string]any{"supported": []string{Version}, "requested": plain(p.ProtocolVersion, 64)}})
	}
	var version string
	json.Unmarshal(p.Meta[metaPrefix+"protocolVersion"], &version)
	if !header(h, "MCP-Protocol-Version", version, false) || !header(h, "Mcp-Method", m.Method, false) ||
		m.Method == "tools/call" && !header(h, "Mcp-Name", p.Name, true) {
		return reply(http.StatusBadRequest, m.ID, &failure{Code: -32020, Message: "A required header is missing or does not match the body"})
	}
	if s.g.writes && m.Method == "tools/call" && p.Name == "act" && !from(ctx).act {
		return http.StatusForbidden, nil // the client can ask its person for more
	}
	result, f := s.g.handle(ctx, m.Method, m.Params)
	if f == nil {
		return http.StatusOK, map[string]any{"jsonrpc": "2.0", "id": m.ID, "result": result}
	}
	switch f.Code {
	case -32601:
		return reply(http.StatusNotFound, m.ID, f)
	case -32603:
		return reply(http.StatusInternalServerError, m.ID, f)
	}
	return reply(http.StatusBadRequest, m.ID, f)
}

// header reports whether exactly one header has the body's value.
func header(h http.Header, name, want string, encoded bool) bool {
	v := h.Values(name)
	if len(v) != 1 || want == "" {
		return false
	}
	got := v[0]
	if inner, ok := strings.CutPrefix(got, "=?base64?"); encoded && ok && strings.HasSuffix(inner, "?=") {
		raw, err := base64.StdEncoding.DecodeString(strings.TrimSuffix(inner, "?="))
		if err != nil {
			return false
		}
		got = string(raw)
	}
	return got == want
}

// listen opens a socket that only this user and root can use, or a loopback port.
func listen(address string) (net.Listener, error) {
	path, ok := strings.CutPrefix(address, "unix:")
	if !ok {
		return net.Listen("tcp4", address)
	}
	if info, err := os.Lstat(path); err == nil {
		// Clear only our own dead socket, never a live one or another file.
		st, owned := info.Sys().(*syscall.Stat_t)
		if info.Mode()&os.ModeSocket == 0 || !owned || int(st.Uid) != os.Getuid() {
			return nil, errors.New("something else is at the socket path")
		}
		if c, err := net.DialTimeout("unix", path, time.Second); err == nil {
			c.Close()
			return nil, errors.New("the Gateway is already running")
		}
		os.Remove(path)
	}
	old := syscall.Umask(0o177)
	defer syscall.Umask(old)
	return net.Listen("unix", path)
}

// ServeHTTP answers signed-in requests until ctx ends. A TLS proxy must be in front.
func (g *Gateway) ServeHTTP(ctx context.Context, h HTTP) error {
	s, err := newSite(g, h, nil)
	if err != nil {
		return err
	}
	l, err := listen(h.Listen)
	if err != nil {
		return err
	}
	return s.serve(ctx, l)
}

func (s *site) serve(ctx context.Context, l net.Listener) error {
	server := &http.Server{
		Handler: s, ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 15 * time.Second,
		WriteTimeout: callTimeout + connectTimeout + 15*time.Second, IdleTimeout: 2 * time.Minute, MaxHeaderBytes: 32 << 10,
		BaseContext: func(net.Listener) context.Context { return ctx },
	}
	done := make(chan struct{})
	go func() {
		defer close(done)
		<-ctx.Done()
		limit, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		if server.Shutdown(limit) != nil {
			server.Close()
		}
	}()
	s.g.record("listening", "resource", s.signIn.config.Resource)
	if err := server.Serve(l); !errors.Is(err, http.ErrServerClosed) {
		return err
	}
	<-done
	return nil
}
