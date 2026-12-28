// SPDX-License-Identifier: Apache-2.0
package server

import (
	"crypto/ecdh"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/sha256"
	"crypto/x509"
	"encoding/base64"
	"encoding/json"
	"encoding/pem"
	"errors"
	"os"
	"time"
)

// A proof is made for each question and counts once.
const proofLasts = time.Minute

// serviceKey is how the Gateway shows a sign-in service who asks, without a
// shared secret. The service holds only the public half.
type serviceKey struct {
	private *ecdsa.PrivateKey
	public  *ecdh.PublicKey
	id      string
}

func part(data []byte) string { return base64.RawURLEncoding.EncodeToString(data) }

func readKey(file string) (*serviceKey, error) {
	if err := ownerOnly(file, false); err != nil {
		return nil, err
	}
	info, err := os.Stat(file)
	if err != nil || info.Mode().Perm()&0o077 != 0 || info.Size() > 4096 {
		return nil, errors.New("must be readable only by you")
	}
	data, err := os.ReadFile(file)
	if err != nil {
		return nil, errors.New("cannot be read")
	}
	block, rest := pem.Decode(data)
	if block == nil || block.Type != "PRIVATE KEY" || len(rest) != 0 {
		return nil, errors.New("must hold one private key (PEM, PKCS #8)")
	}
	parsed, err := x509.ParsePKCS8PrivateKey(block.Bytes)
	private, ok := parsed.(*ecdsa.PrivateKey)
	if err != nil || !ok || private.Curve != elliptic.P256() {
		return nil, errors.New("must be a P-256 key")
	}
	public, err := private.PublicKey.ECDH()
	if err != nil {
		return nil, errors.New("must be a valid P-256 key")
	}
	k := &serviceKey{private: private, public: public}
	x, y := k.point()
	// The standard fingerprint of a key (RFC 7638), so that both sides name it alike.
	digest := sha256.Sum256([]byte(`{"crv":"P-256","kty":"EC","x":"` + x + `","y":"` + y + `"}`))
	k.id = part(digest[:])
	return k, nil
}

func (k *serviceKey) point() (string, string) {
	point := k.public.Bytes() // 4, x, y
	return part(point[1:33]), part(point[33:])
}

// PublicKey returns the half that the sign-in service gets, as a JSON Web Key Set.
func PublicKey(file string) (string, error) {
	k, err := readKey(file)
	if err != nil {
		return "", err
	}
	x, y := k.point()
	data, err := json.Marshal(map[string]any{"keys": []map[string]string{{"kty": "EC", "crv": "P-256", "x": x, "y": y, "kid": k.id, "alg": "ES256", "use": "sig"}}})
	return string(data), err
}

// proof says to one service, for a minute, that the Gateway holds the key (RFC 7523).
func (k *serviceKey) proof(name, service string, now time.Time) (string, error) {
	head, err := json.Marshal(map[string]string{"alg": "ES256", "typ": "JWT", "kid": k.id})
	if err != nil {
		return "", err
	}
	body, err := json.Marshal(map[string]any{"iss": name, "sub": name, "aud": service, "jti": rand.Text(), "iat": now.Unix(), "exp": now.Add(proofLasts).Unix()})
	if err != nil {
		return "", err
	}
	text := part(head) + "." + part(body)
	digest := sha256.Sum256([]byte(text))
	r, s, err := ecdsa.Sign(rand.Reader, k.private, digest[:])
	if err != nil {
		return "", err
	}
	signature := make([]byte, 64)
	r.FillBytes(signature[:32])
	s.FillBytes(signature[32:])
	return text + "." + part(signature), nil
}
