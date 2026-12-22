// SPDX-License-Identifier: Apache-2.0

// Command mesh-gateway gives one MCP client read-only access to the services in
// its owner's configuration, over stdio. It opens no network port.
package main

import (
	"context"
	"flag"
	"fmt"
	"os"
	"os/signal"
	"syscall"

	"github.com/GoreeCloud/mesh/examples/mesh-gateway-go/server"
)

func main() {
	config := flag.String("config", "", "absolute path of your configuration file")
	review := flag.Bool("review", false, "list what each service offers, with digests, then exit")
	flag.Parse()
	if err := run(*config, *review); err != nil {
		fmt.Fprintln(os.Stderr, "mesh-gateway:", err)
		os.Exit(1)
	}
}

func run(path string, review bool) error {
	if os.Getuid() == 0 {
		return fmt.Errorf("run it as a normal user, not root")
	}
	if path == "" || flag.NArg() > 0 {
		return fmt.Errorf("usage: mesh-gateway -config /absolute/path.json [-review]")
	}
	c, err := server.LoadConfig(path)
	if err != nil {
		return err
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	if review {
		return server.Review(ctx, c, os.Stdout)
	}
	g := server.New(c, os.Stderr)
	defer g.Close()
	done := make(chan struct{})
	go func() { g.Serve(os.Stdin, os.Stdout); close(done) }()
	select {
	case <-done:
	case <-ctx.Done():
	}
	return nil
}
