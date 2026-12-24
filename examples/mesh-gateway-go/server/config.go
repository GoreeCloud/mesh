// SPDX-License-Identifier: Apache-2.0

// Package server is a private Mesh Gateway for one person. It only reads,
// unless its owner lists tools that may change things and grants their use. Over
// stdio it verifies no identity, so it must stay with the client that starts
// it. Over HTTP it accepts only its owner, checked with their sign-in service
// on every request.
package server

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"syscall"
)

const (
	maxConfig   = 256 << 10
	maxServices = 32
)

var (
	serviceName = regexp.MustCompile(`^[a-z][a-z0-9-]{0,31}$`)
	toolName    = regexp.MustCompile(`^[A-Za-z0-9_-]{1,128}$`)
	envName     = regexp.MustCompile(`^[A-Za-z_][A-Za-z0-9_]{0,127}$`)
	pinValue    = regexp.MustCompile(`^[0-9a-f]{64}$`)
)

// Service is one program the owner chose to connect. Tools maps each permitted
// tool to the digest of the definition the owner reviewed. Changes does the same
// for tools that change something.
type Service struct {
	Name    string            `json:"name"`
	Command []string          `json:"command"`
	Env     []string          `json:"env"`
	Tools   map[string]string `json:"tools"`
	Changes map[string]Change `json:"changes"`
}

// Config has no defaults. An empty or missing value is an error, not a guess.
type Config struct {
	Services []Service `json:"services"`
	HTTP     *HTTP     `json:"http"`        // used only when the owner asks for it
	Grants   string    `json:"grants_file"` // needed only when a tool may change something
}

// LoadConfig reads a file that only its owner can change.
func LoadConfig(path string) (Config, error) {
	var c Config
	if err := ownerOnly(path, false); err != nil {
		return c, fmt.Errorf("configuration file: %w", err)
	}
	f, err := os.Open(path)
	if err != nil {
		return c, errors.New("configuration file cannot be opened")
	}
	defer f.Close()
	data, err := io.ReadAll(io.LimitReader(f, maxConfig+1))
	if err != nil || len(data) > maxConfig {
		return c, errors.New("configuration file is too large or unreadable")
	}
	d := json.NewDecoder(bytes.NewReader(data))
	d.DisallowUnknownFields()
	if err := d.Decode(&c); err != nil {
		return Config{}, fmt.Errorf("configuration is not valid: %w", err)
	}
	if _, err := d.Token(); err != io.EOF {
		return Config{}, errors.New("configuration has text after its end")
	}
	return c, c.check()
}

func (c Config) check() error {
	if len(c.Services) == 0 || len(c.Services) > maxServices {
		return fmt.Errorf("configuration needs 1 to %d services", maxServices)
	}
	seen := map[string]bool{}
	for _, s := range c.Services {
		if !serviceName.MatchString(s.Name) || seen[s.Name] {
			return fmt.Errorf("service name %q is invalid or repeated", s.Name)
		}
		seen[s.Name] = true
		if len(s.Command) == 0 {
			return fmt.Errorf("%s: no command", s.Name)
		}
		if err := ownerOnly(s.Command[0], true); err != nil {
			return fmt.Errorf("%s: program: %w", s.Name, err)
		}
		// A script named in the arguments is code too.
		for _, a := range s.Command[1:] {
			if info, err := os.Stat(a); filepath.IsAbs(a) && err == nil && info.Mode().IsRegular() {
				if err := ownerOnly(a, false); err != nil {
					return fmt.Errorf("%s: %s: %w", s.Name, a, err)
				}
			}
		}
		for _, e := range s.Env {
			if !envName.MatchString(e) {
				return fmt.Errorf("%s: env takes variable names only, never values", s.Name)
			}
		}
		for name, pin := range s.Tools {
			if !toolName.MatchString(name) || !pinValue.MatchString(pin) {
				return fmt.Errorf("%s: tool %q needs the digest printed by review", s.Name, name)
			}
		}
		for name, c := range s.Changes {
			if _, both := s.Tools[name]; both || !toolName.MatchString(name) || !pinValue.MatchString(c.Digest) || c.Approval != byGrant && c.Approval != byPhone {
				return fmt.Errorf("%s: change %q needs a digest and an approval of grant or phone, and cannot also be under tools", s.Name, name)
			}
		}
	}
	if c.changes() {
		if err := ownerOnly(c.Grants, false); err != nil {
			return fmt.Errorf("grants_file: %w", err)
		}
		if c.HTTP != nil && c.HTTP.ActScope == "" {
			return errors.New("http: act_scope is required when a tool may change something")
		}
	}
	if c.HTTP != nil {
		return c.HTTP.check()
	}
	return nil
}

// ownerOnly accepts a regular file that belongs to this user or root and that
// nobody else can write.
func ownerOnly(path string, program bool) error {
	if !filepath.IsAbs(path) {
		return errors.New("an absolute path is required")
	}
	real, err := filepath.EvalSymlinks(path)
	if err != nil {
		return errors.New("not found")
	}
	info, err := os.Stat(real)
	if err != nil || !info.Mode().IsRegular() {
		return errors.New("not a regular file")
	}
	st, ok := info.Sys().(*syscall.Stat_t)
	if !ok || (st.Uid != 0 && int(st.Uid) != os.Getuid()) || info.Mode().Perm()&0o022 != 0 {
		return errors.New("must belong to you and must not be writable by others")
	}
	if program && info.Mode().Perm()&0o111 == 0 {
		return errors.New("not executable")
	}
	return nil
}
