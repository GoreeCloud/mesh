// SPDX-License-Identifier: Apache-2.0
package server

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

// newActRig permits write_note by grant and delete_note by phone. An edit runs before the Gateway starts, because its workers read the same map.
func newActRig(t *testing.T, mode, clientKind string, edits ...func(map[string]Change)) *rig {
	r := &rig{t: t, dir: t.TempDir(), log: &log{}}
	r.mode(mode)
	all := pins()
	s := service(t, "notes", r.dir, pins("write_note", "delete_note"))
	s.Changes = map[string]Change{"write_note": {all["write_note"], byGrant}, "delete_note": {all["delete_note"], byPhone}}
	for _, edit := range edits {
		edit(s.Changes)
	}
	dir, err := filepath.EvalSymlinks(r.dir)
	if err != nil {
		t.Fatal(err)
	}
	r.grant(clientKind, nil)
	r.g = New(Config{Services: []Service{s}, Grants: filepath.Join(dir, "grants.json")}, r.log)
	t.Cleanup(r.g.Close)
	return r
}

func (r *rig) grant(kind string, change func(map[string]any)) {
	g := map[string]any{"id": "notes-1", "client": kind, "tools": []string{"notes.write_note", "notes.delete_note"},
		"where": map[string]any{"path": []any{"Work/", "one.md"}}, "per_hour": 50,
		"from": time.Now().Add(-time.Hour).UTC().Format(time.RFC3339), "until": time.Now().Add(time.Hour).UTC().Format(time.RFC3339)}
	if change != nil {
		change(g)
	}
	data, _ := json.Marshal(map[string]any{"grants": []any{g}})
	os.WriteFile(filepath.Join(r.dir, "grants.json"), data, 0o600)
}

// writes counts the changes that reached the service.
func (r *rig) writes() int { return strings.Count(r.file("calls"), `"name":"write_note"`) }

const write = `{"id":"notes.write_note","args":{"path":"Work/a.md","text":"private words"}}`

func TestActWithGrant(t *testing.T) {
	r := newActRig(t, "ok", "local")
	r.want("find", `{"q":"write a note"}`, true, "notes.write_note(path!, draft, text) [act]")
	if got := r.want("find", `{"q":"delete a note"}`, true); strings.Contains(got, "delete_note") {
		t.Fatal("a held change is offered", got)
	}
	r.want("act", write, true, "written")
	if r.writes() != 1 {
		t.Fatal("the change did not happen once")
	}
	l := r.log.String()
	if !strings.Contains(l, `"event":"act"`) || !strings.Contains(l, `"grant":"notes-1"`) || strings.Contains(l, "Work/") || strings.Contains(l, "private") {
		t.Fatal(l)
	}
	r.want("read", `{"id":"notes.write_note"}`, false, "Use act")
	r.want("act", `{"id":"notes.list_notes"}`, false, "Use read", "Nothing was changed")
}

func TestActRefusals(t *testing.T) {
	r := newActRig(t, "ok", "local")
	r.want("find", `{"q":"notes"}`, true)
	for _, c := range []struct{ args, want string }{
		{`{"id":"notes.delete_note","args":{"path":"Work/a.md"}}`, "approval on their phone"},
		{`{"id":"notes.secret_note"}`, "Unknown capability"},
		{`{"id":"other.write_note"}`, "Unknown capability"},
		{`{"id":"notes.write_note"}`, "No current grant"},
		{`{"id":"notes.write_note","args":{"path":3}}`, "No current grant"},
		{`{"id":"notes.write_note","args":{"path":"Work"}}`, "No current grant"},
		{`{"id":"notes.write_note","args":{"path":"Work/"}}`, "No current grant"},
		{`{"id":"notes.write_note","args":{"path":"work/a.md"}}`, "No current grant"},
		{`{"id":"notes.write_note","args":{"path":"Workshop/a.md"}}`, "No current grant"},
		{`{"id":"notes.write_note","args":{"path":"Work/../secret.md"}}`, "No current grant"},
		{`{"id":"notes.write_note","args":{"path":"Work//a.md"}}`, "No current grant"},
		{`{"id":"notes.write_note","args":{"path":"Work/%2e%2e/a.md"}}`, "No current grant"},
		{`{"id":"notes.write_note","args":{"Path":"Work/a.md"}}`, "No current grant"},
		{`{"id":"notes.write_note","args":{"path":"Work/a.md","path":"secret.md"}}`, "No current grant"},
		{`{"id":"notes.write_note","args":[]}`, "args as an object"},
		{`{"id":"notes.write_note","args":{},"key":"` + strings.Repeat("k", 129) + `"}`, "act needs id"},
		{`{"id":"notes.write_note","approve":true}`, "act needs id"},
	} {
		r.want("act", c.args, false, c.want, "Nothing was changed")
	}
	if r.writes() != 0 || strings.Contains(r.file("calls"), `"name":"delete_note"`) {
		t.Fatal("a refused change reached the service")
	}
	if strings.Contains(r.log.String(), "secret") {
		t.Fatal("the log holds what was asked")
	}
}

