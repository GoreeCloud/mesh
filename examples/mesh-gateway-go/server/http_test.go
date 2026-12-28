// SPDX-License-Identifier: Apache-2.0
package server

import (
	"context"
	"crypto/x509"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

const goodToken = "good.token.value"

// idp is a disposable sign-in service that answers introspection only.
type idp struct {
	*httptest.Server
	mu     sync.Mutex
	calls  int
	last   *http.Request
	form   string
	change func(map[string]any)
	raw    http.HandlerFunc
}

func newIDP(t *testing.T) *idp {
	p := &idp{}
	p.Server = httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(r.Body)
		p.mu.Lock()
		defer p.mu.Unlock()
		p.calls++
		p.last, p.form = r, string(body)
		if p.raw != nil {
			p.raw(w, r)
			return
		}
		a := map[string]any{"active": false}
		if strings.Contains(p.form, "token="+goodToken+"&") {
			now := time.Now().Unix()
			a = map[string]any{"active": true, "iss": p.URL + "/o/mesh/", "sub": "owner", "aud": "mesh-client", "client_id": "mesh-client",
				"scope": "openid mesh.read offline_access", "iat": now, "exp": now + 600, "amr": []string{"pwd", "mfa"}}
			if p.change != nil {
				p.change(a)
			}
		}
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(a)
	}))
	t.Cleanup(p.Close)
	return p
}

func (p *idp) set(change func(map[string]any), raw http.HandlerFunc) {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.change, p.raw = change, raw
}

func (p *idp) count() int { p.mu.Lock(); defer p.mu.Unlock(); return p.calls }

func (p *idp) config(t *testing.T) HTTP {
	dir, _ := filepath.EvalSymlinks(t.TempDir())
	secret := filepath.Join(dir, "secret")
	os.WriteFile(secret, []byte("s3cret&=\n"), 0o600)
	mfa := true
	return HTTP{Listen: "127.0.0.1:0", Resource: "https://mesh.example/mcp", Issuer: p.URL + "/o/mesh/", Introspection: p.URL + "/o/introspect/",
		ClientID: "mesh-client", SecretFile: secret, Subject: "owner", Scope: "mesh.read", RequireMFA: &mfa}
}

type web struct {
	*rig
	idp  *idp
	site *site
}

func newWeb(t *testing.T) *web {
	r, p := newRig(t, "ok"), newIDP(t)
	roots := x509.NewCertPool()
	roots.AddCert(p.Certificate())
	s, err := newSite(r.g, p.config(t), roots)
	if err != nil {
		t.Fatal(err)
	}
	return &web{r, p, s}
}

func rpc(method, params string) string {
	return `{"jsonrpc":"2.0","id":1,"method":"` + method + `","params":{` + params + `}}`
}

// post sends a correct request. Each edit then changes one thing about it.
func (w *web) post(body string, edits ...func(*http.Request)) *httptest.ResponseRecorder {
	r := httptest.NewRequest(http.MethodPost, "https://mesh.example/mcp", strings.NewReader(body))
	var m struct {
		Method string
		Params struct{ Name string }
	}
	json.Unmarshal([]byte(body), &m)
	r.Header.Set("Authorization", "Bearer "+goodToken)
	r.Header.Set("Content-Type", "application/json")
	r.Header.Set("Accept", "application/json, text/event-stream")
	r.Header.Set("MCP-Protocol-Version", Version)
	r.Header.Set("Mcp-Method", m.Method)
	if m.Params.Name != "" {
		r.Header.Set("Mcp-Name", m.Params.Name)
	}
	for _, e := range edits {
		e(r)
	}
	out := httptest.NewRecorder()
	w.site.ServeHTTP(out, r)
	if strings.HasPrefix(out.Header().Get("Content-Type"), "application/json") && r.URL.Path == "/mcp" {
		record(w.t, out.Body.String()+"\n")
	}
	return out
}

