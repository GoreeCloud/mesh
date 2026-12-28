// SPDX-License-Identifier: Apache-2.0
package server

import (
	"context"
	"crypto/sha256"
	"crypto/tls"
	"crypto/x509"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"mime"
	"net/http"
	"net/url"
	"os"
	"regexp"
	"slices"
	"strings"
	"sync"
	"time"
)

const (
	maxToken       = 8192
	maxLifetime    = time.Hour // longer-lived ones are refresh tokens, not access tokens
	clockTolerance = 5 * time.Second
	checkTimeout   = 5 * time.Second
	maxAnswer      = 64 << 10
	maxChecks      = 4
	missBurst      = 20 // refused tokens allowed at once
	missRefill     = 2  // and per second after that
	maxRemembered  = 16
)

var (
	bearerToken = regexp.MustCompile(`^[A-Za-z0-9._~+/-]+=*$`)
	appName     = regexp.MustCompile(`^[\p{L}\p{N}](?:[\p{L}\p{N} ._-]{0,22}[\p{L}\p{N}])?$`)
)

// HTTP configures sign-in for one person. Every value is required.
type HTTP struct {
	Listen        string `json:"listen"`             // unix:/absolute/path or 127.0.0.1:port
	Resource      string `json:"resource"`           // public URL of the MCP endpoint
	Issuer        string `json:"issuer"`             // exact issuer of the sign-in service
	Introspection string `json:"introspection_url"`  // on the issuer's own host
	ClientID      string `json:"client_id"`          // used for this Gateway and nothing else
	ClientName    string `json:"client_name"`        // the app that signs in with it, as services should see it; may be left out
	SecretFile    string `json:"client_secret_file"` // readable only by its owner
	KeyFile       string `json:"client_key_file"`    // instead of a secret: a P-256 key whose public half the sign-in service has
	AppID         string `json:"app_id"`             // with a key: the one app whose sign-ins count; client_id is then the Gateway's own name
	Subject       string `json:"subject"`            // the one person who may use it
	Scope         string `json:"scope"`
	ActScope      string `json:"act_scope"` // needed as well to change anything; may be left out
	RequireMFA    *bool  `json:"require_mfa"`
	MFADays       int    `json:"mfa_days"` // how long one sign-in with a second factor lasts; 0 leaves that to the sign-in service
	MFAFile       string `json:"mfa_file"` // where the Gateway remembers which sign-ins used one

	resource *url.URL
}

func httpsURL(s string) (*url.URL, bool) {
	u, err := url.Parse(s)
	return u, err == nil && u.Scheme == "https" && u.Host != "" && u.User == nil && u.RawQuery == "" && u.Fragment == "" && !u.ForceQuery && !strings.Contains(u.Path, "..")
}

func (h *HTTP) check() error {
	issuer, ok := httpsURL(h.Issuer)
	if !ok {
		return errors.New("http: issuer must be an https URL")
	}
	introspection, ok := httpsURL(h.Introspection)
	if !ok || introspection.Host != issuer.Host {
		return errors.New("http: introspection_url must be an https URL on the issuer's host")
	}
	resource, ok := httpsURL(h.Resource)
	if !ok || len(resource.Path) < 2 || strings.HasSuffix(resource.Path, "/") || resource.EscapedPath() != resource.Path || strings.HasPrefix(resource.Path, wellKnown) {
		return errors.New("http: resource must be an https URL with a path, such as https://mesh.example/mcp")
	}
	if h.ClientID == "" || h.Subject == "" || h.Scope == "" || strings.ContainsAny(h.Scope, " \t\r\n\"\\") {
		return errors.New("http: client_id, subject and one scope are required")
	}
	if (h.SecretFile == "") == (h.KeyFile == "") {
		return errors.New("http: exactly one of client_secret_file and client_key_file is required")
	}
	if (h.KeyFile == "") != (h.AppID == "") || h.AppID == h.ClientID {
		return errors.New("http: app_id belongs to client_key_file and names the app, not this Gateway")
	}
	if strings.ContainsAny(h.ActScope, " \t\r\n\"\\") || h.ActScope == h.Scope {
		return errors.New("http: act_scope must be one scope, different from scope")
	}
	if h.ClientName != "" && !appName.MatchString(h.ClientName) {
		return errors.New("http: client_name must be 1 to 24 letters, digits, spaces, dots, dashes or underscores")
	}
	if h.RequireMFA == nil {
		return errors.New("http: require_mfa must be set to true or false")
	}
	if err := h.checkMFA(); err != nil {
		return err
	}
	if !strings.HasPrefix(h.Listen, "unix:/") && !regexp.MustCompile(`^127\.0\.0\.1:[0-9]{1,5}$`).MatchString(h.Listen) {
		return errors.New("http: listen must be unix:/absolute/path or 127.0.0.1:port; put a TLS proxy in front")
	}
	h.resource = resource
	return nil
}

// refusal is the only error a caller sees. Reason is a fixed word for the log.
type refusal struct {
	status int
	reason string
}

func (r *refusal) Error() string { return r.reason }

