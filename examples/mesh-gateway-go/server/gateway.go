// SPDX-License-Identifier: Apache-2.0
package server

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"maps"
	"slices"
	"strings"
	"sync"
	"time"
	"unicode/utf8"

	gateway "github.com/GoreeCloud/mesh/examples/mesh-gateway-go"
)

const (
	connectTimeout = 20 * time.Second
	callTimeout    = 2 * time.Minute
	retryAfter     = 10 * time.Second
	defaultFind    = 5
)

type link struct {
	service Service
	gate    chan struct{} // held while connecting
	mu      sync.Mutex
	conn    *conn
	tools   []gateway.Tool // permitted, pinned and unchanged
	reason  string         // why the service is unavailable
	failed  time.Time
}

// Gateway holds the connected services of one person.
type Gateway struct {
	links   []*link
	results *results
	log     io.Writer
	logging sync.Mutex
	acts    *acts
	grants  string // path of the grants file
	writes  bool   // at least one tool may change something
	life    context.Context
	end     context.CancelFunc
}

// New connects in the background, so a slow service does not delay the client.
func New(c Config, log io.Writer) *Gateway {
	g := &Gateway{results: newResults(), acts: newActs(), grants: c.Grants, writes: c.changes(), log: log}
	g.life, g.end = context.WithCancel(context.Background())
	for _, s := range c.Services {
		g.links = append(g.links, &link{service: s, gate: make(chan struct{}, 1)})
	}
	go g.settle(g.life)
	return g
}

// Close stops every service.
func (g *Gateway) Close() {
	g.end()
	var wg sync.WaitGroup
	for _, l := range g.links {
		spawn(&wg, func() {
			l.gate <- struct{}{} // wait out a connection attempt; never released
			if l.conn != nil {
				l.conn.stop()
			}
		})
	}
	wg.Wait()
}

// record writes one line per event. It never includes arguments or results,
// only how many characters a service sent (got) and the client received (sent).
func (g *Gateway) record(event string, fields ...any) {
	line := map[string]any{"time": time.Now().UTC().Format(time.RFC3339), "event": event}
	for i := 0; i+1 < len(fields); i += 2 {
		line[fields[i].(string)] = fields[i+1]
	}
	data, err := marshal(line)
	if err != nil {
		return
	}
	g.logging.Lock()
	defer g.logging.Unlock()
	g.log.Write(append(data, '\n'))
}

func (g *Gateway) settle(ctx context.Context) {
	var wg sync.WaitGroup
	for _, l := range g.links {
		spawn(&wg, func() { g.ensure(ctx, l) })
	}
	wg.Wait()
}

// ensure connects a service that is not running. Pins are checked every time.
func (g *Gateway) ensure(ctx context.Context, l *link) (*conn, []gateway.Tool, string) {
	select {
	case l.gate <- struct{}{}:
	case <-ctx.Done():
		return nil, nil, "it did not start in time"
	}
	defer func() { <-l.gate }()
	l.mu.Lock()
	c, tools, reason, failed := l.conn, l.tools, l.reason, l.failed
	l.mu.Unlock()
	if c != nil && c.alive() {
		return c, tools, ""
	}
	if reason != "" && time.Since(failed) < retryAfter {
		return nil, nil, reason
	}
	// One caller's cancellation must not break the connection for others.
	limit, cancel := context.WithTimeout(g.life, connectTimeout)
	defer cancel()
	c, tools, err := g.connect(limit, l.service)
	l.mu.Lock()
	defer l.mu.Unlock()
	if err != nil {
		if errors.Is(err, context.DeadlineExceeded) {
			err = errors.New("it did not start in time")
		}
		l.conn, l.tools, l.reason, l.failed = nil, nil, err.Error(), time.Now()
		g.record("unavailable", "service", l.service.Name, "reason", l.reason)
		return nil, nil, l.reason
	}
	l.conn, l.tools, l.reason = c, tools, ""
	g.record("connected", "service", l.service.Name, "tools", len(tools))
	return c, tools, ""
}

func (g *Gateway) connect(ctx context.Context, s Service) (*conn, []gateway.Tool, error) {
	c, err := start(s)
	if err != nil {
		return nil, nil, err
	}
	offers, err := c.offers(ctx)
	if err != nil {
		c.stop()
		return nil, nil, err
	}
	var tools []gateway.Tool
	found := map[string]bool{}
	for _, o := range offers {
		pin, wanted := s.Tools[o.Name]
		change, changes := s.Changes[o.Name]
		if changes {
			pin, wanted = change.Digest, true
		}
		if !wanted {
			continue
		}
		found[o.Name] = true
		switch {
		case o.Digest != pin:
			g.record("withheld", "service", s.Name, "tool", o.Name, "reason", "definition changed since review")
		case !o.ReadOnly && !changes:
			g.record("withheld", "service", s.Name, "tool", o.Name, "reason", "not marked read-only")
		default:
			tools = append(tools, gateway.Tool{Service: s.Name, Name: o.Name, Description: o.Description, InputSchema: o.InputSchema, Changes: changes})
		}
	}
	for _, name := range s.names() {
		if !found[name] {
			g.record("withheld", "service", s.Name, "tool", name, "reason", "not offered by the service")
		}
	}
	return c, tools, nil
}