func set(k, v string) func(*http.Request) { return func(r *http.Request) { r.Header.Set(k, v) } }
func del(k string) func(*http.Request)    { return func(r *http.Request) { r.Header.Del(k) } }

func TestHTTPSignedInRead(t *testing.T) {
	w := newWeb(t)
	for body, want := range map[string]string{
		rpc("server/discover", good): `"supportedVersions":["2026-07-28"]`,
		rpc("tools/list", good):      `"name":"find"`,
		rpc("tools/call", good+`,"name":"read","arguments":{"id":"notes.list_notes"}`): "One & two",
	} {
		if out := w.post(body); out.Code != 200 || !strings.Contains(out.Body.String(), want) || out.Header().Get("Cache-Control") != "no-store" {
			t.Fatal(body, out.Code, out.Body)
		}
	}
	w.idp.mu.Lock()
	defer w.idp.mu.Unlock()
	if w.idp.calls != 3 {
		t.Fatal("every request must be checked", w.idp.calls)
	}
	id, secret, _ := w.idp.last.BasicAuth()
	if id != "mesh-client" || secret != "s3cret%26%3D" || w.idp.last.URL.RawQuery != "" {
		t.Fatal("the Gateway did not identify itself correctly")
	}
}

func TestHTTPChallengeAndMetadata(t *testing.T) {
	w := newWeb(t)
	out := w.post(rpc("tools/list", good), del("Authorization"))
	want := `Bearer resource_metadata="https://mesh.example/.well-known/oauth-protected-resource/mcp", scope="mesh.read"`
	if out.Code != 401 || out.Header().Get("WWW-Authenticate") != want {
		t.Fatal(out.Code, out.Header())
	}
	for _, path := range []string{wellKnown, wellKnown + "/mcp"} {
		r := httptest.NewRequest(http.MethodGet, "https://mesh.example"+path, nil)
		out := httptest.NewRecorder()
		w.site.ServeHTTP(out, r)
		var m struct {
			Resource string   `json:"resource"`
			Servers  []string `json:"authorization_servers"`
			Scopes   []string `json:"scopes_supported"`
		}
		if json.Unmarshal(out.Body.Bytes(), &m) != nil || out.Code != 200 || m.Resource != "https://mesh.example/mcp" ||
			len(m.Servers) != 1 || m.Servers[0] != w.idp.URL+"/o/mesh/" || len(m.Scopes) != 1 {
			t.Fatal(path, out.Code, out.Body)
		}
		if s := out.Body.String(); strings.Contains(s, "mesh-client") || strings.Contains(s, "owner") {
			t.Fatal("the public document says too much", s)
		}
	}
	if w.idp.count() != 0 {
		t.Fatal("a request without a token reached the sign-in service")
	}
}

func TestHTTPRefusesOtherTokens(t *testing.T) {
	w := newWeb(t)
	w.want("find", `{"q":"notes"}`, true)
	before := w.file("calls")
	now := time.Now().Unix()
	for name, c := range map[string]struct {
		key  string
		to   any
		code int
	}{
		"inactive": {"active", false, 401}, "issuer": {"iss", w.idp.URL + "/o/other/", 401}, "client": {"client_id", "x", 401},
		"audience": {"aud", "x", 401}, "two audiences": {"aud", []string{"mesh-client", "x"}, 401}, "no audience": {"aud", nil, 401},
		"expired": {"exp", now - 1, 401}, "future": {"iat", now + 60, 401}, "no issue time": {"iat", nil, 401}, "no expiry": {"exp", nil, 401},
		"refresh token": {"exp", now + 30*86400, 401}, "delegated": {"act", map[string]string{"sub": "agent"}, 401},
		"another person": {"sub", "someone", 403}, "no person": {"sub", nil, 403}, "other scope": {"scope", "openid mesh.readers", 403},
		"no second factor": {"amr", []string{"pwd"}, 401}, "unknown method": {"amr", nil, 401},
	} {
		w.idp.set(func(a map[string]any) { a[c.key] = c.to }, nil)
		out := w.post(rpc("tools/call", good+`,"name":"read","arguments":{"id":"notes.list_notes"}`))
		if out.Code != c.code || strings.Contains(out.Body.String(), "notes") {
			t.Fatal(name, out.Code, out.Body)
		}
		challenge := out.Header().Get("WWW-Authenticate")
		if (c.code == 401) != strings.Contains(challenge, "invalid_token") || (name == "other scope") != strings.Contains(challenge, "insufficient_scope") {
			t.Fatal(name, challenge)
		}
	}
	if w.file("calls") != before {
		t.Fatal("a refused request reached a service")
	}
	if strings.Contains(w.log.String(), goodToken) {
		t.Fatal("a token was logged")
	}
}

