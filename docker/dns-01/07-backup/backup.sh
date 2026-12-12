#!/bin/sh
# Nightly Technitium backup: takes everything that lives only in this server
# (settings, auth, cluster config, zones, allowed/blocked zones, apps; no logs,
# query log database, stats or block list caches), encrypts it with age and uploads it to R2.
# After each upload it writes a timestamp for node-exporter's textfile
# collector; Prometheus alerts (TechnitiumBackupMissing) when it grows stale.
set -eu

run() {
  work="$(mktemp -d)"
  trap 'rm -rf -- "${work}"' EXIT
  object="dns-01-$(date -u +%Y%m%dT%H%M%SZ).zip.age"

  curl -fsS -m 300 -o "${work}/backup.zip" \
    --resolve dns-01.greyrock.io:443:10.1.20.23 \
    -H "Authorization: Bearer ${TECHNITIUM_TOKEN}" \
    "https://dns-01.greyrock.io/api/settings/backup?authConfig=true&clusterConfig=true&webServiceSettings=true&dnsSettings=true&logSettings=true&zones=true&allowedZones=true&blockedZones=true&apps=true"
  # apps=true copies each app's whole folder: drop the query log database
  # (every query on the network) and the block list caches (downloaded again).
  zip -dq "${work}/backup.zip" 'apps/Query Logs (Sqlite)/querylogs.db*' 'apps/Advanced Blocking/blocklists/*'
  unzip -tq "${work}/backup.zip" >/dev/null

  age --encrypt --recipient "${AGE_RECIPIENT}" -o "${work}/${object}" "${work}/backup.zip"
  rclone copyto "${work}/${object}" "r2:${R2_BUCKET}/${object}"

  size="$(stat -c %s "${work}/backup.zip")"
  {
    echo '# HELP technitium_backup_last_success_timestamp_seconds Time of the last Technitium backup uploaded to R2.'
    echo '# TYPE technitium_backup_last_success_timestamp_seconds gauge'
    echo "technitium_backup_last_success_timestamp_seconds $(date +%s)"
    echo '# HELP technitium_backup_last_size_bytes Size of the last Technitium backup before encryption.'
    echo '# TYPE technitium_backup_last_size_bytes gauge'
    echo "technitium_backup_last_size_bytes ${size}"
  } > /metrics/technitium_backup.prom.tmp
  mv /metrics/technitium_backup.prom.tmp /metrics/technitium_backup.prom
  echo "uploaded ${object} (${size} bytes)"
}

# `backup.sh now` runs once (for testing); otherwise run every night at
# 08:15 UTC (03:15 or 04:15 Eastern, clear of the Tuesday 04:00 reboot window).
if [ "${1:-}" = now ]; then
  run
  exit
fi
while :; do
  now="$(date -u +%s)"
  next="$(date -u -d "$(date -u +%Y-%m-%d) 08:15:00" +%s)"
  [ "${next}" -gt "${now}" ] || next=$((next + 86400))
  sleep $((next - now))
  ( run ) || echo "backup failed" >&2
done
