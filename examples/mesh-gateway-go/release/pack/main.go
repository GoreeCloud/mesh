// SPDX-License-Identifier: Apache-2.0

// Command pack writes one folder of plain files as a .tar.gz. The bytes depend
// only on the files, their names and the given time, not on the system's own tar
// and gzip, whose versions write different bytes for the same files.
//
// Usage: pack FOLDER UNIX_TIME OUTPUT.tar.gz
package main

import (
	"archive/tar"
	"compress/gzip"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"time"
)

func main() {
	if err := run(os.Args[1:]); err != nil {
		fmt.Fprintln(os.Stderr, "pack:", err)
		os.Exit(1)
	}
}

func run(args []string) error {
	if len(args) != 3 {
		return errors.New("usage: pack FOLDER UNIX_TIME OUTPUT.tar.gz")
	}
	seconds, err := strconv.ParseInt(args[1], 10, 64)
	if err != nil {
		return err
	}
	out, err := os.OpenFile(args[2], os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o644)
	if err != nil {
		return err
	}
	return errors.Join(pack(out, args[0], time.Unix(seconds, 0)), out.Close())
}

func pack(out io.Writer, folder string, at time.Time) error {
	entries, err := os.ReadDir(folder) // sorted by name
	if err != nil {
		return err
	}
	zip, err := gzip.NewWriterLevel(out, gzip.BestCompression)
	if err != nil {
		return err
	}
	archive := tar.NewWriter(zip)
	top := filepath.Base(folder)
	header := func(name string, kind byte, mode, size int64) error {
		return archive.WriteHeader(&tar.Header{Format: tar.FormatUSTAR, Typeflag: kind, Name: name, Mode: mode, Size: size, ModTime: at})
	}
	if err := header(top+"/", tar.TypeDir, 0o755, 0); err != nil {
		return err
	}
	for _, e := range entries {
		info, err := e.Info()
		if err != nil {
			return err
		}
		if !info.Mode().IsRegular() {
			return fmt.Errorf("%s is not a plain file", e.Name())
		}
		mode := int64(0o644)
		if info.Mode()&0o100 != 0 {
			mode = 0o755
		}
		data, err := os.ReadFile(filepath.Join(folder, e.Name()))
		if err != nil {
			return err
		}
		if err := header(top+"/"+e.Name(), tar.TypeReg, mode, int64(len(data))); err != nil {
			return err
		}
		if _, err := archive.Write(data); err != nil {
			return err
		}
	}
	return errors.Join(archive.Close(), zip.Close())
}
