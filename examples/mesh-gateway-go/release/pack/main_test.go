// SPDX-License-Identifier: Apache-2.0

package main

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestPackDependsOnContentOnly(t *testing.T) {
	at := time.Unix(1700000000, 0)
	build := func(read, run os.FileMode, age time.Duration) []byte {
		dir := filepath.Join(t.TempDir(), "app-1")
		os.Mkdir(dir, 0o700)
		for name, mode := range map[string]os.FileMode{"b.txt": read, "a": run} {
			path := filepath.Join(dir, name)
			os.WriteFile(path, []byte("text of "+name), 0o600)
			os.Chmod(path, mode)
			os.Chtimes(path, at.Add(age), at.Add(age))
		}
		var out bytes.Buffer
		if err := pack(&out, dir, at); err != nil {
			t.Fatal(err)
		}
		return out.Bytes()
	}
	first := build(0o644, 0o755, 0)
	if !bytes.Equal(first, build(0o600, 0o700, time.Hour)) {
		t.Fatal("private modes or file times changed the archive")
	}
	zip, err := gzip.NewReader(bytes.NewReader(first))
	if err != nil {
		t.Fatal(err)
	}
	var got string
	for r := tar.NewReader(zip); ; {
		h, err := r.Next()
		if err == io.EOF {
			break
		}
		if err != nil {
			t.Fatal(err)
		}
		data, _ := io.ReadAll(r)
		got += fmt.Sprintf("%s %o %d %d %s %q\n", h.Name, h.Mode, h.Uid, h.Gid, h.ModTime.UTC().Format(time.DateOnly), data)
	}
	want := "app-1/ 755 0 0 2023-11-14 \"\"\napp-1/a 755 0 0 2023-11-14 \"text of a\"\napp-1/b.txt 644 0 0 2023-11-14 \"text of b.txt\"\n"
	if got != want {
		t.Fatal(got)
	}
}

func TestPackRefuses(t *testing.T) {
	dir := t.TempDir()
	os.Symlink("/etc/hostname", filepath.Join(dir, "link"))
	if err := pack(io.Discard, dir, time.Unix(0, 0)); err == nil {
		t.Fatal("it packed a link")
	}
	taken := filepath.Join(t.TempDir(), "x.tar.gz")
	os.WriteFile(taken, []byte("keep"), 0o600)
	if err := run([]string{t.TempDir(), "0", taken}); err == nil {
		t.Fatal("it replaced a file")
	}
}
