// SPDX-License-Identifier: Apache-2.0

// Command mesh-gateway gives one MCP client access to the services in its
// owner's configuration, over stdio. It only reads unless the owner permits more. With -http it serves signed-in requests
// on a local socket or loopback port instead.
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
	web := flag.Bool("http", false, "serve signed-in requests as set in the configuration, behind a TLS proxy")
	version := flag.Bool("version", false, "show the version, source revision and system, then exit")
	public := flag.String("public-key", "", "show the public half of the key in this file, for your sign-in service, then exit")
	flag.Parse()
	if *version {
		fmt.Println(server.About())
		return
	}
	if *public != "" {
		keys, err := server.PublicKey(*public)
		if err != nil {
			fmt.Fprintln(os.Stderr, "mesh-gateway: the key", err)
			os.Exit(1)
		}
		fmt.Println(keys)
		return
	}
	if err := run(*config, *review, *web); err != nil {
		fmt.Fprintln(os.Stderr, "mesh-gateway:", err)
		os.Exit(1)
	}
}

func run(path string, review, web bool) error {
	if os.Getuid() == 0 {
		return fmt.Errorf("run it as a normal user, not root")
	}
	if path == "" || flag.NArg() > 0 || review && web {
		return fmt.Errorf("usage: mesh-gateway -config /absolute/path.json [-review | -http], mesh-gateway -version, or mesh-gateway -public-key FILE")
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
	if web && c.HTTP == nil {
		return fmt.Errorf("the configuration has no http section")
	}
	g := server.New(c, os.Stderr)
	defer g.Close()
	if web {
		return g.ServeHTTP(ctx, *c.HTTP)
	}
	done := make(chan struct{})
	go func() { g.Serve(os.Stdin, os.Stdout); close(done) }()
	select {
	case <-done:
	case <-ctx.Done():
	}
	return nil
}