// signIn asks the sign-in service about every request. It keeps no session, so
// a sign-out or a revoked token takes effect on the next request.
type signIn struct {
	config HTTP
	secret string
	key    *serviceKey // instead of the secret
	client *http.Client
	slots  chan struct{}
	now    func() time.Time
	proofs *proofs
	report func(string) // logs a problem that does not refuse the request

	mu    sync.Mutex
	miss  float64 // refused tokens still allowed
	asked time.Time
	good  map[[32]byte]time.Time // digests that passed before; they skip only the limit
}

func newSignIn(h HTTP, roots *x509.CertPool) (*signIn, error) {
	if err := h.check(); err != nil {
		return nil, err
	}
	secret, key, err := h.credential()
	if err != nil {
		return nil, err
	}
	known, err := newProofs(h)
	if err != nil {
		return nil, err
	}
	return &signIn{
		proofs: known, report: func(string) {},
		config: h, secret: secret, key: key, slots: make(chan struct{}, maxChecks), now: time.Now, miss: missBurst, good: map[[32]byte]time.Time{},
		client: &http.Client{
			Timeout:       checkTimeout,
			CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
			// No proxy: this connection carries tokens and a credential.
			Transport: &http.Transport{
				TLSClientConfig:     &tls.Config{RootCAs: roots, MinVersion: tls.VersionTLS12},
				TLSHandshakeTimeout: checkTimeout, ForceAttemptHTTP2: true, MaxIdleConnsPerHost: maxChecks, IdleConnTimeout: time.Minute,
			},
		},
	}, nil
}

// credential reads what this Gateway shows the sign-in service: a secret, or a key.
func (h *HTTP) credential() (string, *serviceKey, error) {
	if h.KeyFile != "" {
		key, err := readKey(h.KeyFile)
		if err != nil {
			return "", nil, fmt.Errorf("http: client_key_file: %w", err)
		}
		return "", key, nil
	}
	if err := ownerOnly(h.SecretFile, false); err != nil {
		return "", nil, fmt.Errorf("http: client_secret_file: %w", err)
	}
	info, err := os.Stat(h.SecretFile)
	if err != nil || info.Mode().Perm()&0o077 != 0 || info.Size() > 4096 {
		return "", nil, errors.New("http: client_secret_file must be readable only by you")
	}
	data, err := os.ReadFile(h.SecretFile)
	secret := strings.TrimSpace(string(data))
	if err != nil || secret == "" || strings.ContainsAny(secret, "\r\n") {
		return "", nil, errors.New("http: client_secret_file must hold one line")
	}
	return secret, nil, nil
}

// app is the one app whose sign-ins count.
func (h *HTTP) app() string {
	if h.AppID != "" {
		return h.AppID
	}
	return h.ClientID
}

// admit limits how often unknown tokens reach the sign-in service. A token that
// passed before is not limited, so a flood of bad ones cannot lock its owner out.
func (s *signIn) admit(digest [32]byte) bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	now := s.now()
	s.miss = min(missBurst, s.miss+now.Sub(s.asked).Seconds()*missRefill)
	s.asked = now
	if until, ok := s.good[digest]; ok && now.Before(until) {
		return true
	}
	if s.miss < 1 {
		return false
	}
	s.miss--
	return true
}

func (s *signIn) settle(digest [32]byte, until time.Time) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if until.IsZero() {
		delete(s.good, digest)
		return
	}
	if _, known := s.good[digest]; !known {
		s.miss = min(missBurst, s.miss+1) // it was good, so give the attempt back
	}
	now := s.now()
	for d, t := range s.good {
		if !now.Before(t) || len(s.good) >= maxRemembered {
			delete(s.good, d)
		}
	}
	s.good[digest] = until
}

// verify returns no refusal only for a live token of the configured person. The
// first value says whether that token may also change things.
func (s *signIn) verify(ctx context.Context, header []string) (bool, *refusal) {
	if len(header) == 0 {
		return false, &refusal{http.StatusUnauthorized, "no token"}
	}
	scheme, token, _ := strings.Cut(header[0], " ")
	if len(header) != 1 || !strings.EqualFold(scheme, "bearer") || len(token) > maxToken || !bearerToken.MatchString(token) {
		return false, &refusal{http.StatusUnauthorized, "malformed"}
	}
	digest := sha256.Sum256([]byte(token))
	if !s.admit(digest) {
		return false, &refusal{http.StatusTooManyRequests, "too many refused tokens"}
	}
	select {
	case s.slots <- struct{}{}:
		defer func() { <-s.slots }()
	case <-ctx.Done():
		return false, &refusal{http.StatusServiceUnavailable, "canceled"}
	}
	answer, err := s.introspect(ctx, token)
	if err != nil {
		return false, &refusal{http.StatusServiceUnavailable, "sign-in service unavailable"}
	}
	if answer.Active && answer.Methods == nil {
		answer.Methods = answer.stated(token)
	}
	if r := s.judge(answer); r != nil {
		s.settle(digest, time.Time{})
		return false, r
	}
	s.settle(digest, time.Unix(answer.Expires, 0))
	return s.config.ActScope != "" && slices.Contains(strings.Fields(answer.Scope), s.config.ActScope), nil
}

