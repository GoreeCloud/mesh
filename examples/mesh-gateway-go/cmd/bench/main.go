// SPDX-License-Identifier: Apache-2.0

// Command bench rewrites testdata/measured.json from local files. It opens no
// network connection. Usage: go run ./cmd/bench RANK_FILE...
package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"

	gateway "github.com/GoreeCloud/mesh/examples/mesh-gateway-go"
)

func run(rankFiles []string) error {
	if len(rankFiles) == 0 {
		return fmt.Errorf("usage: bench RANK_FILE...")
	}
	catalog, err := os.ReadFile("testdata/catalog.json")
	if err != nil {
		return err
	}
	questions, err := os.ReadFile("testdata/questions.json")
	if err != nil {
		return err
	}
	report, tools, replies, err := gateway.Offline(catalog, questions)
	if err != nil {
		return err
	}
	for _, path := range rankFiles {
		data, err := os.ReadFile(path)
		if err != nil {
			return err
		}
		t, err := gateway.NewTokenizer(data)
		if err != nil {
			return fmt.Errorf("%s: %w", path, err)
		}
		if report.Tokens[t.Name], err = gateway.Measure(t, tools, replies); err != nil {
			return err
		}
	}
	var out bytes.Buffer
	e := json.NewEncoder(&out)
	e.SetIndent("", "  ")
	if err := e.Encode(report); err != nil {
		return err
	}
	fmt.Print(out.String())
	return os.WriteFile("testdata/measured.json", out.Bytes(), 0o644)
}

func main() {
	if err := run(os.Args[1:]); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
