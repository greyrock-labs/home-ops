# External Secrets (Kubernetes auth, role external-secrets): docs/plan.md, "Auth and policies".
# ExternalSecrets read kv/cluster/ (and the PushSecret targets they also read back); PushSecrets
# write kv/cluster-push/ and Kanidm's two admin accounts. PushSecret reads and writes each
# target's metadata (custom_metadata managed-by=external-secrets), so the targets get the same
# capabilities on metadata/. No delete anywhere: PushSecrets here keep deletionPolicy None.
path "kv/data/cluster/*" {
  capabilities = ["read"]
}

path "kv/data/cluster-push/*" {
  capabilities = ["create", "read", "update"]
}

path "kv/metadata/cluster-push/*" {
  capabilities = ["create", "read", "update"]
}

path "kv/data/admin/kanidm-admin" {
  capabilities = ["create", "read", "update"]
}

path "kv/metadata/admin/kanidm-admin" {
  capabilities = ["create", "read", "update"]
}

path "kv/data/admin/kanidm-idm-admin" {
  capabilities = ["create", "read", "update"]
}

path "kv/metadata/admin/kanidm-idm-admin" {
  capabilities = ["create", "read", "update"]
}
