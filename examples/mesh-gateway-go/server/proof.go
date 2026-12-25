// SPDX-License-Identifier: Apache-2.0
package server

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"syscall"
	"time"
)

const (
	maxMFADays = 30
	maxProofs  = 16
	maxProof   = 4096
)

// proofs remembers which sign-ins used a second factor. A sign-in service can
// forget that when its browser session ends, long before the sign-in does. A
// sign-in is known by the moment it happened, which the service states and a
// renewal does not change. No token is kept.
type proofs struct {
	path  string // empty when nothing is remembered
	limit time.Duration
	owner string // the service, client and person that the record belongs to

	mu    sync.Mutex
	known []int64
	saved bool
}

type proofFile struct {
	Owner   string  `json:"owner"`
	SignIns []int64 `json:"sign_ins"`
}

func newProofs(h HTTP) (*proofs, error) {
	p := &proofs{path: h.MFAFile, limit: time.Duration(h.MFADays) * 24 * time.Hour, saved: true}
	if p.path == "" {
		return p, nil
	}
	sum := sha256.Sum256([]byte(strings.Join([]string{h.Issuer, h.ClientID, h.Subject}, "\n")))
	p.owner = hex.EncodeToString(sum[:])
	dir, err := os.Stat(filepath.Dir(p.path))
	if err != nil || !dir.IsDir() || dir.Mode().Perm()&0o077 != 0 {
		return nil, errors.New("http: mfa_file must be in a folder that only you can open")
	}
	if st, ok := dir.Sys().(*syscall.Stat_t); !ok || int(st.Uid) != os.Getuid() {
		return nil, errors.New("http: mfa_file must be in a folder that belongs to you")
	}
	f, err := os.OpenFile(p.path, os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if errors.Is(err, os.ErrNotExist) {
		return p, nil
	}
	if err != nil {
		return nil, errors.New("http: mfa_file cannot be read")
	}
	defer f.Close()
	info, err := f.Stat()
	if err != nil || !info.Mode().IsRegular() || info.Mode().Perm()&0o077 != 0 {
		return nil, errors.New("http: mfa_file must be readable only by you")
	}
	if st, ok := info.Sys().(*syscall.Stat_t); !ok || int(st.Uid) != os.Getuid() {
		return nil, errors.New("http: mfa_file must belong to you")
	}
	// A record that is damaged or belongs to other settings proves nothing. The
	// person signs in again, and the next save replaces it.
	var file proofFile
	data, err := io.ReadAll(io.LimitReader(f, maxProof+1))
	if err == nil && len(data) <= maxProof && json.Unmarshal(data, &file) == nil && file.Owner == p.owner && len(file.SignIns) <= maxProofs {
		p.known = file.SignIns
	}
	return p, nil
}

// expired says whether a sign-in is older than the owner allows. Without a
// limit, only the sign-in service decides.
func (p *proofs) expired(signedIn int64, now time.Time) bool {
	if p.limit == 0 {
		return false
	}
	at := time.Unix(signedIn, 0)
	return signedIn <= 0 || at.After(now.Add(clockTolerance)) || !now.Before(at.Add(p.limit))
}

func (p *proofs) has(signedIn int64) bool {
	p.mu.Lock()
	defer p.mu.Unlock()
	return p.path != "" && slices.Contains(p.known, signedIn)
}

// add remembers a sign-in that the service just said used a second factor. A
// failed save is reported once and tried again with the next request.
func (p *proofs) add(signedIn int64, now time.Time) error {
	if p.path == "" {
		return nil
	}
	p.mu.Lock()
	defer p.mu.Unlock()
	fresh := !slices.Contains(p.known, signedIn)
	if !fresh && p.saved {
		return nil
	}
	if fresh {
		p.known = slices.DeleteFunc(p.known, func(t int64) bool { return p.expired(t, now) })
		p.known = append(p.known, signedIn)
		slices.Sort(p.known)
		p.known = p.known[max(0, len(p.known)-maxProofs):]
	}
	reported := !p.saved
	err := p.save()
	p.saved = err == nil
	if reported {
		return nil
	}
	return err
}

func (p *proofs) save() error {
	data, err := json.Marshal(proofFile{p.owner, p.known})
	if err != nil {
		return err
	}
	f, err := os.CreateTemp(filepath.Dir(p.path), ".sign-ins-*") // readable only by its owner
	if err != nil {
		return err
	}
	defer os.Remove(f.Name())
	_, err = f.Write(append(data, '\n'))
	if err = errors.Join(err, f.Sync(), f.Close()); err != nil {
		return err
	}
	return os.Rename(f.Name(), p.path)
}

func (h *HTTP) checkMFA() error {
	switch {
	case h.MFADays == 0 && h.MFAFile == "":
		return nil
	case h.RequireMFA == nil || !*h.RequireMFA:
		return errors.New("http: mfa_days and mfa_file need require_mfa")
	case h.MFADays < 1 || h.MFADays > maxMFADays:
		return fmt.Errorf("http: mfa_days must be 1 to %d", maxMFADays)
	case !filepath.IsAbs(h.MFAFile):
		return errors.New("http: mfa_file must be an absolute path")
	}
	return nil
}
