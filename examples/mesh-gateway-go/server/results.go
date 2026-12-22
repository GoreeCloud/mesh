// SPDX-License-Identifier: Apache-2.0
package server

import (
	"bytes"
	"crypto/rand"
	"encoding/json"
	"fmt"
	"slices"
	"strings"
	"sync"
	"time"
	"unicode"
)

const (
	inlineRunes  = 6000 // a reply up to this size is returned whole
	previewRunes = 2000
	maxHandles   = 16
	maxHeld      = 8 << 20
	handleLife   = 15 * time.Minute
	maxFields    = 20
	maxHits      = 8
	hitRunes     = 80
)

type held struct {
	text []rune
	size int
	json json.RawMessage // set when the whole result is JSON
	at   time.Time
}

// results keeps large replies for a short time in memory. They never reach disk.
type results struct {
	mu    sync.Mutex
	items map[string]*held
	order []string // oldest first
	size  int
	now   func() time.Time
}

func newResults() *results { return &results{items: map[string]*held{}, now: time.Now} }

func (r *results) drop(h string) {
	r.size -= r.items[h].size
	delete(r.items, h)
	for i, o := range r.order {
		if o == h {
			r.order = append(r.order[:i:i], r.order[i+1:]...)
			return
		}
	}
}

func (r *results) expire() {
	for len(r.order) > 0 && r.now().Sub(r.items[r.order[0]].at) > handleLife {
		r.drop(r.order[0])
	}
}

func (r *results) keep(v *held) string {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.expire()
	v.size = 4*len(v.text) + len(v.json)
	for len(r.order) > 0 && (len(r.order) >= maxHandles || r.size+v.size > maxHeld) {
		r.drop(r.order[0])
	}
	h := strings.ToLower(rand.Text()[:12])
	v.at = r.now()
	r.items[h] = v
	r.order = append(r.order, h)
	r.size += v.size
	return h
}

func (r *results) get(h string) *held {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.expire()
	return r.items[h]
}

// reply separates a service's text from the Gateway's own note, so that the
// text cannot imitate the note.
type reply struct {
	text   string
	note   string
	failed bool
}

func problem(format string, a ...any) reply {
	return reply{note: fmt.Sprintf(format, a...), failed: true}
}

// fit returns short text whole, and long text as a preview with a handle.
func (r *results) fit(text string, whole json.RawMessage, note string) reply {
	runes := []rune(text)
	if len(runes) <= inlineRunes {
		return reply{text: text, note: note}
	}
	h := r.keep(&held{text: runes, json: whole})
	return reply{text: string(runes[:previewRunes]), note: join(note, fmt.Sprintf(
		"Preview: %d of %d characters. Continue with more(h=%q, at=%d), or add q to search.", previewRunes, len(runes), h, previewRunes))}
}

func join(a, b string) string {
	if a == "" || b == "" {
		return a + b
	}
	return a + " " + b
}

func (r *results) more(h, q string, fields []string, at int) reply {
	v := r.get(h)
	if v == nil {
		return problem("That handle has expired or never existed. Use read again.")
	}
	if len(fields) > 0 {
		if q != "" || at != 0 {
			return problem("Use fields without q or at.")
		}
		text, note := project(v.json, fields)
		if text == "" {
			return problem("%s", note)
		}
		return r.fit(text, asJSON(text), note)
	}
	if at < 0 || at > len(v.text) {
		return problem("at must be between 0 and %d.", len(v.text))
	}
	if q != "" {
		return v.search(q, at)
	}
	end := min(at+inlineRunes, len(v.text))
	note := "End of result."
	if end < len(v.text) {
		note = fmt.Sprintf("Characters %d to %d of %d. Next: at=%d.", at, end, len(v.text), end)
	}
	return reply{text: string(v.text[at:end]), note: note}
}

