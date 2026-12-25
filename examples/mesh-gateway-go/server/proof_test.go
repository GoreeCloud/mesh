// SPDX-License-Identifier: Apache-2.0
package server

import (
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// remember turns on a 14-day limit and returns the function that sets what the
// sign-in service says about the next requests. A nil method is left out.
func remember(t *testing.T, w *web) (string, func(signedIn any, amr any)) {
	path := filepath.Join(filepath.Dir(w.site.signIn.config.SecretFile), "sign-ins.json")
	os.Chmod(filepath.Dir(path), 0o700)
	w.site.signIn.config.MFADays, w.site.signIn.config.MFAFile = 14, path
	restart(t, w)
	return path, func(signedIn, amr any) {
		w.idp.set(func(a map[string]any) {
			a["auth_time"], a["amr"] = signedIn, amr
			for _, k := range []string{"auth_time", "amr"} {
				if a[k] == nil {
					delete(a, k)
				}
			}
		}, nil)
	}
}

func restart(t *testing.T, w *web) {
	t.Helper()
	if err := w.site.signIn.config.check(); err != nil {
		t.Fatal(err)
	}
	p, err := newProofs(w.site.signIn.config)
	if err != nil {
		t.Fatal(err)
	}
	w.site.signIn.proofs = p
}

func TestSecondFactorIsRememberedAfterTheSessionEnds(t *testing.T) {
	w := newWeb(t)
	path, says := remember(t, w)
	both, only := []string{"pwd", "mfa"}, []string{"pwd"}
	day := int64(86400)
	now := time.Now().Unix()
	code := func(name string, want int) {
		t.Helper()
		if out := w.post(rpc("tools/list", good)); out.Code != want {
			t.Fatal(name, out.Code, out.Body)
		}
	}

	says(now-day, nil)
	code("a sign-in never seen with a second factor", http.StatusUnauthorized)
	says(now-day, both)
	code("with a second factor", http.StatusOK)
	says(now-day, nil)
	code("the session ended", http.StatusOK)
	restart(t, w)
	code("the session ended and the Gateway restarted", http.StatusOK)
	says(now-day, only)
	code("the service says that no second factor was used", http.StatusUnauthorized)
	says(now-day, []string{})
	code("the service names no method", http.StatusUnauthorized)
	says(now-day+1, nil)
	code("another sign-in", http.StatusUnauthorized)
	says(nil, nil)
	code("no sign-in time", http.StatusUnauthorized)

	// The limit holds with and without the second factor, and is never extended.
	says(now-14*day+60, both)
	code("just inside the limit", http.StatusOK)
	real := w.site.signIn.now
	w.site.signIn.now = func() time.Time { return real().Add(2 * time.Minute) }
	code("past the limit with a second factor", http.StatusUnauthorized)
	says(now-14*day+60, nil)
	code("past the limit", http.StatusUnauthorized)
	w.site.signIn.now = real
	w.site.signIn.miss, w.site.signIn.asked = missBurst, real() // the clock went back only in this test
	says(now+3600, both)
	code("a sign-in in the future", http.StatusUnauthorized)
	says(nil, both)
	code("a second factor without a sign-in time", http.StatusUnauthorized)

	info, err := os.Stat(path)
	if err != nil || info.Mode().Perm() != 0o600 {
		t.Fatal(info, err)
	}
	data, _ := os.ReadFile(path)
	if strings.Contains(string(data), goodToken) || strings.Contains(string(data), "owner\n") {
		t.Fatal("the record holds more than times")
	}

	// Without the setting nothing is remembered, as before.
	w.site.signIn.config.MFADays, w.site.signIn.config.MFAFile = 0, ""
	restart(t, w)
	says(now-day, both)
	code("not remembering, with a second factor", http.StatusOK)
	says(now-day, nil)
	code("not remembering", http.StatusUnauthorized)
}

func TestSecondFactorRecordFailsClosed(t *testing.T) {
	w := newWeb(t)
	path, says := remember(t, w)
	at := time.Now().Unix() - 60
	says(at, []string{"mfa"})
	if out := w.post(rpc("tools/list", good)); out.Code != http.StatusOK {
		t.Fatal(out.Code)
	}
	kept, _ := os.ReadFile(path)
	says(at, nil)

	refused := func(name string) {
		t.Helper()
		restart(t, w)
		if out := w.post(rpc("tools/list", good)); out.Code != http.StatusUnauthorized {
			t.Fatal(name, out.Code)
		}
	}
	os.WriteFile(path, []byte("{"), 0o600)
	refused("damaged")
	os.WriteFile(path, append(kept, make([]byte, maxProof)...), 0o600)
	refused("too large")
	os.WriteFile(path, kept, 0o600)
	c := &w.site.signIn.config
	client := c.ClientID
	c.ClientID = "other"
	if p, err := newProofs(*c); err != nil || p.has(at) {
		t.Fatal("a record of another client was used", err)
	}
	c.ClientID = client
	restart(t, w)
	if out := w.post(rpc("tools/list", good)); out.Code != http.StatusOK {
		t.Fatal("the intact record must be accepted", out.Code)
	}

	os.Chmod(path, 0o640)
	if _, err := newProofs(*c); err == nil {
		t.Fatal("a record that others can read was used")
	}
	os.Remove(path)
	os.Symlink(c.SecretFile, path)
	if _, err := newProofs(*c); err == nil {
		t.Fatal("a link was followed")
	}
	os.Remove(path)
	os.Chmod(filepath.Dir(path), 0o755)
	if _, err := newProofs(*c); err == nil {
		t.Fatal("an open folder was used")
	}
	os.Chmod(filepath.Dir(path), 0o700)
}

// A second factor that was just shown counts even when it cannot be saved.
func TestSecondFactorRecordCannotBeSaved(t *testing.T) {
	w := newWeb(t)
	path, says := remember(t, w)
	w.site.signIn.proofs.path = filepath.Join(filepath.Dir(path), "missing", "sign-ins.json")
	says(time.Now().Unix()-60, []string{"mfa"})
	for range 3 {
		if out := w.post(rpc("tools/list", good)); out.Code != http.StatusOK {
			t.Fatal(out.Code)
		}
	}
	if n := strings.Count(w.log.String(), "second factor not saved"); n != 1 {
		t.Fatal("reported", n, "times")
	}
}

func TestSecondFactorRecordStaysSmall(t *testing.T) {
	w := newWeb(t)
	remember(t, w)
	p, now := w.site.signIn.proofs, time.Now()
	for i := range int64(40) {
		if err := p.add(now.Unix()-1000+i, now); err != nil {
			t.Fatal(err)
		}
	}
	if len(p.known) != maxProofs || !p.has(now.Unix()-1000+39) || p.has(now.Unix()-1000) {
		t.Fatal(p.known)
	}
	p.add(now.Unix(), now.Add(20*24*time.Hour))
	if len(p.known) != 1 {
		t.Fatal("old sign-ins were kept", p.known)
	}
}

func TestSecondFactorSettings(t *testing.T) {
	p := newIDP(t)
	off := false
	for name, change := range map[string]func(*HTTP){
		"no file": func(h *HTTP) { h.MFAFile = "" }, "no days": func(h *HTTP) { h.MFADays = 0 }, "too many days": func(h *HTTP) { h.MFADays = maxMFADays + 1 },
		"negative": func(h *HTTP) { h.MFADays = -1 }, "relative file": func(h *HTTP) { h.MFAFile = "x" }, "no second factor needed": func(h *HTTP) { h.RequireMFA = &off },
	} {
		h := p.config(t)
		os.Chmod(filepath.Dir(h.SecretFile), 0o700)
		h.MFADays, h.MFAFile = 14, filepath.Join(filepath.Dir(h.SecretFile), "sign-ins.json")
		if _, err := newSignIn(h, nil); err != nil {
			t.Fatal(err)
		}
		change(&h)
		if _, err := newSignIn(h, nil); err == nil {
			t.Fatal("accepted:", name)
		}
	}
}
