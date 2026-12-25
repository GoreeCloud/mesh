// SPDX-License-Identifier: Apache-2.0
package server

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"slices"
	"strings"
	"sync"
	"time"
	"unicode/utf8"

	gateway "github.com/GoreeCloud/mesh/examples/mesh-gateway-go"
)

const (
	byGrant = "grant" // the owner allows it ahead of time, in named places, until a date
	byPhone = "phone" // each use needs an approval that this Gateway cannot ask for yet

	maxGrants    = 32
	maxGrantLife = 31 * 24 * time.Hour
	maxPerHour   = 120
	repeatWindow = 10 * time.Minute
	maxDone      = 64
)

// Change is one reviewed tool that changes something, and how it is approved.
type Change struct {
	Digest   string `json:"digest"`
	Approval string `json:"approval"`
}

// Grant lets one kind of client use named tools until a date. Where lists the
// values that an argument may have. Text that ends in / permits what is below it.
type Grant struct {
	ID      string           `json:"id"`
	Client  string           `json:"client"` // "web" for signed-in requests, "local" for stdio
	Tools   []string         `json:"tools"`
	Where   map[string][]any `json:"where"`
	From    time.Time        `json:"from"`
	Until   time.Time        `json:"until"`
	PerHour int              `json:"per_hour"`
}

func (c Config) changes() bool {
	return slices.ContainsFunc(c.Services, func(s Service) bool {
		for _, v := range s.Changes {
			if v.Approval == byGrant {
				return true
			}
		}
		return false
	})
}

// loadGrants reads the file again for every change, so that removing a grant
// takes effect at once. Any mistake in it stops every change.
func loadGrants(path string) ([]Grant, error) {
	if err := ownerOnly(path, false); err != nil {
		return nil, err
	}
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	data, err := io.ReadAll(io.LimitReader(f, maxConfig+1))
	if err != nil || len(data) > maxConfig {
		return nil, errors.New("too large or unreadable")
	}
	var file struct {
		Grants []Grant `json:"grants"`
	}
	d := json.NewDecoder(bytes.NewReader(data))
	d.DisallowUnknownFields()
	d.UseNumber()
	if err := d.Decode(&file); err != nil {
		return nil, err
	}
	if _, err := d.Token(); err != io.EOF || len(file.Grants) > maxGrants {
		return nil, errors.New("text after its end, or too many grants")
	}
	seen := map[string]bool{}
	for _, g := range file.Grants {
		life := g.Until.Sub(g.From)
		if !serviceName.MatchString(g.ID) || seen[g.ID] || g.Client != "web" && g.Client != "local" || len(g.Tools) == 0 || len(g.Where) == 0 ||
			g.From.IsZero() || life <= 0 || life > maxGrantLife || g.PerHour < 1 || g.PerHour > maxPerHour {
			return nil, fmt.Errorf("grant %q is not complete", plain(g.ID, 40))
		}
		for _, values := range g.Where {
			if len(values) == 0 {
				return nil, fmt.Errorf("grant %q has an empty place", g.ID)
			}
		}
		seen[g.ID] = true
	}
	return file.Grants, nil
}

func (g Grant) covers(id, client string, args map[string]any, now time.Time) bool {
	if g.Client != client || !slices.Contains(g.Tools, id) || now.Before(g.From) || !now.Before(g.Until) {
		return false
	}
	for name, values := range g.Where {
		given, ok := args[name]
		if !ok || !slices.ContainsFunc(values, func(v any) bool { return within(given, v) }) {
			return false
		}
	}
	return true
}

// within compares exactly, except that text ending in / permits a plain path below it.
func within(given, permitted any) bool {
	switch p := permitted.(type) {
	case string:
		s, ok := given.(string)
		if !ok {
			return false
		}
		if !strings.HasSuffix(p, "/") || p == "/" {
			return s == p
		}
		rest, below := strings.CutPrefix(s, p)
		if !below || strings.ContainsAny(s, "\\%\x00") {
			return false
		}
		for _, part := range strings.Split(rest, "/") {
			if part == "" || part == "." || part == ".." {
				return false
			}
		}
		return true
	case bool:
		b, ok := given.(bool)
		return ok && b == p
	}
	return false
}