// catalog returns every tool that this client may use, and names the services that are down.
func (g *Gateway) catalog(ctx context.Context) ([]gateway.Tool, []string) {
	g.settle(ctx)
	may := from(ctx).act
	var tools []gateway.Tool
	var down []string
	for _, l := range g.links {
		l.mu.Lock()
		if l.reason != "" || l.conn == nil {
			down = append(down, l.service.Name)
		} else {
			for _, t := range l.tools {
				if !t.Changes || may && l.service.Changes[t.Name].Approval == byGrant {
					tools = append(tools, t)
				}
			}
		}
		l.mu.Unlock()
	}
	return tools, down
}

func outage(down []string) string {
	if len(down) == 0 {
		return ""
	}
	return "Unavailable now: " + strings.Join(down, ", ") + "."
}

func (g *Gateway) find(ctx context.Context, q, app string, n int) reply {
	tools, down := g.catalog(ctx)
	if app != "" && !slices.ContainsFunc(g.links, func(l *link) bool { return l.service.Name == app }) {
		var known []string
		for _, l := range g.links {
			known = append(known, l.service.Name)
		}
		return problem("No app has that name. Connected apps: %s.", strings.Join(known, ", "))
	}
	r := gateway.NewFinder(tools).Search(q, func(t gateway.Tool) bool { return app == "" || t.Service == app }, n)
	return reply{text: r.Text(), note: outage(down)}
}

func (g *Gateway) spec(ctx context.Context, ids []string) reply {
	tools, down := g.catalog(ctx)
	var lines, missing []string
	for _, id := range ids {
		i := slices.IndexFunc(tools, func(t gateway.Tool) bool { return t.ID() == id })
		if i < 0 {
			missing = append(missing, plain(id, 80))
			continue
		}
		line, err := marshal(struct {
			ID          string          `json:"id"`
			Description string          `json:"description"`
			InputSchema json.RawMessage `json:"inputSchema"`
		}{id, tools[i].Description, tools[i].InputSchema})
		if err == nil {
			lines = append(lines, string(line))
		}
	}
	note := outage(down)
	if len(missing) > 0 {
		note = join("Unknown: "+strings.Join(missing, ", ")+". Use find.", note)
	}
	r := g.results.fit("", strings.Join(lines, "\n"), nil, note)
	r.failed = len(lines) == 0
	return r
}

func (g *Gateway) read(ctx context.Context, id string, args json.RawMessage, fields []string, q string) (r reply) {
	began := time.Now()
	name, tool, _ := strings.Cut(id, ".")
	i := slices.IndexFunc(g.links, func(l *link) bool { return l.service.Name == name })
	if i < 0 {
		return problem("Unknown capability. Use find.")
	}
	ctx, cancel := context.WithTimeout(ctx, callTimeout)
	defer cancel()
	c, tools, reason := g.ensure(ctx, g.links[i])
	if c == nil {
		return problem("%s is unavailable: %s.", name, reason)
	}
	if _, changes := g.links[i].service.Changes[tool]; changes && from(ctx).act {
		return problem("That changes something. Use act.")
	}
	if !slices.ContainsFunc(tools, func(t gateway.Tool) bool { return t.Name == tool && !t.Changes }) {
		return problem("Unknown capability. Use find.")
	}
	got := 0
	defer func() {
		g.record("read", "id", id, "ok", !r.failed, "ms", time.Since(began).Milliseconds(), "got", got, "sent", r.sent())
	}()
	if len(args) == 0 {
		args = json.RawMessage("{}")
	}
	raw, err := c.call(ctx, "tools/call", map[string]any{"name": tool, "arguments": args})
	var refused *rpcError
	switch {
	case errors.As(err, &refused):
		return reply{text: refused.Error(), note: name + " refused the request.", failed: true}
	case errors.Is(err, context.DeadlineExceeded):
		return problem("%s took too long. Nothing was returned.", name)
	case err != nil:
		return problem("%s stopped before it answered. You can try again.", name)
	}
	text, whole, failed, err := flatten(raw)
	if err != nil {
		return problem("%s sent a reply that this Gateway cannot use: %s.", name, err)
	}
	got = utf8.RuneCountInString(text)
	if failed {
		r = g.results.fit(id, text, nil, name+" reported an error.")
		r.failed = true
		return r
	}
	note := ""
	if len(fields) > 0 {
		var kept string
		if kept, note = project(whole, fields); kept != "" {
			text, whole = kept, asJSON(kept)
		}
	} else if t, n := document(whole); t != "" {
		text = t
		if q == "" {
			note = n
		}
	}
	if q != "" {
		return g.results.look(id, text, whole, note, q)
	}
	return g.results.fit(id, text, whole, note)
}

