// SPDX-License-Identifier: Apache-2.0
package gateway

import (
	"bufio"
	"bytes"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"regexp"
	"strconv"
	"unicode"
	"unicode/utf8"
)

var ErrVocabulary = errors.New("unknown or altered tokenizer vocabulary")

const space = `[\t-\r\x{85}\p{Z}]`

// Encodings by SHA-256 of their published rank file. The Go regexp engine has
// no lookahead, so the final whitespace rule is applied in split.
var encodings = map[string]struct{ name, pattern string }{
	"446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d": {"o200k_base",
		`[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]*[\p{Ll}\p{Lm}\p{Lo}\p{M}]+(?i:'s|'t|'re|'ve|'m|'ll|'d)?` +
			`|[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]+[\p{Ll}\p{Lm}\p{Lo}\p{M}]*(?i:'s|'t|'re|'ve|'m|'ll|'d)?` +
			`|\p{N}{1,3}| ?[^\t-\r\x{85}\p{Z}\p{L}\p{N}]+[\r\n/]*|` + space + `*[\r\n]+|` + space + `+`},
	"223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7": {"cl100k_base",
		`(?i:'s|'t|'re|'ve|'m|'ll|'d)|[^\r\n\p{L}\p{N}]?\p{L}+|\p{N}{1,3}| ?[^\t-\r\x{85}\p{Z}\p{L}\p{N}]+[\r\n]*|` + space + `*[\r\n]+|` + space + `+`},
}

// Tokenizer counts tokens with a published byte-pair vocabulary.
type Tokenizer struct {
	Name  string
	ranks map[string]int
	split *regexp.Regexp
}

// NewTokenizer accepts only the rank files whose digests are listed above.
func NewTokenizer(rankFile []byte) (*Tokenizer, error) {
	digest := sha256.Sum256(rankFile)
	e, ok := encodings[hex.EncodeToString(digest[:])]
	if !ok {
		return nil, ErrVocabulary
	}
	t := &Tokenizer{Name: e.name, ranks: map[string]int{}, split: regexp.MustCompile(`^(?:` + e.pattern + `)`)}
	s := bufio.NewScanner(bytes.NewReader(rankFile))
	for s.Scan() {
		token, rank, ok := bytes.Cut(s.Bytes(), []byte(" "))
		if !ok {
			continue
		}
		raw, err := base64.StdEncoding.DecodeString(string(token))
		n, err2 := strconv.Atoi(string(rank))
		if err != nil || err2 != nil {
			return nil, ErrVocabulary
		}
		t.ranks[string(raw)] = n
	}
	return t, s.Err()
}

func isSpace(r rune) bool {
	return r >= '\t' && r <= '\r' || r == 0x85 || unicode.Is(unicode.Z, r)
}

// Encode returns token ranks. Special tokens are treated as ordinary text.
func (t *Tokenizer) Encode(s string) []int {
	var out []int
	for len(s) > 0 {
		n := len(t.split.FindString(s))
		if n == 0 {
			_, n = utf8.DecodeRuneInString(s)
		}
		// Whitespace before a word gives its last character to that word.
		last, size := utf8.DecodeLastRuneInString(s[:n])
		first, _ := utf8.DecodeRuneInString(s)
		if isSpace(first) && isSpace(last) && last != '\n' && last != '\r' && n > size && n < len(s) {
			n -= size
		}
		out = append(out, t.merge([]byte(s[:n]))...)
		s = s[n:]
	}
	return out
}

func (t *Tokenizer) Count(s string) int { return len(t.Encode(s)) }

func (t *Tokenizer) merge(p []byte) []int {
	if r, ok := t.ranks[string(p)]; ok {
		return []int{r}
	}
	cut := make([]int, len(p)+1)
	for i := range cut {
		cut[i] = i
	}
	for len(cut) > 2 {
		best, at := -1, 0
		for i := 0; i+2 < len(cut); i++ {
			if r, ok := t.ranks[string(p[cut[i]:cut[i+2]])]; ok && (best < 0 || r < best) {
				best, at = r, i
			}
		}
		if best < 0 {
			break
		}
		cut = append(cut[:at+1], cut[at+2:]...)
	}
	out := make([]int, 0, len(cut)-1)
	for i := 0; i+1 < len(cut); i++ {
		out = append(out, t.ranks[string(p[cut[i]:cut[i+1]])])
	}
	return out
}
