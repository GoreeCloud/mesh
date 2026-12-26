//go:build !mesh_gateway_alpha

// SPDX-License-Identifier: Apache-2.0
package main

import "testing"

func TestDevelopmentProfileRetainsModes(t *testing.T) {
	if alphaReadOnly {
		t.Fatal("development profile unexpectedly restricts existing modes")
	}
}
