# The owner: everything, the same reach as a root token, through a login that can be revoked
# and audited by name (OIDC through Pocket ID, or the userpass fallback).
path "*" {
  capabilities = ["create", "read", "update", "patch", "delete", "list", "sudo"]
}
