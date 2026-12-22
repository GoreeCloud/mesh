// SPDX-License-Identifier: Apache-2.0
package gateway

import (
	"crypto/sha256"
	"encoding/hex"
	"sort"
)

// Budgets are release limits from the Mesh testing record, in tokens.
const (
	MenuBudget = 500
	FindBudget = 150
)

// Inputs ties a recorded measurement to the exact text that was measured.
type Inputs struct {
	Menu      string `json:"menu_sha256"`
	Catalog   string `json:"catalog_sha256"`
	Questions string `json:"questions_sha256"`
	Replies   string `json:"find_replies_sha256"`
}

// Tokens holds counts for one vocabulary.
type Tokens struct {
	Menu          int            `json:"menu"`
	FindMean      int            `json:"find_reply_mean"`
	FindMedian    int            `json:"find_reply_median"`
	FindMax       int            `json:"find_reply_max"`
	FindOver      int            `json:"find_replies_over_budget"`
	SpecMean      int            `json:"spec_mean"`
	SpecMax       int            `json:"spec_max"`
	DirectAll     int            `json:"direct_all"`
	DirectService map[string]int `json:"direct_by_service"`
}

// Report is the committed evidence file.
type Report struct {
	Inputs             Inputs              `json:"inputs"`
	Tools              int                 `json:"tools"`
	CompleteSignatures int                 `json:"complete_signatures"`
	Accuracy           map[string]Accuracy `json:"accuracy"`
	Tokens             map[string]Tokens   `json:"tokens"`
}

func digest(parts ...string) string {
	h := sha256.New()
	for _, p := range parts {
		h.Write([]byte(p))
		h.Write([]byte{0})
	}
	return hex.EncodeToString(h.Sum(nil))
}

// Replies renders the find result for every question.
func Replies(f *Finder, questions []Question) []string {
	out := make([]string, len(questions))
	for i, q := range questions {
		out[i] = f.Search(q.Query, func(Tool) bool { return true }, 5).Text()
	}
	return out
}

// Offline fills everything that needs no tokenizer.
func Offline(catalog, questions []byte) (Report, []Tool, []string, error) {
	tools, err := ParseCatalog(catalog)
	if err != nil {
		return Report{}, nil, nil, err
	}
	qs, err := ParseQuestions(questions)
	if err != nil {
		return Report{}, nil, nil, err
	}
	menu, err := MenuText()
	if err != nil {
		return Report{}, nil, nil, err
	}
	f := NewFinder(tools)
	replies := Replies(f, qs)
	r := Report{
		Inputs:   Inputs{digest(menu), digest(string(catalog)), digest(string(questions)), digest(replies...)},
		Tools:    len(tools),
		Accuracy: map[string]Accuracy{"tune": Evaluate(f, qs, "tune"), "holdout": Evaluate(f, qs, "holdout")},
		Tokens:   map[string]Tokens{},
	}
	for _, t := range tools {
		if Sign(t).Complete {
			r.CompleteSignatures++
		}
	}
	return r, tools, replies, nil
}

// Measure counts tokens with one vocabulary.
func Measure(t *Tokenizer, tools []Tool, replies []string) (Tokens, error) {
	menu, err := MenuText()
	if err != nil {
		return Tokens{}, err
	}
	m := Tokens{Menu: t.Count(menu), DirectAll: t.Count(ModelText(tools)), DirectService: map[string]int{}}
	var finds, specs []int
	for _, s := range replies {
		n := t.Count(s)
		finds = append(finds, n)
		if n > FindBudget {
			m.FindOver++
		}
	}
	by := map[string][]Tool{}
	for _, tool := range tools {
		specs = append(specs, t.Count(ModelText([]Tool{tool})))
		by[tool.Service] = append(by[tool.Service], tool)
	}
	for service, list := range by {
		m.DirectService[service] = t.Count(ModelText(list))
	}
	m.FindMean, m.FindMedian, m.FindMax = stats(finds)
	m.SpecMean, _, m.SpecMax = stats(specs)
	return m, nil
}

func stats(v []int) (mean, median, highest int) {
	if len(v) == 0 {
		return
	}
	sort.Ints(v)
	sum := 0
	for _, n := range v {
		sum += n
	}
	return (sum + len(v)/2) / len(v), v[len(v)/2], v[len(v)-1]
}