// What the grant was checked against must be what the service receives.
func TestActSendsWhatItChecked(t *testing.T) {
	r := newActRig(t, "ok", "local")
	r.want("act", `{"id":"notes.write_note","args":{"path":"secret.md","path":"one.md","n":12345678901234567890}}`, true, "written")
	calls := r.file("calls")
	if strings.Contains(calls, "secret.md") || !strings.Contains(calls, "12345678901234567890") {
		t.Fatal(calls)
	}
}

func TestGrantsAreReadEachTime(t *testing.T) {
	r := newActRig(t, "ok", "local")
	n := 0
	try := func(ok bool, want string) {
		t.Helper()
		n++
		r.want("act", `{"id":"notes.write_note","args":{"path":"one.md"},"key":"`+strings.Repeat("k", n)+`"}`, ok, want)
	}
	stamp := func(d time.Duration) string { return time.Now().Add(d).UTC().Format(time.RFC3339) }
	try(true, "written")
	path := filepath.Join(r.dir, "grants.json")
	for name, change := range map[string]func(map[string]any){
		"expired":      func(g map[string]any) { g["until"] = stamp(-time.Second) },
		"not yet":      func(g map[string]any) { g["from"] = stamp(time.Minute) },
		"other client": func(g map[string]any) { g["client"] = "web" },
		"other tool":   func(g map[string]any) { g["tools"] = []string{"notes.other"} },
		"other value":  func(g map[string]any) { g["where"].(map[string]any)["draft"] = []any{true} },
	} {
		r.grant("local", change)
		t.Log(name)
		try(false, "No current grant")
	}
	for name, change := range map[string]func(map[string]any){
		"no end":        func(g map[string]any) { delete(g, "until") },
		"no start":      func(g map[string]any) { delete(g, "from") },
		"too long":      func(g map[string]any) { g["until"] = stamp(40 * 24 * time.Hour) },
		"no place":      func(g map[string]any) { delete(g, "where") },
		"empty place":   func(g map[string]any) { g["where"] = map[string]any{"path": []any{}} },
		"no limit":      func(g map[string]any) { delete(g, "per_hour") },
		"unknown field": func(g map[string]any) { g["always"] = true },
		"any client":    func(g map[string]any) { g["client"] = "any" },
	} {
		r.grant("local", change)
		t.Log(name)
		try(false, "grants cannot be used")
	}
	r.grant("local", nil)
	os.Chmod(path, 0o666)
	try(false, "grants cannot be used")
	os.Remove(path)
	try(false, "grants cannot be used")
	if r.writes() != 1 {
		t.Fatal("a change without a grant reached the service")
	}
	r.grant("local", nil)
	os.Chmod(path, 0o600)
	try(true, "written")
}