type audience []string

func (a *audience) UnmarshalJSON(b []byte) error {
	var one string
	if json.Unmarshal(b, &one) == nil {
		*a = audience{one}
		return nil
	}
	return json.Unmarshal(b, (*[]string)(a))
}

type introspection struct {
	Active   bool     `json:"active"`
	Issuer   string   `json:"iss"`
	Subject  string   `json:"sub"`
	Audience audience `json:"aud"`
	ClientID string   `json:"client_id"`
	Scope    string   `json:"scope"`
	Issued   int64    `json:"iat"`
	Expires  int64    `json:"exp"`
	Methods  []string `json:"amr"`       // nil when the service does not say
	SignedIn int64    `json:"auth_time"` // stays the same when a sign-in is renewed
	Actor    any      `json:"act"`
}

// stated returns the sign-in methods written in the token itself. GoreeCloud
// Identity puts them there and leaves them out of its answer. The service has just
// confirmed this exact token, signature included, so its contents are the service's
// own words. Anything that is not that service's access token, or that disagrees
// with the answer, states nothing.
func (a introspection) stated(token string) []string {
	parts := strings.Split(token, ".")
	if len(parts) != 3 {
		return nil
	}
	var head struct {
		Type      string `json:"typ"`
		Algorithm string `json:"alg"`
	}
	var own introspection
	for i, into := range []any{&head, &own} {
		data, err := base64.RawURLEncoding.DecodeString(parts[i])
		if err != nil || json.Unmarshal(data, into) != nil {
			return nil
		}
	}
	if !strings.EqualFold(head.Type, "at+jwt") || head.Algorithm == "" || strings.EqualFold(head.Algorithm, "none") || own.Issuer != a.Issuer ||
		own.Subject != a.Subject || own.ClientID != a.ClientID || own.Issued != a.Issued || own.Expires != a.Expires {
		return nil
	}
	return own.Methods
}

func (s *signIn) judge(a introspection) *refusal {
	c, now := s.config, s.now()
	issued, expires := time.Unix(a.Issued, 0), time.Unix(a.Expires, 0)
	unauthorized := func(reason string) *refusal { return &refusal{http.StatusUnauthorized, reason} }
	switch {
	case !a.Active:
		return unauthorized("inactive")
	case a.Issuer != c.Issuer:
		return unauthorized("issuer")
	case a.ClientID != c.app() || len(a.Audience) != 1 || a.Audience[0] != c.ClientID:
		return unauthorized("audience")
	case a.Issued <= 0 || issued.After(now.Add(clockTolerance)) || !now.Before(expires):
		return unauthorized("time")
	case expires.Sub(issued) > maxLifetime:
		return unauthorized("lifetime")
	case a.Actor != nil:
		return unauthorized("delegated")
	case a.Subject != c.Subject:
		return &refusal{http.StatusForbidden, "person"}
	case !slices.Contains(strings.Fields(a.Scope), c.Scope):
		return &refusal{http.StatusForbidden, "scope"}
	case !*c.RequireMFA:
		return nil
	case s.proofs.expired(a.SignedIn, now):
		return unauthorized("sign-in too old")
	case slices.Contains(a.Methods, "mfa"):
		if s.proofs.add(a.SignedIn, now) != nil {
			s.report("second factor not saved")
		}
		return nil
	case a.Methods == nil && s.proofs.has(a.SignedIn):
		return nil // the service forgot how, but this very sign-in used one
	}
	return unauthorized("second factor") // signing in again can fix this
}

func (s *signIn) introspect(ctx context.Context, token string) (introspection, error) {
	var a introspection
	form := url.Values{"token": {token}, "token_type_hint": {"access_token"}}
	if s.key != nil {
		proof, err := s.key.proof(s.config.ClientID, s.config.Issuer, s.now())
		if err != nil {
			return a, errGone
		}
		form.Set("client_id", s.config.ClientID)
		form.Set("client_assertion_type", "urn:ietf:params:oauth:client-assertion-type:jwt-bearer")
		form.Set("client_assertion", proof)
	}
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, s.config.Introspection, strings.NewReader(form.Encode()))
	if err != nil {
		return a, err
	}
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	request.Header.Set("Accept", "application/json")
	if s.key == nil {
		request.SetBasicAuth(url.QueryEscape(s.config.ClientID), url.QueryEscape(s.secret))
	}
	response, err := s.client.Do(request)
	if err != nil {
		return a, errGone
	}
	defer response.Body.Close()
	kind, _, err := mime.ParseMediaType(response.Header.Get("Content-Type"))
	if err != nil || kind != "application/json" || response.StatusCode != http.StatusOK {
		return a, errGone
	}
	body, err := io.ReadAll(io.LimitReader(response.Body, maxAnswer+1))
	if err != nil || len(body) > maxAnswer || json.Unmarshal(body, &a) != nil {
		return a, errGone
	}
	return a, nil
}
