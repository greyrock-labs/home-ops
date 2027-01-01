# External Secrets (Kubernetes auth, role external-secrets): README.md, "Auth and policies".
# ExternalSecrets read kv/cluster/ (and the PushSecret targets they also read back); PushSecrets
# write kv/cluster-push/. PushSecret reads and writes each
# target's metadata (custom_metadata managed-by=external-secrets), so the targets get the same
# capabilities on metadata/. No delete anywhere: PushSecrets here keep deletionPolicy None.
# The one exception outside those two prefixes: BIND in the cluster checks the TSIG key each DNS node
# presents for greyrock.io, so it reads exactly that path of each.
path "kv/data/cluster/*" {
  capabilities = ["read"]
}

path "kv/data/hosts/dns-01/bind-cluster-tsig" {
  capabilities = ["read"]
}

path "kv/data/hosts/dns-02/bind-cluster-tsig" {
  capabilities = ["read"]
}

path "kv/data/hosts/dns-03/bind-cluster-tsig" {
  capabilities = ["read"]
}

path "kv/data/cluster-push/*" {
  capabilities = ["create", "read", "update"]
}

path "kv/metadata/cluster-push/*" {
  capabilities = ["create", "read", "update"]
}