// GoreeCloud Identity states the sign-in methods in the token, not in its answer.
func TestHTTPReadsMethodsInConfirmedToken(t *testing.T) {
	now := time.Now().Unix()
	part := func(v map[string]any) string {
		data, _ := json.Marshal(v)
		return base64.RawURLEncoding.EncodeToString(data)
	}
	for name, c := range map[string]struct {
		head, claims, answer map[string]any
		status               int
	}{
		"second factor":            {status: 200},
		"password only":            {claims: map[string]any{"amr": []string{"pwd"}}, status: 401},
		"no methods":               {claims: map[string]any{"amr": nil}, status: 401},
		"methods as text":          {claims: map[string]any{"amr": "mfa"}, status: 401},
		"another type":             {head: map[string]any{"typ": "JWT"}, status: 401},
		"unsigned":                 {head: map[string]any{"alg": "none"}, status: 401},
		"another person":           {claims: map[string]any{"sub": "other"}, status: 401},
		"another issuer":           {claims: map[string]any{"iss": "https://other.example/"}, status: 401},
		"another client":           {claims: map[string]any{"client_id": "other"}, status: 401},
		"another time":             {claims: map[string]any{"iat": now - 1}, status: 401},
		"the answer says password": {answer: map[string]any{"amr": []string{"pwd"}}, status: 401},
		"the answer says nothing":  {answer: map[string]any{"amr": []string{}}, status: 401},
		"not confirmed":            {answer: map[string]any{"active": false}, status: 401},
	} {
		for _, entrance := range []string{"shared-secret", "app-key"} {
			t.Run(entrance+"/"+name, func(t *testing.T) {
				client, audience, scope := "mesh-client", "mesh-client", "mesh.read"
				var w *web
				if entrance == "app-key" {
					w, _ = appWebWithMFA(t, true)
					client, audience, scope = "aimesh-android", "aimesh-api", "aimesh.tools.read"
				} else {
					w = newWeb(t)
				}
				head := map[string]any{"typ": "at+jwt", "alg": "RS256"}
				claims := map[string]any{"iss": w.idp.URL + "/o/mesh/", "sub": "owner", "client_id": client, "iat": now, "exp": now + 300, "amr": []string{"mfa"}}
				answer := map[string]any{"active": true, "iss": claims["iss"], "sub": "owner", "aud": audience, "client_id": client,
					"scope": scope, "iat": now, "exp": now + 300}
				for _, change := range []struct{ to, from map[string]any }{{head, c.head}, {claims, c.claims}, {answer, c.answer}} {
					for k, v := range change.from {
						change.to[k] = v
					}
				}
				w.idp.set(nil, func(rw http.ResponseWriter, _ *http.Request) {
					rw.Header().Set("Content-Type", "application/json")
					json.NewEncoder(rw).Encode(answer)
				})
				token := part(head) + "." + part(claims) + ".c2lnbmF0dXJl"
				got := w.post(rpc("tools/list", good), func(r *http.Request) { r.Header.Set("Authorization", "Bearer "+token) })
				if got.Code != c.status {
					t.Fatalf("got %d, want %d", got.Code, c.status)
				}
			})
		}
	}
}

