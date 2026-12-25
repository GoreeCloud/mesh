// SPDX-License-Identifier: Apache-2.0

// Package gateway is the token-efficient tool surface of Mesh Gateway: the
// fixed menu, permission-first search and one-line signatures. It has no
// listener, transport, credentials or owner calls, and a search result never
// grants permission to invoke. Package server adds the private transports.
package gateway

import (
	"bytes"
	_ "embed"
	"encoding/json"
	"errors"
	"io"
)

const (
	MaxTools       = 4096
	maxCatalogSize = 8 << 20
)

var ErrCatalog = errors.New("invalid tool catalog")

//go:embed menu.json
var menuJSON []byte

// Tool is one upstream definition. Its text is untrusted.
type Tool struct {
	Service     string          `json:"service"`
	Name        string          `json:"name"`
	Description string          `json:"description"`
	InputSchema json.RawMessage `json:"inputSchema"`
	Changes     bool            `json:"-"` // it changes something, so it needs act
}

// ID is the routing name used by this proof. Mapping to Nexus identifiers is open.
func (t Tool) ID() string { return t.Service + "." + t.Name }

// MenuTool is one client-facing definition. Annotations stay with the client.
type MenuTool struct {
	Name        string          `json:"name"`
	Description string          `json:"description"`
	InputSchema json.RawMessage `json:"inputSchema"`
	Annotations json.RawMessage `json:"annotations,omitempty"`
}

func strict(data []byte, out any) error {
	d := json.NewDecoder(bytes.NewReader(data))
	d.DisallowUnknownFields()
	if err := d.Decode(out); err != nil {
		return ErrCatalog
	}
	if _, err := d.Token(); err != io.EOF {
		return ErrCatalog
	}
	return nil
}

// ParseCatalog rejects unknown fields, duplicates, empty names and oversize input.
func ParseCatalog(data []byte) ([]Tool, error) {
	if len(data) > maxCatalogSize {
		return nil, ErrCatalog
	}
	var tools []Tool
	if err := strict(data, &tools); err != nil || len(tools) == 0 || len(tools) > MaxTools {
		return nil, ErrCatalog
	}
	seen := make(map[string]bool, len(tools))
	for _, t := range tools {
		if !plainName(t.Service) || !plainName(t.Name) || seen[t.ID()] {
			return nil, ErrCatalog
		}
		seen[t.ID()] = true
		var schema map[string]json.RawMessage
		if json.Unmarshal(t.InputSchema, &schema) != nil || schema == nil {
			return nil, ErrCatalog
		}
	}
	return tools, nil
}

// plainName keeps separators, spaces and control characters out of result lines.
func plainName(s string) bool {
	if s == "" || len(s) > 128 {
		return false
	}
	for _, c := range s {
		if !(c >= 'a' && c <= 'z' || c >= 'A' && c <= 'Z' || c >= '0' && c <= '9' || c == '_' || c == '-') {
			return false
		}
	}
	return true
}

// Menu returns the fixed client-facing tools. The bytes never vary by request.
func Menu() ([]MenuTool, error) {
	var m []MenuTool
	if err := strict(menuJSON, &m); err != nil {
		return nil, err
	}
	return m, nil
}

// definition is the part of a tool that a client normally puts in model context.
type definition struct {
	Name        string          `json:"name"`
	Description string          `json:"description"`
	InputSchema json.RawMessage `json:"inputSchema"`
}

func encode(v any) string {
	var b bytes.Buffer
	e := json.NewEncoder(&b)
	e.SetEscapeHTML(false)
	if e.Encode(v) != nil {
		return ""
	}
	return string(bytes.TrimSpace(b.Bytes()))
}

// ModelText is the text a client is assumed to send for directly listed tools.
// Real clients use their own wrappers, so counts are estimates of that cost.
func ModelText(tools []Tool) string {
	d := make([]definition, len(tools))
	for i, t := range tools {
		d[i] = definition{t.ID(), t.Description, t.InputSchema}
	}
	return encode(d)
}

// MenuText is the same view of the fixed menu.
func MenuText() (string, error) {
	m, err := Menu()
	if err != nil {
		return "", err
	}
	d := make([]definition, len(m))
	for i, t := range m {
		d[i] = definition{t.Name, t.Description, t.InputSchema}
	}
	return encode(d), nil
}
