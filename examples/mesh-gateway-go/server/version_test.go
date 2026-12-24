// SPDX-License-Identifier: Apache-2.0

package server

import (
	"runtime/debug"
	"strings"
	"testing"
)

func TestAbout(t *testing.T) {
	if serverInfo["version"] != Release {
		t.Fatal("clients and -version see different versions", serverInfo)
	}
	set := func(kv ...string) *debug.BuildInfo {
		info := &debug.BuildInfo{}
		for i := 0; i < len(kv); i += 2 {
			info.Settings = append(info.Settings, debug.BuildSetting{Key: kv[i], Value: kv[i+1]})
		}
		return info
	}
	for _, c := range []struct {
		info *debug.BuildInfo
		want string
	}{
		{nil, "revision unknown\n"},
		{set("vcs.revision", "abc", "vcs.modified", "false"), "revision abc\n"},
		{set("vcs.revision", "abc", "vcs.modified", "true"), "revision abc, with local changes\n"},
	} {
		if got := about(c.info); !strings.HasPrefix(got, "mesh-gateway "+Release+"\n") || !strings.Contains(got, c.want) {
			t.Fatal(got)
		}
	}
}