func TestHTTPFailsClosedWithoutSignInService(t *testing.T) {
	w0 := newWeb(t)
	live := func(w http.ResponseWriter, status int, kind string) {
		now := time.Now().Unix()
		w.Header().Set("Content-Type", kind)
		w.WriteHeader(status)
		fmt.Fprintf(w, `{"active":true,"iss":"%s","sub":"owner","aud":"mesh-client","client_id":"mesh-client","scope":"mesh.read","iat":%d,"exp":%d,"amr":["mfa"]}`,
			w0.site.signIn.config.Issuer, now, now+600)
	}
	w0.idp.set(nil, func(w http.ResponseWriter, _ *http.Request) { live(w, 200, "application/json") })
	if out := w0.post(rpc("tools/list", good)); out.Code != 200 {
		t.Fatal("the test answer itself must be acceptable", out.Code)
	}
	for name, raw := range map[string]http.HandlerFunc{
		"error": func(w http.ResponseWriter, _ *http.Request) { live(w, 500, "application/json") },
		"html":  func(w http.ResponseWriter, _ *http.Request) { live(w, 200, "text/html") },
		"redirect": func(w http.ResponseWriter, r *http.Request) {
			if r.URL.Path == "/elsewhere" {
				live(w, 200, "application/json")
				return
			}
			http.Redirect(w, r, "/elsewhere", http.StatusTemporaryRedirect)
		},
		"too large": func(w http.ResponseWriter, _ *http.Request) {
			w.Header().Set("Content-Type", "application/json")
			fmt.Fprintf(w, `{"a":"%s"}`, strings.Repeat("x", maxAnswer))
		},
	} {
		w0.idp.set(nil, raw)
		if out := w0.post(rpc("tools/list", good)); out.Code != 503 {
			t.Fatal(name, out.Code)
		}
	}
	w0.idp.Close()
	if out := w0.post(rpc("tools/list", good)); out.Code != 503 {
		t.Fatal("unreachable", out.Code)
	}
}

// Signing out must take effect on the next request.
func TestHTTPRevocation(t *testing.T) {
	w := newWeb(t)
	if out := w.post(rpc("tools/list", good)); out.Code != 200 {
		t.Fatal(out.Code)
	}
	w.idp.set(func(a map[string]any) { a["active"] = false }, nil)
	if out := w.post(rpc("tools/list", good)); out.Code != 401 {
		t.Fatal(out.Code)
	}
}

func TestHTTPFloodCannotLockOwnerOut(t *testing.T) {
	w := newWeb(t)
	now := time.Now()
	w.site.signIn.now = func() time.Time { return now }
	if out := w.post(rpc("tools/list", good)); out.Code != 200 {
		t.Fatal(out.Code)
	}
	limited := 0
	for i := range 3 * missBurst {
		out := w.post(rpc("tools/list", good), set("Authorization", fmt.Sprintf("Bearer bad.%d", i)))
		if out.Code == 429 {
			limited++
		}
	}
	if limited != 2*missBurst || w.idp.count() != 1+missBurst {
		t.Fatal(limited, w.idp.count())
	}
	if out := w.post(rpc("tools/list", good)); out.Code != 200 {
		t.Fatal("the owner was locked out", out.Code)
	}
	if n := strings.Count(w.log.String(), `"refused"`); n > 5 {
		t.Fatal("the log was flooded", n)
	}
	now = now.Add(time.Second)
	if out := w.post(rpc("tools/list", good), set("Authorization", "Bearer bad.x")); out.Code != 401 {
		t.Fatal("the limit did not recover", out.Code)
	}
}