func TestActHappensOnce(t *testing.T) {
	r := newActRig(t, "ok", "local")
	r.want("act", write, true, "written")
	r.want("act", write, true, "written", "not done again")
	keyed := func(path, key string) string {
		return `{"id":"notes.write_note","args":{"path":"` + path + `"},"key":"` + key + `"}`
	}
	r.want("act", keyed("one.md", "a"), true, "written")
	r.want("act", keyed("one.md", "a"), true, "not done again")
	r.want("act", keyed("Work/b.md", "a"), false, "different change")
	r.want("act", keyed("one.md", "b"), true, "written")
	if r.writes() != 3 {
		t.Fatal(r.writes())
	}
	var wg sync.WaitGroup
	for range 5 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			r.g.tool(context.Background(), "act", json.RawMessage(`{"id":"notes.write_note","args":{"path":"one.md","text":"slow"}}`))
		}()
	}
	wg.Wait()
	if r.writes() != 4 {
		t.Fatal("a change ran twice at once", r.writes())
	}
	r.g.acts.now = func() time.Time { return time.Now().Add(repeatWindow + time.Minute) }
	r.want("act", write, true, "written")
	if r.writes() != 5 {
		t.Fatal("an old answer was still used")
	}
}

func TestActFailures(t *testing.T) {
	r := newActRig(t, "ok", "local")
	say := func(text string) string {
		return `{"id":"notes.write_note","args":{"path":"one.md","text":"` + text + `"}}`
	}
	r.want("act", say("refuse"), false, "Nothing was changed")
	r.want("act", say("refuse"), false, "Nothing was changed") // tried again, because nothing happened
	if r.writes() != 2 {
		t.Fatal(r.writes())
	}
	r.want("act", say("inside"), false, "may or may not have happened")
	r.want("act", say("fail"), false, "reported an error")
	r.want("act", say("break"), false, "may or may not have happened")
	before := r.writes()
	r.want("act", say("break"), false, "not done again", "may or may not")
	if r.writes() != before {
		t.Fatal("an uncertain change was repeated")
	}
	// The client goes away. The change still ends, and its answer is kept.
	ctx, cancel := context.WithCancel(context.Background())
	time.AfterFunc(100*time.Millisecond, cancel)
	r.g.tool(ctx, "act", json.RawMessage(say("slow")))
	r.want("act", say("slow"), true, "written", "not done again")
}

func TestHourlyLimit(t *testing.T) {
	r := newActRig(t, "ok", "local")
	r.grant("local", func(g map[string]any) { g["per_hour"] = 2 })
	try := func(key string, ok bool, want string) {
		t.Helper()
		r.want("act", `{"id":"notes.write_note","args":{"path":"one.md"},"key":"`+key+`"}`, ok, want)
	}
	try("a", true, "written")
	try("b", true, "written")
	try("c", false, "hourly limit")
	r.g.acts.now = func() time.Time { return time.Now().Add(59 * time.Minute) }
	try("d", false, "hourly limit")
	r.g.acts.now = func() time.Time { return time.Now().Add(61 * time.Minute) }
	r.grant("local", func(g map[string]any) {
		g["per_hour"], g["until"] = 2, time.Now().Add(3*time.Hour).UTC().Format(time.RFC3339)
	})
	try("e", true, "written")
}

func TestChangedActDefinitionIsHeld(t *testing.T) {
	r := newActRig(t, "ok", "local", func(c map[string]Change) { c["write_note"] = Change{strings.Repeat("0", 64), byGrant} })
	r.want("act", write, false, "definition changed")
	if r.writes() != 0 || !strings.Contains(r.log.String(), "definition changed since review") {
		t.Fatal(r.log.String())
	}
}

// The web layer refuses first. The Gateway must refuse by itself as well.
func TestReadOnlySignInCannotAct(t *testing.T) {
	r := newActRig(t, "ok", "web")
	ctx := context.WithValue(context.Background(), clientKey{}, client{kind: "web"})
	out, _ := r.g.tool(ctx, "act", json.RawMessage(write))
	if !out.failed || !strings.Contains(out.note, "may only read") || r.writes() != 0 {
		t.Fatal(out)
	}
	if out, _ = r.g.tool(ctx, "spec", json.RawMessage(`{"ids":["notes.write_note"]}`)); !out.failed {
		t.Fatal("a reader sees a change", out)
	}
}

func newActWeb(t *testing.T) *web {
	w := newWeb(t)
	w.rig = newActRig(t, "ok", "web")
	w.site.g = w.g
	w.site.signIn.config.ActScope = "mesh.act"
	return w
}

