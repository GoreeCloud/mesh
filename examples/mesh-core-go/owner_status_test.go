// SPDX-License-Identifier: Apache-2.0
package registry

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func ownerBody(state string, at time.Time) string {
	return `{"schema_version":"wardveil.status.v1","state":"` + state +
		`","observed_at":"` + at.UTC().Format("2006-01-02T15:04:05.000Z") + `"}` + "\n"
}

func ownerExecutor(t *testing.T, fetch OwnerFetch) (*CatalogPublication, *Executor, string) {
	t.Helper()
	_, dir, root := workerFixture(t)
	p := publication(t, descriptor("alpha", OwnerStatus), descriptor("alpha", WorkerStatus))
	e, err := NewOwnerStatusExecutor(p, execAllow, execAllow, fetch, dir, root, 2, 2*time.Second)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { drained(t, e) })
	return p, e, root
}

func launches(t *testing.T, root string) string {
	t.Helper()
	out, err := exec.Command("python3", "-I", "-B", "-c",
		"import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute('SELECT COUNT(*) FROM starts').fetchone()[0])",
		filepath.Join(root, "alpha", "worker.sqlite3")).Output()
	if err != nil {
		t.Fatal(err)
	}
	return strings.TrimSpace(string(out))
}

func readOwner(e *Executor) Outcome { return e.Execute(context.Background(), "alpha", OwnerStatus) }

func TestOwnerStatusProjection(t *testing.T) {
	code, body := 200, ""
	_, e, root := ownerExecutor(t, func(context.Context, Descriptor) (int, []byte, error) { return code, []byte(body), nil })
	for _, tc := range []struct {
		code int
		body string
		want Outcome
	}{
		{200, ownerBody("ok", time.Now()), Outcome{Code: "ok", State: "ready"}},
		{503, ownerBody("degraded", time.Now()), Outcome{Code: "ok", State: "degraded"}},
		{200, ownerBody("degraded", time.Now()), Outcome{Code: "unavailable"}},
		{200, ownerBody("ok", time.Now().Add(-time.Minute)), Outcome{Code: "unavailable"}},
	} {
		code, body = tc.code, tc.body
		if got := readOwner(e); got != tc.want {
			t.Fatal(got, tc)
		}
	}
	if got := launches(t, root); got != "4" {
		t.Fatal("unexpected launches", got)
	}
	// Another published capability never reaches the owner or a worker.
	if got := e.Execute(context.Background(), "alpha", WorkerStatus); got != (Outcome{Code: "unavailable"}) || launches(t, root) != "4" {
		t.Fatal(got)
	}
}

func TestOwnerFailureStartsNoWorker(t *testing.T) {
	var code int
	var body []byte
	var err error
	_, e, root := ownerExecutor(t, func(context.Context, Descriptor) (int, []byte, error) { return code, body, err })
	good := []byte(ownerBody("ok", time.Now()))
	for _, tc := range []struct {
		code int
		body []byte
		err  error
	}{{200, good, errors.New("private owner detail")}, {401, good, nil}, {0, good, nil}, {200, nil, nil}, {200, make([]byte, maxOwnerBody+1), nil}} {
		code, body, err = tc.code, tc.body, tc.err
		if got := readOwner(e); got != (Outcome{Code: "unavailable"}) {
			t.Fatal(got)
		}
	}
	if got := launches(t, root); got != "0" {
		t.Fatal("owner failure charged a launch", got)
	}
}

func TestOwnerFetchFollowsPoliciesAndWithdrawal(t *testing.T) {
	_, dir, root := workerFixture(t)
	p := publication(t, descriptor("alpha", OwnerStatus))
	var fetched atomic.Int32
	entered := make(chan struct{})
	fetch := func(ctx context.Context, _ Descriptor) (int, []byte, error) {
		fetched.Add(1)
		close(entered)
		<-ctx.Done()
		return 200, []byte(ownerBody("ok", time.Now())), nil
	}
	deny := func(context.Context, Descriptor) (bool, error) { return false, nil }
	e, err := NewOwnerStatusExecutor(p, execAllow, deny, fetch, dir, root, 1, time.Second)
	if err != nil {
		t.Fatal(err)
	}
	if got := readOwner(e); got != (Outcome{Code: "unavailable"}) || fetched.Load() != 0 {
		t.Fatal("fetched despite denial", got)
	}
	e, err = NewOwnerStatusExecutor(p, execAllow, execAllow, fetch, dir, root, 1, 2*time.Second)
	if err != nil {
		t.Fatal(err)
	}
	done := make(chan Outcome, 1)
	go func() { done <- readOwner(e) }()
	await(t, entered, "fetch never started")
	publish(t, p)
	if got := outcome(t, done); got != (Outcome{Code: "unavailable"}) {
		t.Fatal(got)
	}
	drained(t, e)
	if launches(t, root) != "0" {
		t.Fatal("withdrawn fetch started a worker")
	}
	for _, bad := range []struct {
		p *CatalogPublication
		f OwnerFetch
	}{{nil, fetch}, {p, nil}} {
		if e, err := NewOwnerStatusExecutor(bad.p, execAllow, execAllow, bad.f, dir, root, 1, time.Second); e != nil || !errors.Is(err, ErrInvalidExecutor) {
			t.Fatal("invalid configuration accepted")
		}
	}
}

