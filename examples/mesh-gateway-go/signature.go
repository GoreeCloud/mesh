// SPDX-License-Identifier: Apache-2.0
package gateway

import (
	"encoding/json"
	"sort"
	"strconv"
	"strings"
	"unicode"
)

const (
	maxSummary  = 60
	maxOptional = 4
	maxEnum     = 3
)

type property struct {
	Type       any             `json:"type"`
	Enum       []any           `json:"enum"`
	Properties json.RawMessage `json:"properties"`
	AnyOf      json.RawMessage `json:"anyOf"`
}

type schema struct {
	Properties map[string]property `json:"properties"`
	Required   []string            `json:"required"`
}

// Signature is a one-line form of a tool. Complete is false when a required
// input needs detail the line leaves out, so a caller should ask for the spec.
type Signature struct {
	Call     string
	Summary  string
	Complete bool
	Changes  bool
}

// Line renders one result. The mark tells the caller to ask for the spec.
func (s Signature) Line(withSummary bool) string {
	line := s.Call
	if s.Changes {
		line += " [act]"
	}
	if !s.Complete {
		line += " [spec]"
	}
	if withSummary && s.Summary != "" {
		line += " - " + s.Summary
	}
	return line
}

// Sign renders "service.name(required!, optional, +n)" and a short summary.
func Sign(t Tool) Signature {
	var s schema
	if json.Unmarshal(t.InputSchema, &s) != nil {
		return Signature{t.ID() + "(?)", "", false, t.Changes}
	}
	complete := true
	required := map[string]bool{}
	var args []string
	for _, name := range s.Required {
		p, ok := s.Properties[name]
		if !ok || required[name] || !plainName(name) {
			complete = false
			continue
		}
		required[name] = true
		text, full := field(name, p)
		complete = complete && full
		args = append(args, text+"!")
	}
	var optional []string
	for name := range s.Properties {
		if !required[name] && plainName(name) {
			optional = append(optional, name)
		}
	}
	sort.Strings(optional)
	for i, name := range optional {
		if i == maxOptional {
			args = append(args, "+"+strconv.Itoa(len(optional)-i))
			break
		}
		args = append(args, name)
	}
	return Signature{t.ID() + "(" + strings.Join(args, ", ") + ")", summary(t.Description), complete, t.Changes}
}

func field(name string, p property) (string, bool) {
	if len(p.Enum) > 0 {
		if len(p.Enum) > maxEnum {
			return name + ":enum", false
		}
		values := make([]string, 0, len(p.Enum))
		for _, v := range p.Enum {
			text, ok := v.(string)
			if !ok || !plainName(text) {
				return name + ":enum", false
			}
			values = append(values, text)
		}
		return name + ":" + strings.Join(values, "|"), true
	}
	switch p.Type {
	case "string":
		return name, true
	case "integer", "number":
		return name + ":num", true
	case "boolean":
		return name + ":bool", true
	case "array":
		return name + "[]", false
	default:
		return name + "{}", false
	}
}

// summary takes the first sentence of untrusted text on one bounded line.
func summary(s string) string {
	s = strings.Join(strings.FieldsFunc(s, func(r rune) bool { return unicode.IsSpace(r) || !unicode.IsPrint(r) }), " ")
	if i := strings.Index(s, ". "); i >= 0 {
		s = s[:i]
	}
	s = strings.TrimSuffix(s, ".")
	if r := []rune(s); len(r) > maxSummary {
		s = string(r[:maxSummary])
		if i := strings.LastIndexByte(s, ' '); i > 0 {
			s = s[:i]
		}
		s += "…"
	}
	return s
}