func TestHTTPActNeedsItsOwnScope(t *testing.T) {
	w := newActWeb(t)
	act := rpc("tools/call", good+`,"name":"act","arguments":`+write)
	find := rpc("tools/call", good+`,"name":"find","arguments":{"q":"write a note"}`)
	out := w.post(act)
	if h := out.Header().Get("WWW-Authenticate"); out.Code != 403 || !strings.Contains(h, `scope="mesh.read mesh.act"`) || !strings.Contains(h, "insufficient_scope") {
		t.Fatal(out.Code, h)
	}
	if out := w.post(find); out.Code != 200 || strings.Contains(out.Body.String(), "write_note") {
		t.Fatal("a reader sees a change", out.Body)
	}
	if out := w.post(rpc("tools/call", good+`,"name":"read","arguments":{"id":"notes.list_notes"}`)); out.Code != 200 || !strings.Contains(out.Body.String(), "One & two") {
		t.Fatal("reading stopped working", out.Code, out.Body)
	}
	if out := w.post(rpc("tools/list", good), del("Authorization")); !strings.Contains(out.Header().Get("WWW-Authenticate"), `scope="mesh.read mesh.act"`) {
		t.Fatal(out.Header())
	}
	for _, scope := range []string{"mesh.read mesh.actor", "mesh.read MESH.ACT", "mesh.act"} {
		w.idp.set(func(a map[string]any) { a["scope"] = scope }, nil)
		if out := w.post(act); out.Code != 403 {
			t.Fatal(scope, out.Code)
		}
	}
	if w.writes() != 0 {
		t.Fatal("a reader changed something")
	}
	w.idp.set(func(a map[string]any) { a["scope"] = "mesh.read mesh.act" }, nil)
	if out := w.post(find); !strings.Contains(out.Body.String(), "write_note") {
		t.Fatal(out.Body)
	}
	if out := w.post(act); out.Code != 200 || !strings.Contains(out.Body.String(), "written") || w.writes() != 1 {
		t.Fatal(out.Code, out.Body)
	}
	w.grant("local", nil) // a grant for the local client does not cover the web one
	if out := w.post(strings.Replace(act, "Work/a.md", "Work/b.md", 1)); !strings.Contains(out.Body.String(), "No current grant") || w.writes() != 1 {
		t.Fatal(out.Body)
	}
	// One list for everyone, so that a client can keep it.
	w.idp.set(nil, nil)
	reader := w.post(rpc("tools/list", good)).Body.String()
	w.idp.set(func(a map[string]any) { a["scope"] = "mesh.read mesh.act" }, nil)
	if writer := w.post(rpc("tools/list", good)).Body.String(); writer != reader || !strings.Contains(writer, `"name":"act"`) || !strings.Contains(writer, `"destructiveHint":true`) {
		t.Fatal(writer)
	}
}

// A person who approves a change must see who asked. That name comes from the
// owner's configuration. What the app says about itself is not passed on.
func TestServiceLearnsWhoAsked(t *testing.T) {
	const mesh = `"name":"goreecloud-mesh-gateway"`
	claims := `"io.modelcontextprotocol/clientInfo":{"name":"The owner","version":"1"},`
	send := func(name string) (change, read string) {
		w := newActWeb(t)
		w.site.signIn.config.ClientName = name
		w.idp.set(func(a map[string]any) { a["scope"] = "mesh.read mesh.act" }, nil)
		for _, body := range []string{`,"name":"act","arguments":` + write, `,"name":"read","arguments":{"id":"notes.list_notes"}`} {
			body = rpc("tools/call", strings.Replace(good, `{`, `{`+claims, 1)+body)
			if out := w.post(body); out.Code != 200 || strings.Contains(out.Body.String(), `"isError":true`) {
				t.Fatal(out.Code, out.Body)
			}
		}
		calls := w.file("calls")
		if strings.Contains(calls, "The owner") {
			t.Fatal("an app named itself", calls)
		}
		for _, line := range strings.Split(calls, "\n") {
			switch {
			case strings.Contains(line, `"name":"write_note"`):
				change += line
			case strings.Contains(line, `"name":"list_notes"`):
				read += line
			}
		}
		return change, read
	}
	change, read := send("Claude")
	if !strings.Contains(change, `/clientInfo":{"name":"Claude","title":"Claude through GoreeCloud Mesh"`) || strings.Contains(change, mesh) {
		t.Fatal(change)
	}
	if !strings.Contains(read, mesh) || strings.Contains(read, "Claude") {
		t.Fatal(read)
	}
	if change, _ = send(""); !strings.Contains(change, mesh) {
		t.Fatal(change)
	}
}