// client says who asks. A signed-in request needs its own permission to change
// things. A client that started this program has it, because it is the owner's.
type client struct {
	kind string
	act  bool
	name string // the owner's name for the signed-in app, never the app's own claim
}

type clientKey struct{}

func from(ctx context.Context) client {
	if c, ok := ctx.Value(clientKey{}).(client); ok {
		return c
	}
	return client{kind: "local", act: true}
}

type askerKey struct{}

// asker is the name that a service receives with a change instead of the Gateway's
// own, so that a person who is asked to approve it sees who wants it.
func asker(ctx context.Context) string {
	name, _ := ctx.Value(askerKey{}).(string)
	return name
}

type done struct {
	action [32]byte
	at     time.Time
	ready  bool
	reply  reply
}

// acts counts uses of each grant and remembers recent changes, so that a
// repeated request does not make the same change twice.
type acts struct {
	mu   sync.Mutex
	used map[string][]time.Time
	done map[string]*done
	now  func() time.Time
}

func newActs() *acts {
	return &acts{used: map[string][]time.Time{}, done: map[string]*done{}, now: time.Now}
}

// begin reserves the change. A reply that is not nil answers the caller instead.
func (a *acts) begin(key string, action [32]byte, grant Grant) (*done, *reply, string) {
	a.mu.Lock()
	defer a.mu.Unlock()
	now := a.now()
	for k, d := range a.done {
		if d.ready && now.Sub(d.at) > repeatWindow {
			delete(a.done, k)
		}
	}
	if old := a.done[key]; old != nil {
		switch {
		case old.action != action:
			r := problem("That key was used for a different change. Nothing was changed.")
			return nil, &r, "key reused"
		case !old.ready:
			r := problem("The same change is still running. Nothing was started again.")
			return nil, &r, "still running"
		}
		r := old.reply
		r.note = join("This was already asked for, so it was not done again. This is the earlier answer. To repeat it on purpose, send a new key.", r.note)
		return nil, &r, "repeated"
	}
	recent := slices.DeleteFunc(a.used[grant.ID], func(t time.Time) bool { return now.Sub(t) >= time.Hour })
	a.used[grant.ID] = recent
	if len(recent) >= grant.PerHour {
		r := problem("The hourly limit of this grant is reached. Nothing was changed.")
		return nil, &r, "hourly limit"
	}
	if len(a.done) >= maxDone {
		r := problem("Too many recent changes. Nothing was changed. Try again in a few minutes.")
		return nil, &r, "too many recent changes"
	}
	a.used[grant.ID] = append(recent, now)
	d := &done{action: action, at: now}
	a.done[key] = d
	return d, nil, ""
}

// finish keeps the answer. A change that surely did not happen may be tried again.
func (a *acts) finish(key string, d *done, r reply, retry bool) {
	a.mu.Lock()
	defer a.mu.Unlock()
	if retry {
		delete(a.done, key)
		return
	}
	d.ready, d.at, d.reply = true, a.now(), r
}

const unsure = "It may or may not have happened. Read the current state before you try again."