// search finds plain text, ignoring case, and shows where each hit is.
func (v *held) search(q string, at int) reply {
	want := lower([]rune(q))
	text := lower(v.text)
	var lines []string
	next := -1
	for i := at; i+len(want) <= len(text); {
		if !same(text[i:i+len(want)], want) {
			i++
			continue
		}
		if len(lines) == maxHits {
			next = i
			break
		}
		from, to := max(0, i-hitRunes), min(len(text), i+len(want)+hitRunes)
		lines = append(lines, fmt.Sprintf("%d: %s", i, plain(string(v.text[from:to]), to-from)))
		i = max(to, i+len(want)) // one line per neighborhood
	}
	if len(lines) == 0 {
		return reply{note: "No match."}
	}
	note := "Each line starts with its position. Read around one with at."
	if next >= 0 {
		note = fmt.Sprintf("More matches from at=%d.", next)
	}
	return reply{text: strings.Join(lines, "\n"), note: note}
}

func lower(r []rune) []rune {
	out := make([]rune, len(r)) // rune by rune, so positions stay equal
	for i, c := range r {
		out[i] = unicode.ToLower(c)
	}
	return out
}

func same(a, b []rune) bool {
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}

// project keeps only the named paths. "items.title" reaches into every item of
// a list. One path that holds text returns that text plainly, so that it can be
// searched as written. An empty result means nothing could be kept, and the
// note says why.
func project(raw json.RawMessage, fields []string) (string, string) {
	if len(raw) == 0 {
		return "", "fields works only on JSON results."
	}
	d := json.NewDecoder(bytes.NewReader(raw))
	d.UseNumber()
	var v any
	if d.Decode(&v) != nil {
		return "", "fields works only on JSON results."
	}
	var out any
	var missing []string
	for _, f := range fields {
		part, ok := pick(v, strings.Split(f, "."))
		if !ok {
			missing = append(missing, plain(f, 60))
			continue
		}
		out = merge(out, part)
	}
	note := ""
	if len(missing) > 0 {
		note = "Not found: " + strings.Join(missing, ", ") + "."
	}
	if len(fields) == 1 && len(missing) == 0 {
		leaf := out
		for _, name := range strings.Split(fields[0], ".") {
			m, ok := leaf.(map[string]any)
			if !ok {
				break // a list, which stays JSON
			}
			leaf = m[name]
		}
		if s, ok := leaf.(string); ok && s != "" {
			return s, ""
		}
	}
	if out == nil {
		return "", join(note, "Top-level fields: "+strings.Join(names(v), ", ")+".")
	}
	data, err := marshal(out)
	if err != nil {
		return "", "fields could not be applied."
	}
	return string(data), note
}

// asJSON returns nil for plain text, which fields cannot filter further.
func asJSON(s string) json.RawMessage {
	if json.Valid([]byte(s)) {
		return json.RawMessage(s)
	}
	return nil
}

func pick(v any, path []string) (any, bool) {
	if len(path) == 0 {
		return v, true
	}
	switch x := v.(type) {
	case map[string]any:
		child, ok := x[path[0]]
		if !ok {
			return nil, false
		}
		part, ok := pick(child, path[1:])
		return map[string]any{path[0]: part}, ok
	case []any:
		out := make([]any, len(x))
		found := len(x) == 0
		for i, item := range x {
			part, ok := pick(item, path)
			if ok {
				out[i] = part
				found = true
			} else {
				out[i] = map[string]any{}
			}
		}
		return out, found
	}
	return nil, false
}

// merge joins two projections of the same value.
func merge(a, b any) any {
	switch x := a.(type) {
	case map[string]any:
		if y, ok := b.(map[string]any); ok {
			for k, v := range y {
				if old, ok := x[k]; ok {
					v = merge(old, v)
				}
				x[k] = v
			}
			return x
		}
	case []any:
		if y, ok := b.([]any); ok && len(x) == len(y) {
			for i := range x {
				x[i] = merge(x[i], y[i])
			}
			return x
		}
	}
	return b
}

func names(v any) []string {
	if list, ok := v.([]any); ok && len(list) > 0 {
		v = list[0]
	}
	m, _ := v.(map[string]any)
	var out []string
	for k := range m {
		out = append(out, plain(k, 40))
	}
	slices.Sort(out)
	return out[:min(len(out), 30)]
}
