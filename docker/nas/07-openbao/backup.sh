#!/bin/sh
# Nightly OpenBao backup: takes a Raft snapshot of the NAS OpenBao, encrypts it with age and
# uploads it to R2. The snapshot is still sealed by nas-unseal: restoring it needs the unlocker
# or the break-glass backup of that key (../README.md, "OpenBao").
# After each upload it writes a timestamp for node-exporter's textfile collector; Prometheus
# alerts (OpenBaoSnapshotMissing) when it grows stale. Each run also records when the
# unlocker's TLS certificate expires, which Prometheus cannot read itself: the unlocker's API
# admits only the NAS (OpenBaoUnlockerCertExpiring).
set -eu

token_file=/token/snapshot-token

snapshot() {
  work="$(mktemp -d)"
  trap 'rm -rf -- "${work}"' EXIT
  object="nas-$(date -u +%Y%m%dT%H%M%SZ).snap.age"
  token="$(cat "${token_file}")"

  # The token is periodic (768h); renewing it each night keeps it alive.
  curl -fsS -m 30 -o /dev/null -X POST -H "X-Vault-Token: ${token}" \
    "${BAO_ADDR}/v1/auth/token/renew-self"
  curl -fsS -m 300 -o "${work}/openbao.snap" -H "X-Vault-Token: ${token}" \
    "${BAO_ADDR}/v1/sys/storage/raft/snapshot"
  # A snapshot is a gzipped tar.
  gzip -t "${work}/openbao.snap"

  age --encrypt --recipient "${AGE_RECIPIENT}" -o "${work}/${object}" "${work}/openbao.snap"
  rclone copyto "${work}/${object}" "r2:${R2_BUCKET}/${object}"

  size="$(stat -c %s "${work}/openbao.snap")"
  {
    echo '# HELP openbao_snapshot_last_success_timestamp_seconds Time of the last OpenBao snapshot uploaded to R2.'
    echo '# TYPE openbao_snapshot_last_success_timestamp_seconds gauge'
    echo "openbao_snapshot_last_success_timestamp_seconds $(date +%s)"
    echo '# HELP openbao_snapshot_last_size_bytes Size of the last OpenBao snapshot before encryption.'
    echo '# TYPE openbao_snapshot_last_size_bytes gauge'
    echo "openbao_snapshot_last_size_bytes ${size}"
  } > /metrics/openbao_snapshot.prom.tmp
  mv /metrics/openbao_snapshot.prom.tmp /metrics/openbao_snapshot.prom
  echo "uploaded ${object} (${size} bytes)"
}

# The certificate the unlocker serves, verified against the pinned CA as the seal does.
unlocker_cert() {
  not_after="$(openssl s_client -connect "${UNLOCKER_ADDR}" -CAfile /unseal-ca.crt \
      -verify_return_error </dev/null 2>/dev/null |
    openssl x509 -noout -enddate -dateopt iso_8601 | sed 's/^notAfter=//; s/Z$//')"
  expiry="$(date -u -d "${not_after}" +%s)"
  {
    echo '# HELP openbao_unseal_tls_not_after_seconds When the OpenBao unlocker'"'"'s TLS certificate expires.'
    echo '# TYPE openbao_unseal_tls_not_after_seconds gauge'
    echo "openbao_unseal_tls_not_after_seconds ${expiry}"
  } > /metrics/openbao_unseal_tls.prom.tmp
  mv /metrics/openbao_unseal_tls.prom.tmp /metrics/openbao_unseal_tls.prom
  echo "unlocker certificate valid until ${not_after} UTC"
}

run() {
  ( unlocker_cert ) || echo "unlocker certificate check failed" >&2
  snapshot
}

# `backup.sh now` runs once (for testing); otherwise run every night at 08:45 UTC (03:45 or
# 04:45 Eastern, after the Technitium backup).
if [ "${1:-}" = now ]; then
  run
  exit
fi
while :; do
  now="$(date -u +%s)"
  next="$(date -u -d "$(date -u +%Y-%m-%d) 08:45:00" +%s)"
  [ "${next}" -gt "${now}" ] || next=$((next + 86400))
  sleep $((next - now))
  ( run ) || echo "backup failed" >&2
done
