// SPDX-License-Identifier: Apache-2.0
package gateway

import (
	"encoding/json"
	"math"
	"sort"
	"strings"
	"unicode"
)

const (
	maxQueryRunes = 512
	maxResults    = 20
	nameWeight    = 3.0
	serviceWeight = 1.0
	paramWeight   = 0.3
	k1            = 1.2
	b             = 0.75
	closeRatio    = 0.9
	maxReplyBytes = 520
)

// Allow is supplied by the trusted host. Nil denies everything.
type Allow func(Tool) bool

// Match is one ranked tool.
type Match struct {
	Tool     Tool
	Score    float64
	Coverage float64 // share of the query's weight that this tool matched
}

// Result reports uncertainty instead of hiding it.
type Result struct {
	Matches []Match
	Weak    bool // the best match covers little of the query
	Close   bool // the top two are too close to separate
}

type document struct {
	tool   Tool
	terms  map[string]float64
	length float64
}

// Finder holds analyzed tools. It is immutable and safe for concurrent reads.
type Finder struct{ docs []document }

func NewFinder(tools []Tool) *Finder {
	f := &Finder{docs: make([]document, 0, len(tools))}
	for _, t := range tools {
		d := document{tool: t, terms: map[string]float64{}}
		d.add(t.Name, nameWeight)
		d.add(t.Service, serviceWeight)
		d.add(t.Description, 1)
		var s schema
		if json.Unmarshal(t.InputSchema, &s) == nil {
			for name := range s.Properties {
				d.add(name, paramWeight)
			}
		}
		f.docs = append(f.docs, d)
	}
	return f
}

func (d *document) add(text string, weight float64) {
	for _, term := range analyze(text) {
		d.terms[term] += weight
		d.length += weight
	}
}

// Search filters by permission first, then ranks. Statistics come only from
// permitted tools, so a denied tool cannot influence what the caller sees.
func (f *Finder) Search(query string, allow Allow, n int) Result {
	if f == nil || allow == nil || n < 1 {
		return Result{Weak: true}
	}
	n = min(n, maxResults)
	if r := []rune(query); len(r) > maxQueryRunes {
		query = string(r[:maxQueryRunes])
	}
	typed := unique(analyze(query))
	weight := map[string]float64{}
	for _, t := range typed {
		weight[t] = 1
	}
	terms := typed
	for _, t := range typed {
		for _, e := range expansions[t] {
			if weight[e] == 0 {
				weight[e] = expansionWeight
				terms = append(terms, e)
			}
		}
	}
	var permitted []*document
	df := map[string]int{}
	total := 0.0
	for i := range f.docs {
		d := &f.docs[i]
		if !allow(d.tool) {
			continue
		}
		permitted = append(permitted, d)
		total += d.length
		for _, t := range terms {
			if d.terms[t] > 0 {
				df[t]++
			}
		}
	}
	if len(permitted) == 0 || len(terms) == 0 || total == 0 {
		return Result{Weak: true}
	}
	count := float64(len(permitted))
	average := total / count
	idf := make(map[string]float64, len(terms))
	sum := 0.0
	for _, t := range terms {
		idf[t] = math.Log(1 + (count-float64(df[t])+0.5)/(float64(df[t])+0.5))
	}
	for _, t := range typed {
		sum += idf[t]
	}
	var out []Match
	for _, d := range permitted {
		score, covered := 0.0, 0.0
		for _, t := range terms {
			tf := d.terms[t]
			if tf == 0 {
				continue
			}
			score += weight[t] * idf[t] * tf * (k1 + 1) / (tf + k1*(1-b+b*d.length/average))
		}
		for _, t := range typed {
			if d.terms[t] > 0 {
				covered += idf[t]
				continue
			}
			for _, e := range expansions[t] {
				if d.terms[e] > 0 {
					covered += expansionWeight * idf[t]
					break
				}
			}
		}
		if score > 0 {
			out = append(out, Match{d.tool, score, covered / sum})
		}
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].Score != out[j].Score {
			return out[i].Score > out[j].Score
		}
		return out[i].Tool.ID() < out[j].Tool.ID()
	})
	r := Result{Weak: len(out) == 0 || out[0].Coverage < weakCoverage}
	r.Close = len(out) > 1 && out[1].Score >= closeRatio*out[0].Score
	r.Matches = out[:min(n, len(out))]
	return r
}

// Text is what the client receives. A long reply drops summaries from the
// lowest ranked results first; identifiers and arguments always stay.
func (r Result) Text() string {
	if len(r.Matches) == 0 {
		return "No permitted capability matches."
	}
	note := ""
	switch {
	case r.Weak:
		note = "Weak match. Check before use.\n"
	case r.Close:
		note = "Close match. Compare the first two.\n"
	}
	lines := make([]string, len(r.Matches))
	for i, m := range r.Matches {
		lines[i] = Sign(m.Tool).Line(true)
	}
	text := note + strings.Join(lines, "\n")
	for i := len(lines) - 1; i >= 0 && len(text) > maxReplyBytes; i-- {
		lines[i] = Sign(r.Matches[i].Tool).Line(false)
		text = note + strings.Join(lines, "\n")
	}
	return text
}

func unique(in []string) []string {
	seen := map[string]bool{}
	var out []string
	for _, s := range in {
		if !seen[s] {
			seen[s] = true
			out = append(out, s)
		}
	}
	return out
}

// analyze lowercases, splits identifiers, drops stop words and trims endings.
func analyze(s string) []string {
	var words []string
	var w []rune
	flush := func() {
		if len(w) > 0 {
			words = append(words, strings.ToLower(string(w)))
			w = w[:0]
		}
	}
	previous := rune(0)
	for _, r := range s {
		switch {
		case r == '\'' || r == '’':
			continue
		case !unicode.IsLetter(r) && !unicode.IsDigit(r):
			flush()
		default:
			if unicode.IsUpper(r) && unicode.IsLower(previous) {
				flush()
			}
			w = append(w, r)
		}
		previous = r
	}
	flush()
	out := words[:0]
	for _, word := range words {
		if !stop[word] {
			out = append(out, stem(word))
		}
	}
	return out
}

func stem(w string) string {
	switch {
	case len(w) > 4 && strings.HasSuffix(w, "ies"):
		return w[:len(w)-3] + "y"
	case len(w) > 9 && strings.HasSuffix(w, "ification"):
		return w[:len(w)-8] + "fy"
	case len(w) > 5 && strings.HasSuffix(w, "ing"):
		w = w[:len(w)-3]
	case len(w) > 4 && strings.HasSuffix(w, "ed"):
		w = w[:len(w)-2]
	case len(w) > 4 && (strings.HasSuffix(w, "ches") || strings.HasSuffix(w, "shes") || strings.HasSuffix(w, "sses") || strings.HasSuffix(w, "xes")):
		w = w[:len(w)-2]
	case len(w) > 3 && strings.HasSuffix(w, "s") && !strings.HasSuffix(w, "ss") && !strings.HasSuffix(w, "us"):
		w = w[:len(w)-1]
	}
	if len(w) > 4 && w[len(w)-1] == 'e' {
		w = w[:len(w)-1]
	}
	if n := len(w); n > 4 && w[n-1] == w[n-2] && w[n-1] != 's' && w[n-1] != 'l' {
		w = w[:n-1]
	}
	return w
}

func set(words string) map[string]bool {
	m := map[string]bool{}
	for _, w := range strings.Fields(words) {
		m[w] = true
	}
	return m
}

var stop = set("a an and any are as at be been but by can did do does for from had has have how i if in into is it its me my of on or our so that the their them these they this those to us was we were what when where which who why will with you your")
