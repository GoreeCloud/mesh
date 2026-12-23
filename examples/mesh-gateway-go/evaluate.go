// SPDX-License-Identifier: Apache-2.0
package gateway

import "slices"

// Question is one invented request. An empty Accept means no tool fits.
type Question struct {
	ID     int      `json:"id"`
	Split  string   `json:"split"`
	Query  string   `json:"q"`
	Accept []string `json:"accept"`
}

func ParseQuestions(data []byte) ([]Question, error) {
	var q []Question
	if err := strict(data, &q); err != nil || len(q) == 0 {
		return nil, ErrCatalog
	}
	for _, x := range q {
		if x.Query == "" || x.Split != "tune" && x.Split != "holdout" && x.Split != "fresh" {
			return nil, ErrCatalog
		}
	}
	return q, nil
}

// Accuracy counts results for one split.
type Accuracy struct {
	Answerable   int   `json:"answerable"`
	Top1         int   `json:"top1"`
	Top5         int   `json:"top5"`
	FalseWeak    int   `json:"false_weak"`
	Unanswerable int   `json:"unanswerable"`
	FlaggedWeak  int   `json:"flagged_weak"`
	Missed       []int `json:"missed_top5"`
}

func Evaluate(f *Finder, questions []Question, split string) Accuracy {
	a := Accuracy{Missed: []int{}}
	for _, q := range questions {
		if q.Split != split {
			continue
		}
		r := f.Search(q.Query, func(Tool) bool { return true }, 5)
		if len(q.Accept) == 0 {
			a.Unanswerable++
			if r.Weak {
				a.FlaggedWeak++
			}
			continue
		}
		a.Answerable++
		if r.Weak {
			a.FalseWeak++
		}
		at := slices.IndexFunc(r.Matches, func(m Match) bool { return slices.Contains(q.Accept, m.Tool.ID()) })
		if at == 0 {
			a.Top1++
		}
		if at >= 0 {
			a.Top5++
		} else {
			a.Missed = append(a.Missed, q.ID)
		}
	}
	return a
}
