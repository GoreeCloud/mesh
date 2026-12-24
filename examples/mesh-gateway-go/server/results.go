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
	"unicode/utf8"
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
	partRunes    = 9000 // a section up to this size is not split over two calls
	blockRunes   = 3000 // the longest paragraph returned around one match
	documentText = 1000 // the shortest text that is shown without its metadata
)

type held struct {
	id   string // the capability that it came from, for the log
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
	id     string // for the log only
}

// sent counts the characters that go back to the client, without the wrapping
// that the protocol adds.
func (r reply) sent() int { return utf8.RuneCountInString(r.text) + utf8.RuneCountInString(r.note) }

func problem(format string, a ...any) reply {
	return reply{note: fmt.Sprintf(format, a...), failed: true}
}

// fit returns short text whole, and long text as a preview with a handle.
func (r *results) fit(id, text string, whole json.RawMessage, note string) reply {
	runes := []rune(text)
	if len(runes) <= inlineRunes {
		return reply{text: text, note: note}
	}
	h := r.keep(&held{id: id, text: runes, json: whole})
	return reply{text: string(runes[:previewRunes]), note: join(note, fmt.Sprintf(
		"Preview: %d of %d characters. Continue with more(h=%q, at=%d), or add q to search.", previewRunes, len(runes), h, previewRunes))}
}

func join(a, b string) string {
	if a == "" || b == "" {
		return a + b
	}
	return a + " " + b
}

// look keeps a result and searches it at once.
func (r *results) look(id, text string, whole json.RawMessage, note, q string) reply {
	v := &held{id: id, text: []rune(text), json: whole}
	h := r.keep(v)
	out := v.search(q, 0)
	out.note = join(join(note, out.note), fmt.Sprintf("For more of this result: h=%q.", h))
	return out
}

func (r *results) more(h, q string, fields []string, at int) (out reply) {
	v := r.get(h)
	if v == nil {
		return problem("That handle has expired or never existed. Use read again.")
	}
	defer func() { out.id = v.id }()
	if len(fields) > 0 {
		if q != "" || at != 0 {
			return problem("Use fields without q or at.")
		}
		text, note := project(v.json, fields)
		if text == "" {
			return problem("%s", note)
		}
		return r.fit(v.id, text, asJSON(text), note)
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

// search finds plain text, ignoring case. One match returns the section,
// paragraph or table row that holds it. Several return their positions.
func (v *held) search(q string, at int) reply {
	want := lower([]rune(q))
	text := lower(v.text)
	if i := index(text, want, at); i >= 0 && index(text, want, i+len(want)) < 0 {
		if from, to := v.around(i); to > from {
			end := to
			if to-from > partRunes {
				end = from + inlineRunes
			}
			note := fmt.Sprintf("One match. Characters %d to %d of %d.", from, end, len(v.text))
			if end < to {
				note += fmt.Sprintf(" This part ends at %d. Next: at=%d.", to, end)
			}
			return reply{text: string(v.text[from:end]), note: note}
		}
	}
	var lines []string
	next := -1
	for i := index(text, want, at); i >= 0; {
		if len(lines) == maxHits {
			next = i
			break
		}
		from, to := max(0, i-hitRunes), min(len(text), i+len(want)+hitRunes)
		lines = append(lines, fmt.Sprintf("%d: %s", i, plain(string(v.text[from:to]), to-from)))
		i = index(text, want, max(to, i+len(want))) // one line per neighborhood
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

func index(text, want []rune, at int) int {
	for i := at; i+len(want) <= len(text); i++ {
		if slices.Equal(text[i:i+len(want)], want) {
			return i
		}
	}
	return -1
}

// around returns the part that holds position i: a Markdown section when i is
// in its heading, otherwise a table row or paragraph. An empty range means that
// the text has no part short enough to be useful.
func (v *held) around(i int) (int, int) {
	from, to := i, i
	for from > 0 && v.text[from-1] != '\n' {
		from--
	}
	for to < len(v.text) && v.text[to] != '\n' {
		to++
	}
	fenced := false
	for a := 0; a < from; a = v.next(a) {
		fenced = fenced != v.fence(a)
	}
	if level := v.heading(from); level > 0 && !fenced {
		end := v.next(from)
		for ; end < len(v.text); end = v.next(end) {
			if v.fence(end) {
				fenced = !fenced
			} else if n := v.heading(end); n > 0 && n <= level && !fenced {
				break
			}
		}
		return from, end
	}
	a, b := from, to
	if v.text[from] != '|' {
		for a > 0 && !(v.text[a-1] == '\n' && (a == 1 || v.text[a-2] == '\n')) {
			a--
		}
		for b < len(v.text) && !(v.text[b] == '\n' && (b+1 == len(v.text) || v.text[b+1] == '\n')) {
			b++
		}
	}
	if b-a <= blockRunes {
		return a, b
	}
	if to-from <= blockRunes {
		return from, to
	}
	return i, i
}

// next returns where the line after the one that starts at a begins.
func (v *held) next(a int) int {
	for a < len(v.text) && v.text[a] != '\n' {
		a++
	}
	return min(a+1, len(v.text))
}

func (v *held) fence(a int) bool {
	return a+3 <= len(v.text) && string(v.text[a:a+3]) == "```"
}

// heading returns the level of the Markdown heading on a line, or 0.
func (v *held) heading(a int) int {
	n := 0
	for a+n < len(v.text) && v.text[a+n] == '#' {
		n++
	}
	if n > 6 || a+n >= len(v.text) || v.text[a+n] != ' ' {
		return 0
	}
	return n
}

// document returns the text of a result that is one long text field with
// simple values beside it, such as a file with its size. The note names them.
func document(whole json.RawMessage) (string, string) {
	var m map[string]any
	if len(whole) == 0 || json.Unmarshal(whole, &m) != nil {
		return "", ""
	}
	text, _ := m["text"].(string)
	if len([]rune(text)) < documentText {
		return "", ""
	}
	delete(m, "text")
	for _, v := range m {
		switch v.(type) {
		case map[string]any, []any:
			return "", ""
		}
	}
	if len(m) == 0 {
		return text, ""
	}
	return text, "Only text is shown. Other fields: " + strings.Join(names(m), ", ") + "."
}

func lower(r []rune) []rune {
	out := make([]rune, len(r)) // rune by rune, so positions stay equal
	for i, c := range r {
		out[i] = unicode.ToLower(c)
	}
	return out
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