func TestHTTPMalformedTokensStayLocal(t *testing.T) {
	w := newWeb(t)
	for _, v := range []string{"Bearer " + strings.Repeat("x", maxToken+1), "Bearer a b", "Bearer ", "Basic x", "Bearer x&token=" + goodToken} {
		if out := w.post(rpc("tools/list", good), set("Authorization", v)); out.Code != 401 {
			t.Fatal(out.Code)
		}
	}
	if w.idp.count() != 0 {
		t.Fatal("a malformed token reached the sign-in service")
	}
}

func TestHTTPRequestRules(t *testing.T) {
	w := newWeb(t)
	list, call := rpc("tools/list", good), rpc("tools/call", good+`,"name":"find","arguments":{"q":"notes"}`)
	old := strings.Replace(list, "2026-07-28", "2025-11-25", 1)
	for i, c := range []struct {
		body string
		edit func(*http.Request)
		code int
		want string
	}{
		{list, func(r *http.Request) { r.Host = "other.example" }, 421, ""},
		{list, func(r *http.Request) { r.Host = "MESH.example" }, 200, ""},
		{list, func(r *http.Request) { r.URL.Path = "/mcp/" }, 404, ""},
		{list, func(r *http.Request) { r.URL.Path = "/" }, 404, ""},
		{list, func(r *http.Request) { r.Method = "GET" }, 405, ""},
		{list, func(r *http.Request) { r.Method = "DELETE" }, 405, ""},
		{list, func(r *http.Request) { r.Method = "GET"; r.Header.Del("Authorization") }, 401, ""},
		{list, set("Origin", "https://evil.example"), 403, ""},
		{list, set("Origin", "null"), 403, ""},
		{list, set("Authorization", "Basic x"), 401, ""},
		{list, set("Authorization", "Bearer a b"), 401, ""},
		{list, func(r *http.Request) { r.Header.Add("Authorization", "Bearer other") }, 401, ""},
		{list, set("Authorization", "Bearer "+strings.Repeat("x", maxToken+1)), 401, ""},
		{list, set("Content-Type", "text/plain"), 415, ""},
		{strings.Repeat(" ", maxFrame) + list, nil, 413, ""},
		{list, del("MCP-Protocol-Version"), 400, "-32020"},
		{list, set("MCP-Protocol-Version", "2025-11-25"), 400, "-32020"},
		{list, del("Mcp-Method"), 400, "-32020"},
		{list, set("Mcp-Method", "tools/call"), 400, "-32020"},
		{call, del("Mcp-Name"), 400, "-32020"},
		{call, set("Mcp-Name", "read"), 400, "-32020"},
		{call, set("Mcp-Name", "=?base64?"+base64.StdEncoding.EncodeToString([]byte("find"))+"?="), 200, "notes.list_notes"},
		{call, set("Mcp-Name", "=?base64?!?="), 400, "-32020"},
		{call, func(r *http.Request) { r.Header.Add("Mcp-Name", "read") }, 400, "-32020"},
		{old, set("MCP-Protocol-Version", "2025-11-25"), 400, "-32022"},
		{`{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}}`, del("MCP-Protocol-Version"), 400, `"supported":["2026-07-28"]`},
		{rpc("prompts/list", good), nil, 404, "-32601"},
		{rpc("tools/call", good+`,"name":"act","arguments":{}`), nil, 400, "-32602"},
		{`{"jsonrpc":"2.0","method":"notifications/x"}`, nil, 202, ""},
		{`[` + list + `]`, nil, 400, "-32600"},
		{`{`, nil, 400, "-32700"},
	} {
		w.site.signIn.miss = missBurst
		edits := []func(*http.Request){}
		if c.edit != nil {
			edits = append(edits, c.edit)
		}
		if out := w.post(c.body, edits...); out.Code != c.code || !strings.Contains(out.Body.String(), c.want) {
			t.Fatal(i, out.Code, out.Body)
		}
	}
}

