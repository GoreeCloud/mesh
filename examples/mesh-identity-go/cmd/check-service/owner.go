// SPDX-License-Identifier: Apache-2.0

package main

import (
	"context"
	"errors"
	"io"
	"net/http"
	"path/filepath"
	"regexp"
	"sync/atomic"
	"time"

	registry "github.com/GoreeCloud/mesh/examples/mesh-core-go"
	identity "github.com/GoreeCloud/mesh/examples/mesh-identity-go"
)

// fixtureOwner allows only a plain loopback owner, such as a disposable
// Wardveil process started by the same fixture.
var fixtureOwner = regexp.MustCompile(`^http://127\.0\.0\.1:[1-9][0-9]{3,4}$`)

// ownerConfig adds the protected owner read to the test service.
type ownerConfig struct {
	URL, Credential        string
	RecoveryDir, StateRoot string
	Scope                  string
	Forward                string            // Owner scope to exchange for, in place of Credential.
	Allow                  map[string]string // Client ID to its only instance.
}

// ownerRead joins the token check, Mesh's decision and the confined read.
type ownerRead struct {
	executor *registry.Executor
	requests atomic.Int64
	during   func() error // Runs once, after the owner has answered.
}

func newOwnerRead(v *identity.Verifier, c ownerConfig) (*ownerRead, error) {
	if !fixtureOwner.MatchString(c.URL) || (c.Forward == "") != (len(c.Credential) >= 32) || c.Forward != "" && c.Credential != "" || c.Scope == "" || len(c.Allow) == 0 ||
		!filepath.IsAbs(c.RecoveryDir) || !filepath.IsAbs(c.StateRoot) {
		return nil, errors.New("only a disposable loopback owner is accepted")
	}
	entries, listed := []registry.Descriptor{}, map[string]bool{}
	for _, instance := range c.Allow {
		if !listed[instance] {
			listed[instance] = true
			entries = append(entries, registry.Descriptor{ID: registry.OwnerStatus, Instance: instance, Version: "0.2"})
		}
	}
	catalog, err := registry.NewCatalogPublication(entries)
	if err != nil {
		return nil, err
	}
	o := &ownerRead{}
	allow := func(p identity.Principal, d registry.Descriptor) bool { return c.Allow[p.ClientID] == d.Instance }
	// Online checks, so that revocation is visible at once.
	mesh := v.Policy(c.Scope, true, allow)
	credential := func(context.Context) (string, error) { return c.Credential, nil }
	if c.Forward != "" {
		var token identity.OwnerToken
		if mesh, token, err = v.Forward(c.Scope, c.Forward, allow); err != nil {
			return nil, err
		}
		credential = token
	}
	// Mesh cannot ask for the owner's decision ahead of time. The owner decides
	// when it receives the request: by the caller's exchanged token with
	// Forward, and otherwise only by Mesh's own credential.
	owner := func(context.Context, registry.Descriptor) (bool, error) { return true, nil }
	o.executor, err = registry.NewOwnerStatusExecutor(catalog, mesh, owner, o.fetch(c.URL, credential), c.RecoveryDir, c.StateRoot, 1, 2*time.Second)
	return o, err
}

func (o *ownerRead) fetch(url string, credential func(context.Context) (string, error)) registry.OwnerFetch {
	client := &http.Client{
		Transport:     &http.Transport{Proxy: nil, DisableKeepAlives: true, DisableCompression: true},
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
	return func(ctx context.Context, _ registry.Descriptor) (int, []byte, error) {
		secret, err := credential(ctx)
		if err != nil {
			return 0, nil, err
		}
		o.requests.Add(1)
		request, err := http.NewRequestWithContext(ctx, http.MethodGet, url+"/v1/status", nil)
		if err != nil {
			return 0, nil, err
		}
		request.Header.Set("Authorization", "Bearer "+secret)
		response, err := client.Do(request)
		if err != nil {
			return 0, nil, err
		}
		defer response.Body.Close()
		if response.Header.Get("Content-Type") != "application/json; charset=utf-8" {
			return 0, nil, errors.New("unexpected content type")
		}
		body, err := io.ReadAll(io.LimitReader(response.Body, 257))
		if err == nil && o.during != nil {
			err = o.during()
		}
		return response.StatusCode, body, err
	}
}

// read makes one call for the holder of token. An empty token is anonymous.
func (o *ownerRead) read(token, instance string, during func() error) registry.Outcome {
	o.during = during
	ctx := context.Background()
	if token != "" {
		ctx = identity.WithToken(ctx, token)
	}
	return o.executor.Execute(ctx, instance, registry.OwnerStatus)
}

// close waits for the last call, whose callbacks can outlive its result.
func (o *ownerRead) close() error {
	ctx, cancel := context.WithTimeout(context.Background(), 6*time.Second)
	defer cancel()
	if !o.executor.Shutdown(ctx) {
		return errors.New("owner read did not stop")
	}
	return nil
}
