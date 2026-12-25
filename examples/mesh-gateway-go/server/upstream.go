// SPDX-License-Identifier: Apache-2.0
package server

import (
	"bufio"
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"slices"
	"strings"
	"sync"
	"syscall"
	"time"
	"unicode"
)

const (
	// Version is the only MCP revision used in either direction.
	Version = "2026-07-28"

	metaPrefix   = "io.modelcontextprotocol/"
	maxReply     = 4 << 20
	maxToolPages = 20
	maxTools     = 1024 // the Mesh Core registry limit
	writeTimeout = 10 * time.Second
)

var errGone = errors.New("the service stopped")

type rpcError struct {
	Code    int    `json:"code"`
	Message string `json:"message"`
}

func (e *rpcError) Error() string { return plain(e.Message, 200) }

type answer struct {
	result json.RawMessage
	err    error
}

// conn is one running service. Requests carry everything they need, so a
// restarted service loses nothing.
type conn struct {
	cmd     *exec.Cmd
	in      *os.File
	writing sync.Mutex
	mu      sync.Mutex
	next    int64
	pending map[int64]chan answer
	reaped  bool // the process ID may belong to something else now
	exited  chan struct{}
	done    chan struct{}
}

func start(s Service) (*conn, error) {
	childIn, in, err := os.Pipe()
	if err != nil {
		return nil, errGone
	}
	defer childIn.Close()
	cmd := exec.Command(s.Command[0], s.Command[1:]...)
	cmd.Dir = "/"
	cmd.Env = []string{"HOME=" + os.Getenv("HOME"), "PATH=/usr/local/bin:/usr/bin:/bin", "LANG=C.UTF-8"}
	for _, name := range s.Env {
		if v, ok := os.LookupEnv(name); ok {
			cmd.Env = append(cmd.Env, name+"="+v)
		}
	}
	// A service's own diagnostics may hold private data, so they are dropped.
	cmd.Stdin = childIn
	cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	out, childOut, err := os.Pipe()
	if err != nil {
		in.Close()
		return nil, errGone
	}
	defer childOut.Close()
	cmd.Stdout = childOut
	if err := cmd.Start(); err != nil {
		in.Close()
		out.Close()
		return nil, errors.New("the program could not be started")
	}
	c := &conn{cmd: cmd, in: in, pending: map[int64]chan answer{}, exited: make(chan struct{}), done: make(chan struct{})}
	go func() {
		cmd.Wait()
		c.kill() // a descendant may still hold the output open
		c.mu.Lock()
		c.reaped = true
		c.mu.Unlock()
		close(c.exited)
	}()
	go c.listen(out)
	return c, nil
}

// stop ends the service and everything it started.
func (c *conn) stop() {
	c.in.Close()
	select {
	case <-c.done:
	case <-time.After(2 * time.Second):
		c.kill()
		<-c.done
	}
}

func (c *conn) kill() {
	c.mu.Lock()
	defer c.mu.Unlock()
	if !c.reaped {
		syscall.Kill(-c.cmd.Process.Pid, syscall.SIGKILL)
	}
}

func (c *conn) alive() bool {
	select {
	case <-c.done:
		return false
	default:
		return true
	}
}

func (c *conn) listen(out *os.File) {
	defer out.Close()
	r := bufio.NewReaderSize(out, 64<<10)
	for {
		line, err := readLine(r, maxReply)
		if err != nil {
			break
		}
		var m struct {
			ID     *int64          `json:"id"`
			Method string          `json:"method"`
			Result json.RawMessage `json:"result"`
			Error  *rpcError       `json:"error"`
		}
		// Notifications and server requests have no place in stateless calls.
		if json.Unmarshal(line, &m) != nil || m.ID == nil || m.Method != "" {
			continue
		}
		c.mu.Lock()
		wait := c.pending[*m.ID]
		delete(c.pending, *m.ID)
		c.mu.Unlock()
		if wait == nil {
			continue
		}
		if m.Error != nil {
			wait <- answer{err: m.Error}
		} else {
			wait <- answer{result: m.Result}
		}
	}
	c.kill()
	<-c.exited
	c.in.Close()
	c.mu.Lock()
	close(c.done) // first, so that a caller who retries at once gets a new process
	for id, wait := range c.pending {
		wait <- answer{err: errGone}
		delete(c.pending, id)
	}
	c.mu.Unlock()
}

// readLine returns one line without its newline, or an error past the limit.
func readLine(r *bufio.Reader, limit int) ([]byte, error) {
	var line []byte
	for {
		part, err := r.ReadSlice('\n')
		if len(line)+len(part) > limit {
			return nil, errors.New("line too long")
		}
		line = append(line, part...)
		if err == nil {
			return line[:len(line)-1], nil
		}
		if err != bufio.ErrBufferFull {
			return nil, err
		}
	}
}