func TestHTTPDisconnectStopsRead(t *testing.T) {
	w := newWeb(t)
	w.want("find", `{"q":"notes"}`, true)
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan struct{})
	go func() {
		defer close(done)
		w.post(rpc("tools/call", good+`,"name":"read","arguments":{"id":"notes.wait"}`), func(r *http.Request) { *r = *r.WithContext(ctx) })
	}()
	for range 200 {
		if strings.Contains(w.file("calls"), `"wait"`) {
			break
		}
		time.Sleep(20 * time.Millisecond)
	}
	cancel()
	<-done
	for range 200 {
		if strings.Contains(w.file("calls"), "notifications/cancelled") {
			return
		}
		time.Sleep(20 * time.Millisecond)
	}
	t.Fatal("the service was not told")
}

func TestHTTPSocket(t *testing.T) {
	w := newWeb(t)
	dir, err := os.MkdirTemp("", "mesh") // a short path; socket names are limited
	if err != nil {
		t.Fatal(err)
	}
	defer os.RemoveAll(dir)
	path := filepath.Join(dir, "s")
	l, err := listen("unix:" + path)
	if err != nil {
		t.Fatal(err)
	}
	info, _ := os.Stat(path)
	if info.Mode().Perm() != 0o600 {
		t.Fatal(info.Mode())
	}
	if _, err := listen("unix:" + path); err == nil {
		t.Fatal("a second Gateway took a live socket")
	}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error)
	go func() { done <- w.site.serve(ctx, l) }()
	client := &http.Client{Transport: &http.Transport{DialContext: func(context.Context, string, string) (net.Conn, error) { return net.Dial("unix", path) }}}
	r, err := client.Get("http://mesh.example" + wellKnown)
	if err != nil || r.StatusCode != 200 {
		t.Fatal(err)
	}
	r.Body.Close()
	client.CloseIdleConnections()
	cancel()
	if err := <-done; err != nil {
		t.Fatal(err)
	}
	dead, _ := net.ListenUnix("unix", &net.UnixAddr{Name: path})
	dead.SetUnlinkOnClose(false)
	dead.Close()
	l, err = listen("unix:" + path)
	if err != nil {
		t.Fatal("a dead socket was not replaced", err)
	}
	l.Close()
	os.WriteFile(path, nil, 0o600)
	if _, err := listen("unix:" + path); err == nil {
		t.Fatal("a file was replaced")
	}
}

func TestHTTPConfigFailsClosed(t *testing.T) {
	p := newIDP(t)
	good := p.config(t)
	if _, err := newSignIn(good, nil); err != nil {
		t.Fatal(err)
	}
	for name, change := range map[string]func(*HTTP){
		"public address": func(h *HTTP) { h.Listen = "0.0.0.0:80" }, "relative socket": func(h *HTTP) { h.Listen = "unix:x" }, "no address": func(h *HTTP) { h.Listen = "" },
		"plain resource": func(h *HTTP) { h.Resource = "http://mesh.example/mcp" }, "no path": func(h *HTTP) { h.Resource = "https://mesh.example/" },
		"query": func(h *HTTP) { h.Resource += "?a=b" }, "reserved": func(h *HTTP) { h.Resource = "https://mesh.example" + wellKnown },
		"plain issuer": func(h *HTTP) { h.Issuer = "http://x/" }, "other host": func(h *HTTP) { h.Introspection = "https://other.example/" },
		"no client": func(h *HTTP) { h.ClientID = "" }, "no person": func(h *HTTP) { h.Subject = "" }, "two scopes": func(h *HTTP) { h.Scope = "a b" },
		"no MFA choice": func(h *HTTP) { h.RequireMFA = nil }, "no secret": func(h *HTTP) { h.SecretFile += "x" },
	} {
		h := good
		change(&h)
		if _, err := newSignIn(h, nil); err == nil {
			t.Fatal("accepted:", name)
		}
	}
	os.Chmod(good.SecretFile, 0o640)
	if _, err := newSignIn(good, nil); err == nil {
		t.Fatal("a secret that others can read was accepted")
	}
}
