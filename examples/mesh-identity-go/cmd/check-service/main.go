// SPDX-License-Identifier: Apache-2.0

// Command check-service is a disposable test service for the Identity engine
// fixture. It accepts only that fixture's loopback issuer. Never deploy it.
//
// Input is one JSON object per line on stdin: first the configuration, then
// one check per line. Replies never contain a token or credential.
package main

import (
	"bufio"
	"context"
	"crypto/x509"
	"encoding/json"
	"errors"
	"os"
	"regexp"
	"time"

	identity "github.com/GoreeCloud/mesh/examples/mesh-identity-go"
)

var fixtureIssuer = regexp.MustCompile(`^https://127\.0\.0\.1:18765/realms/identity-access-[a-z]+-ci$`)

type principal struct {
	Issuer     string   `json:"issuer"`
	Subject    string   `json:"subject"`
	ClientID   string   `json:"clientId"`
	CallerType string   `json:"callerType"`
	Scopes     []string `json:"scopes"`
}

type reply struct {
	Ready     bool       `json:"ready,omitempty"`
	OK        *bool      `json:"ok,omitempty"`
	Principal *principal `json:"principal,omitempty"`
	Code      string     `json:"code,omitempty"`
	Status    int        `json:"status,omitempty"`
	Reason    string     `json:"reason,omitempty"`
}

func run() error {
	var config struct {
		Issuer, Audience, Secret, CAFile string
		Callers                          map[string]identity.CallerType
		KeyCacheSeconds                  int
		KeyCooldownSeconds               int
	}
	input, output := json.NewDecoder(bufio.NewReader(os.Stdin)), json.NewEncoder(os.Stdout)
	if err := input.Decode(&config); err != nil || !fixtureIssuer.MatchString(config.Issuer) {
		return errors.New("only the disposable fixture issuer is accepted")
	}
	pem, err := os.ReadFile(config.CAFile)
	roots := x509.NewCertPool()
	if err != nil || !roots.AppendCertsFromPEM(pem) {
		return errors.New("fixture certificate unavailable")
	}
	verifier, err := identity.Connect(context.Background(), identity.Config{
		Issuer: config.Issuer, Audience: config.Audience, Secret: config.Secret, Callers: config.Callers, RootCAs: roots,
		KeyCache: time.Duration(config.KeyCacheSeconds) * time.Second, KeyCooldown: time.Duration(config.KeyCooldownSeconds) * time.Second,
	})
	if err != nil {
		return err
	}
	if err := output.Encode(reply{Ready: true}); err != nil {
		return err
	}
	for input.More() {
		var check struct {
			Token, Scope string
			Online       bool
		}
		if err := input.Decode(&check); err != nil {
			return errors.New("invalid check")
		}
		verify := verifier.Verify
		if check.Online {
			verify = verifier.VerifyOnline
		}
		p, err := verify(context.Background(), check.Token, check.Scope)
		ok := err == nil
		answer := reply{OK: &ok}
		var denied *identity.Denied
		switch {
		case ok:
			answer.Principal = &principal{p.Issuer, p.Subject, p.ClientID, string(p.CallerType), p.Scopes}
		case errors.As(err, &denied):
			answer.Code, answer.Status, answer.Reason = denied.Code, denied.Status(), denied.Reason
		default:
			return err
		}
		if err := output.Encode(answer); err != nil {
			return err
		}
	}
	return nil
}

func main() {
	if err := run(); err != nil {
		os.Stderr.WriteString("check-service: " + err.Error() + "\n")
		os.Exit(1)
	}
}
