// SPDX-License-Identifier: Apache-2.0

// Command check-service is a disposable test service for the Identity engine
// fixture. It accepts only that fixture's loopback issuer. Never deploy it.
//
// Input is one JSON object per line on stdin: first the configuration, then
// one check per line. Replies never contain a token or credential.
//
// With an owner configured, {"token":...,"read":"<instance>"} makes one whole
// protected owner read. With "hold", the command answers {"held":true} once the
// owner has replied, and continues after any next line. This lets the fixture
// revoke a token while a read is running.
package main

import (
	"bufio"
	"context"
	"crypto/x509"
	"encoding/json"
	"errors"
	"io"
	"os"
	"regexp"
	"time"

	"github.com/GoreeCloud/identity/integrations/oidc/accesstoken"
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

	Held          bool   `json:"held,omitempty"`
	Outcome       string `json:"outcome,omitempty"`
	State         string `json:"state,omitempty"`
	OwnerRequests *int64 `json:"ownerRequests,omitempty"`
}

type check struct {
	Token, Scope string
	Online       bool
	Read         string
	Hold         bool
}

type conversation struct {
	input  *json.Decoder
	output *json.Encoder
	owner  *ownerRead
}

func (c *conversation) protectedRead(k check) error {
	if c.owner == nil {
		return errors.New("no owner configured")
	}
	var during func() error
	held, resumed := make(chan struct{}), make(chan struct{})
	if k.Hold {
		during = func() error {
			close(held)
			defer close(resumed)
			var next json.RawMessage
			return errors.Join(c.output.Encode(reply{Held: true}), c.input.Decode(&next))
		}
	}
	got := c.owner.read(k.Token, k.Read, during)
	select {
	case <-held:
		// The call can time out first. Finish reading the resume line, so that
		// it is never taken for the next check.
		<-resumed
	default:
	}
	requests := c.owner.requests.Load()
	return c.output.Encode(reply{Outcome: got.Code, State: got.State, OwnerRequests: &requests})
}

func run(in io.Reader, out io.Writer, issuers *regexp.Regexp) error {
	var config struct {
		Issuer, Audience, CAFile string
		Key                      string // Path of Mesh's own key file. No shared secret is accepted.
		Callers                  map[string]identity.CallerType
		KeyCacheSeconds          int
		KeyCooldownSeconds       int
		Owner                    *ownerConfig
	}
	input, output := json.NewDecoder(bufio.NewReader(in)), json.NewEncoder(out)
	if err := input.Decode(&config); err != nil || !issuers.MatchString(config.Issuer) {
		return errors.New("only the disposable fixture issuer is accepted")
	}
	pem, err := os.ReadFile(config.CAFile)
	roots := x509.NewCertPool()
	if err != nil || !roots.AppendCertsFromPEM(pem) {
		return errors.New("fixture certificate unavailable")
	}
	key, err := accesstoken.LoadClientKey(config.Key)
	if err != nil {
		return err
	}
	verifier, err := identity.Connect(context.Background(), identity.Config{
		Issuer: config.Issuer, Audience: config.Audience, Key: key, Callers: config.Callers, RootCAs: roots,
		KeyCache: time.Duration(config.KeyCacheSeconds) * time.Second, KeyCooldown: time.Duration(config.KeyCooldownSeconds) * time.Second,
	})
	if err != nil {
		return err
	}
	talk := &conversation{input: input, output: output}
	if config.Owner != nil {
		if talk.owner, err = newOwnerRead(verifier, *config.Owner); err != nil {
			return err
		}
		defer talk.owner.close()
	}
	if err := output.Encode(reply{Ready: true}); err != nil {
		return err
	}
	for input.More() {
		var check check
		if err := input.Decode(&check); err != nil {
			return errors.New("invalid check")
		}
		if check.Read != "" {
			if err := talk.protectedRead(check); err != nil {
				return err
			}
			continue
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
	if err := run(os.Stdin, os.Stdout, fixtureIssuer); err != nil {
		os.Stderr.WriteString("check-service: " + err.Error() + "\n")
		os.Exit(1)
	}
}
