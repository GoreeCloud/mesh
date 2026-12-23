module github.com/GoreeCloud/mesh/examples/mesh-identity-go

go 1.24.0

require github.com/GoreeCloud/mesh/examples/mesh-core-go v0.0.0

require github.com/go-jose/go-jose/v4 v4.1.9

require github.com/GoreeCloud/identity/integrations/oidc/accesstoken v0.0.0-20261222234537-9fdc8b419f00

replace github.com/GoreeCloud/mesh/examples/mesh-core-go => ../mesh-core-go
