# Agents (Claude Code through its own AppRole, Hermes through Kubernetes auth): docs/plan.md,
# "Auth and policies", and .agents/instructions/openbao.instructions.md (stage 10).
# Everything in kv/ except kv/admin/: write, soft-delete and undelete (a KV v2 delete keeps the
# data and `bao kv undelete` restores it), read and list metadata. Never destroy a version,
# delete metadata or change it: max_versions and delete_version_after are metadata, and
# lowering them would erase history without a destroy.
path "kv/data/*" {
  capabilities = ["create", "read", "update", "delete"]
}

path "kv/delete/*" {
  capabilities = ["update"]
}

path "kv/undelete/*" {
  capabilities = ["update"]
}

# No update or delete here; a deny would also block the read and list.
path "kv/metadata/*" {
  capabilities = ["read", "list"]
}

# OpenBao applies the single most specific rule that matches a path (a rule whose first
# wildcard comes later wins), and only within one path does deny beat a grant. So each denial
# below is its own rule, more specific than the grant above it: kv/destroy/* beats a later,
# broader grant such as kv/*; a later grant more specific than these would not be blocked.
path "kv/destroy/*" {
  capabilities = ["deny"]
}

# kv/admin/: credentials that mint or change other access (docs/plan.md, "Restricted paths").
# One rule per endpoint: kv/+/admin/* would rank below kv/data/* and deny nothing.
path "kv/data/admin/*" {
  capabilities = ["deny"]
}

path "kv/metadata/admin/*" {
  capabilities = ["deny"]
}

path "kv/metadata/admin" {
  capabilities = ["deny"]
}

path "kv/delete/admin/*" {
  capabilities = ["deny"]
}

path "kv/undelete/admin/*" {
  capabilities = ["deny"]
}