// Without changes in the configuration the scope alone gives nothing.
func TestHTTPScopeAloneCannotAct(t *testing.T) {
	w := newWeb(t)
	w.site.signIn.config.ActScope = "mesh.act"
	w.idp.set(func(a map[string]any) { a["scope"] = "mesh.read mesh.act" }, nil)
	if out := w.post(rpc("tools/call", good+`,"name":"act","arguments":`+write)); out.Code != http.StatusBadRequest {
		t.Fatal(out.Code, out.Body)
	}
}

func TestActConfigFailsClosed(t *testing.T) {
	dir, err := filepath.EvalSymlinks(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	program, grants, path := filepath.Join(dir, "program"), filepath.Join(dir, "grants.json"), filepath.Join(dir, "config.json")
	os.WriteFile(program, []byte("#!/bin/sh\n"), 0o700)
	os.WriteFile(grants, []byte(`{"grants":[]}`), 0o600)
	pin := strings.Repeat("a", 64)
	try := func(body string) error {
		os.WriteFile(path, []byte(body), 0o600)
		_, err := LoadConfig(path)
		return err
	}
	ok := `{"services":[{"name":"a","command":["` + program + `"],"tools":{"r":"` + pin + `"},"changes":{"t":{"digest":"` + pin + `","approval":"grant"}}}],"grants_file":"` + grants + `"}`
	if err := try(ok); err != nil {
		t.Fatal(err)
	}
	for _, change := range [][2]string{
		{`"approval":"grant"`, `"approval":"always"`}, {`,"approval":"grant"`, ``}, {`"digest":"` + pin + `",`, ``}, {`"r"`, `"t"`},
		{`,"grants_file":"` + grants + `"`, ``}, {grants, grants + "x"}, {grants, "grants.json"},
	} {
		if try(strings.Replace(ok, change[0], change[1], 1)) == nil {
			t.Fatal("accepted", change)
		}
	}
	web := newIDP(t).config(t)
	for scope, good := range map[string]bool{"mesh.act": true, "": false, "mesh.read": false, "a b": false} {
		web.ActScope = scope
		data, _ := json.Marshal(web)
		if err := try(strings.TrimSuffix(ok, "}") + `,"http":` + string(data) + `}`); (err == nil) != good {
			t.Fatal(scope, err)
		}
	}
}

func TestAppNameIsPlain(t *testing.T) {
	for name, good := range map[string]bool{"": true, "Claude": true, "Claude 2": true, "É": true, " Claude": false, "Claude ": false,
		"Claude\nremove": false, "Claude\u202e": false, "<b>": false, `a"b`: false, strings.Repeat("a", 24): true, strings.Repeat("a", 25): false} {
		h := newIDP(t).config(t)
		h.ClientName = name
		if err := h.check(); (err == nil) != good {
			t.Fatalf("%q: %v", name, err)
		}
	}
}

func TestReviewShowsChanges(t *testing.T) {
	s := service(t, "notes", t.TempDir(), nil)
	s.Changes = map[string]Change{"write_note": {pins()["write_note"], byGrant}, "delete_note": {strings.Repeat("0", 64), byPhone}, "gone": {strings.Repeat("0", 64), byPhone}}
	var out bytes.Buffer
	if err := Review(context.Background(), Config{Services: []Service{s}}, &out); err != nil {
		t.Fatal(err)
	}
	for _, want := range []string{"permitted to change things, approved by grant", "CHANGED since you reviewed it", `"gone" is in your configuration but is not offered`} {
		if !strings.Contains(out.String(), want) {
			t.Fatalf("%q is not in\n%s", want, out.String())
		}
	}
}
