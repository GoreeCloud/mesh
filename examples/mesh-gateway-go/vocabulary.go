// SPDX-License-Identifier: Apache-2.0
package gateway

import "strings"

// weakCoverage and expansions were chosen using only the "tune" questions.
// Changing either after reading holdout results invalidates the holdout score.
const (
	weakCoverage    = 0.2
	expansionWeight = 0.5
)

// expansions maps a plain word to words that tool authors tend to use.
var expansions = expand(map[string]string{
	"folder":     "directory",
	"disk":       "filesystem file",
	"computer":   "filesystem",
	"machine":    "filesystem",
	"cloud":      "opencloud",
	"photo":      "media image",
	"picture":    "media image",
	"readme":     "file contents",
	"reach":      "access allowed",
	"access":     "allowed collaborators",
	"remember":   "knowledge graph memory",
	"forget":     "delete knowledge graph memory",
	"note":       "create knowledge graph memory",
	"vulnerable": "vulnerability security alert dependabot",
	"dependency": "dependabot",
	"notify":     "notification subscription",
	"stop":       "ignore unsubscribe",
	"block":      "ruleset protect",
	"add":        "insert create",
	"row":        "insert database",
	"find":       "search",
	"look":       "search",
	"show":       "get list",
	"update":     "edit",
	"change":     "edit update",
	"remove":     "delete",
	"make":       "create",
})

func expand(in map[string]string) map[string][]string {
	out := map[string][]string{}
	for k, v := range in {
		for _, w := range strings.Fields(v) {
			out[stem(k)] = append(out[stem(k)], stem(w))
		}
	}
	return out
}
