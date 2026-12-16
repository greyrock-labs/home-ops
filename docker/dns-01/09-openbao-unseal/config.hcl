# The unlocker: a small OpenBao that holds only the transit key nas-unseal, which the NAS
# OpenBao unseals with (README.md, "OpenBao unlocker"). It unseals itself from the static
# key file the dns playbook places in /var/opt/openbao-unseal.
api_addr     = "https://10.1.20.23:8200"
cluster_addr = "https://10.1.20.23:8201"
ui           = false

# One Raft node; 8201, its cluster port, stays closed in firewalld.
storage "raft" {
  node_id = "dns-01"
  path    = "/openbao/file"
}

seal "static" {
  current_key_id = "dns-01-1"
  current_key    = "file:///openbao/secrets/static.key"
}

# The API, for the NAS only (firewalld); the seal connects by address.
listener "tcp" {
  address       = "10.1.20.23:8200"
  tls_cert_file = "/openbao/secrets/tls.crt"
  tls_key_file  = "/openbao/secrets/tls.key"

  telemetry {
    disallow_metrics = true
  }
}

# Metrics only, for Prometheus on the cluster nodes (firewalld); every other request is refused.
listener "tcp" {
  address     = "10.1.20.23:9201"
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