func (c *conn) send(v any) error {
	data, err := marshal(v)
	if err != nil {
		return err
	}
	c.writing.Lock()
	defer c.writing.Unlock()
	c.in.SetWriteDeadline(time.Now().Add(writeTimeout))
	if _, err := c.in.Write(append(data, '\n')); err != nil {
		c.kill() // a partial line cannot be recovered
		return errGone
	}
	return nil
}

func (c *conn) call(ctx context.Context, method string, params map[string]any) (json.RawMessage, error) {
	from := serverInfo
	if name := asker(ctx); name != "" {
		from = map[string]string{"name": name, "title": name + " through GoreeCloud Mesh", "version": Release}
	}
	params["_meta"] = map[string]any{
		metaPrefix + "protocolVersion":    Version,
		metaPrefix + "clientInfo":         from,
		metaPrefix + "clientCapabilities": map[string]any{},
	}
	wait := make(chan answer, 1)
	c.mu.Lock()
	if !c.alive() {
		c.mu.Unlock()
		return nil, errGone
	}
	c.next++
	id := c.next
	c.pending[id] = wait
	c.mu.Unlock()
	if err := c.send(map[string]any{"jsonrpc": "2.0", "id": id, "method": method, "params": params}); err != nil {
		c.mu.Lock()
		delete(c.pending, id)
		c.mu.Unlock()
		return nil, err
	}
	select {
	case a := <-wait:
		return a.result, a.err
	case <-ctx.Done():
		c.mu.Lock()
		delete(c.pending, id)
		c.mu.Unlock()
		c.send(map[string]any{"jsonrpc": "2.0", "method": "notifications/cancelled", "params": map[string]any{"requestId": id}})
		return nil, ctx.Err()
	}
}

// Offer is one tool a service lists, with the digest that pins its definition.
type Offer struct {
	Name        string
	Description string
	InputSchema json.RawMessage
	ReadOnly    bool
	Digest      string
}

// offers confirms the protocol revision, then lists every tool.
func (c *conn) offers(ctx context.Context) ([]Offer, error) {
	raw, err := c.call(ctx, "server/discover", map[string]any{})
	var refused *rpcError
	if errors.As(err, &refused) {
		return nil, fmt.Errorf("it does not support MCP %s", Version)
	}
	if err != nil {
		return nil, err
	}
	var d struct {
		SupportedVersions []string `json:"supportedVersions"`
	}
	if json.Unmarshal(raw, &d) != nil || !slices.Contains(d.SupportedVersions, Version) {
		return nil, fmt.Errorf("it does not support MCP %s", Version)
	}
	var out []Offer
	seen := map[string]bool{}
	params := map[string]any{}
	for range maxToolPages {
		raw, err := c.call(ctx, "tools/list", params)
		if err != nil {
			return nil, err
		}
		var page struct {
			Tools      []json.RawMessage `json:"tools"`
			NextCursor string            `json:"nextCursor"`
		}
		if json.Unmarshal(raw, &page) != nil {
			return nil, errors.New("its tool list is not valid")
		}
		for _, t := range page.Tools {
			o, err := offer(t)
			if err != nil || seen[o.Name] || len(out) == maxTools {
				return nil, errors.New("its tool list is not valid")
			}
			seen[o.Name] = true
			out = append(out, o)
		}
		if page.NextCursor == "" {
			return out, nil
		}
		params = map[string]any{"cursor": page.NextCursor}
	}
	return nil, errors.New("its tool list is too long")
}

func offer(raw json.RawMessage) (Offer, error) {
	var t struct {
		Name        string          `json:"name"`
		Description string          `json:"description"`
		InputSchema json.RawMessage `json:"inputSchema"`
		Annotations struct {
			ReadOnlyHint bool `json:"readOnlyHint"`
		} `json:"annotations"`
	}
	var all map[string]any
	d := json.NewDecoder(bytes.NewReader(raw))
	d.UseNumber()
	if json.Unmarshal(raw, &t) != nil || d.Decode(&all) != nil || !toolName.MatchString(t.Name) || len(t.InputSchema) == 0 {
		return Offer{}, errors.New("invalid tool")
	}
	// Everything a person would review is pinned. Icons and metadata are not shown.
	delete(all, "_meta")
	delete(all, "icons")
	canonical, err := json.Marshal(all)
	if err != nil {
		return Offer{}, err
	}
	sum := sha256.Sum256(canonical)
	return Offer{t.Name, t.Description, t.InputSchema, t.Annotations.ReadOnlyHint, hex.EncodeToString(sum[:])}, nil
}

func marshal(v any) ([]byte, error) {
	var b bytes.Buffer
	e := json.NewEncoder(&b)
	e.SetEscapeHTML(false)
	err := e.Encode(v)
	return bytes.TrimSuffix(b.Bytes(), []byte("\n")), err
}

// plain puts untrusted text on one bounded, printable line.
func plain(s string, limit int) string {
	s = strings.Join(strings.FieldsFunc(s, func(r rune) bool { return unicode.IsSpace(r) || !unicode.IsPrint(r) }), " ")
	if r := []rune(s); len(r) > limit {
		return string(r[:limit]) + "…"
	}
	return s
}
