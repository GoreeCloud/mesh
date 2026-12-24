// SPDX-License-Identifier: Apache-2.0

package server

import (
	"fmt"
	"runtime"
	"runtime/debug"
)

// Release is this program's own version. It is set when a release is built:
// -ldflags "-X github.com/GoreeCloud/mesh/examples/mesh-gateway-go/server.Release=0.1.0-alpha.1"
var Release = "0.1.0-dev"

// About names the exact program: its version, source revision, Go release and system.
func About() string {
	info, _ := debug.ReadBuildInfo()
	return about(info)
}

func about(info *debug.BuildInfo) string {
	revision, changed := "unknown", ""
	if info != nil {
		for _, s := range info.Settings {
			switch {
			case s.Key == "vcs.revision" && s.Value != "":
				revision = s.Value
			case s.Key == "vcs.modified" && s.Value == "true":
				changed = ", with local changes"
			}
		}
	}
	return fmt.Sprintf("mesh-gateway %s\nrevision %s%s\n%s %s/%s", Release, revision, changed, runtime.Version(), runtime.GOOS, runtime.GOARCH)
}
