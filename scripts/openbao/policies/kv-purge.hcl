# The KV purge CronJob (Kubernetes auth, role openbao-kv-purge): README.md, "Auth and policies",
# and kubernetes/apps/security/openbao-kv-purge/README.md.
# Lists and reads metadata to find paths whose current version was soft-deleted more than 30
# days ago, then deletes their metadata (every version and the path). No access to data/:
# it never reads a secret value. The policy cannot tell a soft-deleted path from a live one,
# so the token could delete any path's metadata; the nightly Raft snapshots are the backstop.
path "kv/metadata/*" {
  capabilities = ["read", "list", "delete"]
}