func (g *Gateway) act(ctx context.Context, id string, raw json.RawMessage, key string) reply {
	who := from(ctx)
	refuse := func(reason, format string, a ...any) reply {
		// An unknown name comes from the client, so it is not logged.
		g.record("act refused", "client", who.kind, "reason", reason)
		return problem(format+" Nothing was changed.", a...)
	}
	if !who.act {
		return refuse("scope", "This sign-in may only read.")
	}
	name, tool, _ := strings.Cut(id, ".")
	i := slices.IndexFunc(g.links, func(l *link) bool { return l.service.Name == name })
	if i < 0 {
		return refuse("unknown", "Unknown capability. Use find.")
	}
	l := g.links[i]
	change, known := l.service.Changes[tool]
	if _, reads := l.service.Tools[tool]; reads {
		return refuse("reads only", "That only reads. Use read.")
	}
	if !known {
		return refuse("unknown", "Unknown capability. Use find.")
	}
	if change.Approval != byGrant {
		return refuse("phone", "That needs the owner's approval on their phone, which is not available yet.")
	}
	// What is checked here is exactly what is sent: one value for each name.
	args := map[string]any{}
	if len(raw) > 0 {
		d := json.NewDecoder(bytes.NewReader(raw))
		d.UseNumber()
		if d.Decode(&args) != nil {
			return refuse("arguments", "The arguments are not valid.")
		}
	}
	sent, err := marshal(args)
	if err != nil {
		return refuse("arguments", "The arguments are not valid.")
	}
	grants, err := loadGrants(g.grants)
	if err != nil {
		return refuse("grants file", "The owner's grants cannot be used.")
	}
	at := slices.IndexFunc(grants, func(gr Grant) bool { return gr.covers(id, who.kind, args, g.acts.now()) })
	if at < 0 {
		return refuse("no grant", "No current grant from the owner covers this change in this place.")
	}
	grant := grants[at]

	// A change that has started runs to its end, even if the client goes away.
	ctx, cancel := context.WithTimeout(context.WithValue(context.WithoutCancel(ctx), askerKey{}, who.name), callTimeout)
	defer cancel()
	c, tools, reason := g.ensure(ctx, l)
	if c == nil {
		return refuse("unavailable", "%s is unavailable: %s.", name, reason)
	}
	if !slices.ContainsFunc(tools, func(t gateway.Tool) bool { return t.Name == tool && t.Changes }) {
		return refuse("withheld", "Its definition changed since the owner reviewed it.")
	}
	action := sha256.Sum256([]byte(id + "\n" + string(sent)))
	if key == "" {
		key = fmt.Sprintf("auto %x", action)
	} else {
		key = "sent " + key
	}
	began := g.acts.now()
	d, early, why := g.acts.begin(who.kind+" "+key, action, grant)
	if early != nil {
		g.record("act refused", "client", who.kind, "reason", why)
		return *early
	}
	r, got, retry := g.change(ctx, c, id, name, tool, sent)
	g.acts.finish(who.kind+" "+key, d, r, retry)
	g.record("act", "id", id, "grant", grant.ID, "client", who.kind, "ok", !r.failed, "ms", g.acts.now().Sub(began).Milliseconds(), "got", got, "sent", r.sent())
	return r
}

// change makes the call once. The last value is true only when the service
// answered that it refused the request before doing anything.
func (g *Gateway) change(ctx context.Context, c *conn, id, name, tool string, args []byte) (reply, int, bool) {
	raw, err := c.call(ctx, "tools/call", map[string]any{"name": tool, "arguments": json.RawMessage(args)})
	var refused *rpcError
	switch {
	case errors.As(err, &refused) && refused.Code >= -32602 && refused.Code <= -32600:
		return reply{text: refused.Error(), note: name + " refused the request. Nothing was changed.", failed: true}, 0, true
	case refused != nil:
		return reply{text: refused.Error(), note: name + " reported an error. " + unsure, failed: true}, 0, false
	case errors.Is(err, context.DeadlineExceeded):
		return problem("%s took too long. %s", name, unsure), 0, false
	case err != nil:
		return problem("%s stopped before it answered. %s", name, unsure), 0, false
	}
	text, whole, failed, err := flatten(raw)
	if err != nil {
		return problem("%s sent a reply that this Gateway cannot use: %s. %s", name, err, unsure), 0, false
	}
	note := ""
	if failed {
		note = name + " reported an error. Read the current state before you try again."
	}
	r := g.results.fit(id, text, whole, note)
	r.failed = failed
	return r, utf8.RuneCountInString(text), false
}
