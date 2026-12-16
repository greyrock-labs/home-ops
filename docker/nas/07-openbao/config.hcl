# The main OpenBao (../README.md, "OpenBao"). It unseals through the unlocker on dns-01
# (docker/dns-01/README.md, "OpenBao unlocker") with the transit key nas-unseal; the seal token
# and the unlocker's CA come from the nas playbook, never from doco-cd.
api_addr     = "https://bao.greyrock.io"
cluster_addr = "https://openbao:8201"
ui           = true

# One Raft node on the tank/apps dataset (/mnt/tank/apps/openbao/data).
storage "raft" {
  node_id = "nas"
  path    = "/openbao/file"
}

# By address, so unsealing needs no DNS; only the pinned CA is trusted. The token file has no
# trailing newline: OpenBao refuses a token with one. The seal renews the token at every start
# and while it runs.
seal "transit" {
  address     = "https://10.1.20.23:8200"
  token       = "file:///openbao/secrets/seal-token"
  key_name    = "nas-unseal"
  mount_path  = "transit/"
  tls_ca_cert = "/openbao/secrets/unseal-ca.crt"
}

# The API, behind Traefik (bao.greyrock.io), which terminates TLS. Traefik replaces any
# X-Forwarded-For a client sends, so trusting it from the apps network gives OpenBao the real
# client address, which the hosts' AppRoles are bound to. Requests from the apps network
# without the header (the snapshot job) are allowed. 172.16.9.0/24 is the subnet Docker gave the
# apps network (02-traefik); it changes only if that network is recreated.
listener "tcp" {
  address     = "0.0.0.0:8200"
  tls_disable = true

  x_forwarded_for_authorized_addrs   = "172.16.9.0/24"
  x_forwarded_for_reject_not_present = false

  telemetry {
    disallow_metrics = true
  }
}

# Metrics only, published on 10.1.20.12:9201 for Prometheus; every other request is refused.
listener "tcp" {
  address     = "0.0.0.0:9201"
  tls_disable = true

  telemetry {
    metrics_only                   = true
    unauthenticated_metrics_access = true
  }
}

telemetry {
  disable_hostname          = true
  prometheus_retention_time = "24h"
}

# Every request and response. openbao-audit-rotate (openbao.yaml) rotates the file nightly.
audit "file" "file" {
  description = "Every request and response, on the tank/apps dataset."
  options {
    file_path = "/openbao/audit/audit.log"
  }
}