func TestReportIsBounded(t *testing.T) {
	var r report
	if _, err := r.Write([]byte(degradedMarker)); err != nil {
		t.Fatal(err)
	}
	if _, err := r.Write([]byte("x")); err == nil || string(r) != degradedMarker {
		t.Fatal("report grew")
	}
}

// loopbackFetch is test-only: one fixed loopback URL and bearer credential.
func loopbackFetch(url string, token *atomic.Pointer[string]) OwnerFetch {
	client := &http.Client{
		Transport:     &http.Transport{Proxy: nil, DisableKeepAlives: true, DisableCompression: true},
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
	return func(ctx context.Context, _ Descriptor) (int, []byte, error) {
		req, err := http.NewRequestWithContext(ctx, http.MethodGet, url+"/v1/status", nil)
		if err != nil {
			return 0, nil, err
		}
		req.Header.Set("Authorization", "Bearer "+*token.Load())
		res, err := client.Do(req)
		if err != nil {
			return 0, nil, err
		}
		defer res.Body.Close()
		if res.Header.Get("Content-Type") != "application/json; charset=utf-8" {
			return 0, nil, errors.New("unexpected content type")
		}
		body, err := io.ReadAll(io.LimitReader(res.Body, maxOwnerBody+1))
		return res.StatusCode, body, err
	}
}

func TestOwnerStatusOverLoopback(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		if r.Header.Get("Authorization") != "Bearer fixture" {
			w.WriteHeader(http.StatusForbidden)
			return
		}
		w.WriteHeader(http.StatusServiceUnavailable)
		_, _ = io.WriteString(w, ownerBody("degraded", time.Now()))
	}))
	defer srv.Close()
	var token atomic.Pointer[string]
	good, bad := "fixture", "other"
	token.Store(&good)
	_, e, root := ownerExecutor(t, loopbackFetch(srv.URL, &token))
	if got := readOwner(e); got != (Outcome{Code: "ok", State: "degraded"}) {
		t.Fatal(got)
	}
	token.Store(&bad)
	if got := readOwner(e); got != (Outcome{Code: "unavailable"}) || launches(t, root) != "1" {
		t.Fatal(got)
	}
}

// TestOwnerStatusFromWardveil uses the reviewed Wardveil binary when CI gives
// its path. It is a disposable loopback process with random credentials.
func TestOwnerStatusFromWardveil(t *testing.T) {
	binary := os.Getenv("MESH_WARDVEIL_BINARY")
	if binary == "" {
		t.Skip("no reviewed Wardveil binary")
	}
	secret := func() string {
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
	status, read := secret(), secret()
	data := t.TempDir()
	start := func() *exec.Cmd {
		cmd := exec.Command(binary)
		cmd.Dir = data
		cmd.Env = []string{"WARDVEIL_LISTEN=" + addr, "WARDVEIL_DATA_DIR=" + filepath.Join(data, "journal"),
			"WARDVEIL_INGEST_TOKEN=" + secret(), "WARDVEIL_READ_TOKEN=" + read, "WARDVEIL_STATUS_TOKEN=" + status}
		if err := cmd.Start(); err != nil {
			t.Fatal(err)
		}
		return cmd
	}
	cmd := start()
	stop := func() { _ = cmd.Process.Kill(); _ = cmd.Wait() }
	defer func() { stop() }()
	var token atomic.Pointer[string]
	token.Store(&status)
	fetch := loopbackFetch("http://"+addr, &token)
	listening := func() {
		t.Helper()
		for deadline := time.Now().Add(10 * time.Second); ; time.Sleep(50 * time.Millisecond) {
			if code, _, err := fetch(context.Background(), Descriptor{}); err == nil && code == 200 {
				return
			}
			if time.Now().After(deadline) {
				t.Fatal("Wardveil did not start")
			}
		}
	}
	listening()
	p, e, root := ownerExecutor(t, fetch)
	if got := readOwner(e); got != (Outcome{Code: "ok", State: "ready"}) {
		t.Fatal("actual owner status", got)
	}
	// Wardveil itself refuses a valid credential of another scope.
	token.Store(&read)
	if got := readOwner(e); got != (Outcome{Code: "unavailable"}) {
		t.Fatal("wrong scope accepted", got)
	}
	token.Store(&status)
	publish(t, p)
	if got := readOwner(e); got != (Outcome{Code: "unavailable"}) {
		t.Fatal("withdrawn capability served", got)
	}
	publish(t, p, descriptor("alpha", OwnerStatus))
	stop()
	if got := readOwner(e); got != (Outcome{Code: "unavailable"}) || launches(t, root) != "1" {
		t.Fatal("stopped owner", got)
	}
	cmd = start()
	listening()
	if got := readOwner(e); got != (Outcome{Code: "ok", State: "ready"}) {
		t.Fatal("restarted owner", got)
	}
}
