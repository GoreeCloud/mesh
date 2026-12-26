// SPDX-License-Identifier: Apache-2.0
package main

import (
	"errors"

	"github.com/GoreeCloud/mesh/examples/mesh-gateway-go/server"
)

func checkProfile(c server.Config, web bool) error {
	if !alphaReadOnly {
		return nil
	}
	if web || c.HTTP != nil || c.Grants != "" {
		return errors.New("the Alpha download supports local read-only use only")
	}
	for _, s := range c.Services {
		if len(s.Changes) != 0 {
			return errors.New("the Alpha download supports local read-only use only")
		}
	}
	return nil
}
