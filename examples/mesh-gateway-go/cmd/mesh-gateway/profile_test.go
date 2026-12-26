// SPDX-License-Identifier: Apache-2.0
package main

import (
	"testing"

	"github.com/GoreeCloud/mesh/examples/mesh-gateway-go/server"
)

func TestDistributionProfile(t *testing.T) {
	if err := checkProfile(server.Config{}, false); err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name string
		c    server.Config
		web  bool
	}{
		{name: "web flag", web: true},
		{name: "http configuration", c: server.Config{HTTP: &server.HTTP{}}},
		{name: "grant file", c: server.Config{Grants: "grant.json"}},
		{name: "grant mutation", c: server.Config{Services: []server.Service{{Changes: map[string]server.Change{"write": {Approval: "grant"}}}}}},
		{name: "phone mutation", c: server.Config{Services: []server.Service{{Changes: map[string]server.Change{"write": {Approval: "phone"}}}}}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			err := checkProfile(tc.c, tc.web)
			if (err != nil) != alphaReadOnly {
				t.Fatalf("alphaReadOnly=%v, err=%v", alphaReadOnly, err)
			}
		})
	}
}