// flatten turns a tool result into text. The second value is set when the
// whole result is one JSON object or list, which fields can then filter.
func flatten(raw json.RawMessage) (string, json.RawMessage, bool, error) {
	var r struct {
		ResultType string `json:"resultType"`
		IsError    bool   `json:"isError"`
		Content    []struct {
			Type     string `json:"type"`
			Text     string `json:"text"`
			MIME     string `json:"mimeType"`
			URI      string `json:"uri"`
			Resource struct {
				URI  string  `json:"uri"`
				Text *string `json:"text"`
			} `json:"resource"`
		} `json:"content"`
		Structured json.RawMessage `json:"structuredContent"`
	}
	if json.Unmarshal(raw, &r) != nil {
		return "", nil, false, errors.New("not a tool result")
	}
	if r.ResultType != "" && r.ResultType != "complete" {
		return "", nil, false, errors.New("it needs an answer from you, which is not supported yet")
	}
	var parts []string
	for _, c := range r.Content {
		switch {
		case c.Type == "text":
			parts = append(parts, c.Text)
		case c.Type == "resource" && c.Resource.Text != nil:
			parts = append(parts, *c.Resource.Text)
		case c.Type == "resource_link":
			parts = append(parts, "[link "+plain(c.URI, 300)+"]")
		default:
			parts = append(parts, fmt.Sprintf("[%s %s was left out]", plain(c.Type, 30), plain(c.MIME, 60)))
		}
	}
	if len(parts) == 0 && len(r.Structured) > 0 {
		parts = []string{string(r.Structured)}
	}
	text := strings.Join(parts, "\n")
	if len(parts) == 1 {
		if t := strings.TrimSpace(text); strings.HasPrefix(t, "{") || strings.HasPrefix(t, "[") {
			var b bytes.Buffer
			if json.Compact(&b, []byte(t)) == nil {
				return b.String(), b.Bytes(), r.IsError, nil
			}
		}
	}
	return text, nil, r.IsError, nil
}

// Review lists what each configured service offers, so that its owner can read
// the definitions and copy digests for the tools they permit.
func Review(ctx context.Context, c Config, out io.Writer) error {
	var failed error
	for _, s := range c.Services {
		limit, cancel := context.WithTimeout(ctx, connectTimeout)
		offers, err := func() ([]Offer, error) {
			c, err := start(s)
			if err != nil {
				return nil, err
			}
			defer c.stop()
			return c.offers(limit)
		}()
		cancel()
		if err != nil {
			fmt.Fprintf(out, "%s: unavailable: %s\n", s.Name, err)
			failed = errors.New("a service could not be reviewed")
			continue
		}
		fmt.Fprintf(out, "%s\n", s.Name)
		offered := map[string]bool{}
		for _, o := range offers {
			offered[o.Name] = true
			state := "new"
			switch pin, ok := s.Tools[o.Name]; {
			case s.Changes[o.Name].Digest == o.Digest:
				state = "permitted to change things, approved by " + s.Changes[o.Name].Approval
			case s.Changes[o.Name].Digest != "":
				state = "CHANGED since you reviewed it"
			case !o.ReadOnly:
				state = "cannot be read: not marked read-only, so it belongs under changes"
			case ok && pin == o.Digest:
				state = "permitted"
			case ok:
				state = "CHANGED since you reviewed it"
			}
			fmt.Fprintf(out, "  %q: %q  %s\n      %s\n", o.Name, o.Digest, state, plain(o.Description, 300))
		}
		for _, name := range s.names() {
			if !offered[name] {
				fmt.Fprintf(out, "  %q is in your configuration but is not offered\n", name)
			}
		}
	}
	return failed
}

// names lists every tool in the configuration.
func (s Service) names() []string {
	return append(slices.Sorted(maps.Keys(s.Tools)), slices.Sorted(maps.Keys(s.Changes))...)
}

func spawn(wg *sync.WaitGroup, f func()) {
	wg.Add(1)
	go func() { defer wg.Done(); f() }()
}
