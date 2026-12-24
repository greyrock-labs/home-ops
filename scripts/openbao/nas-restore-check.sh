#!/usr/bin/env bash
# Restore drill (README.md, "Restore drill"): restores a decrypted Raft snapshot of the NAS
# OpenBao into a throwaway OpenBao on the NAS that unseals through the unlocker, proves it
# holds the real data, then removes it. Runs on the NAS (NixOS) as root:
#   ssh nas.internal.greyrock.io sudo bash -s < scripts/openbao/nas-restore-check.sh
# The snapshot must be at $SNAPSHOT (default /run/openbao-restore.snap, root only); it is
# deleted afterwards. The throwaway instance's own recovery key and root token stay in a tmpfs
# directory and are deleted with it. Nothing secret goes to stdout.
set -euo pipefail
umask 077

snapshot=${SNAPSHOT:-/run/openbao-restore.snap}
secrets=${SECRETS_DIR:-/var/lib/openbao-seal}
token_file=${TOKEN_FILE:-/mnt/tank/apps/openbao/backup/snapshot-token}
unit=openbao-restore-check
# The real OpenBao has 10.1.25.21:8200 and 127.0.0.1:8201 on this host.
listen=127.0.0.1:18200
cluster=127.0.0.1:18201

[[ -s $snapshot ]] || { echo "$snapshot is missing or empty" >&2; exit 1; }
gzip -t "$snapshot" || { echo "$snapshot is not a snapshot (gzip)" >&2; exit 1; }
! systemctl is-active --quiet "$unit" || { echo "$unit is running" >&2; exit 1; }

# The same binary and configuration as the running OpenBao.
exec_start=$(systemctl show openbao -p ExecStart --value)
bin=$(grep -oE '/nix/store/[^ ;]+/bin/bao' <<<"$exec_start" | head -n 1 || true)
running_config=$(sed -nE 's/.* -config[ =]([^ ;]+).*/\1/p' <<<"$exec_start")
[[ -x $bin && -r $running_config ]] || { echo "cannot find the running OpenBao's binary and configuration" >&2; exit 1; }

work=$(mktemp -d -p "${WORK_ROOT:-/run}" openbao-restore.XXXXXX)
cleanup() {
  local rc=$?
  if [[ $rc != 0 ]]; then
    echo "failed (exit $rc); the throwaway instance's log:" >&2
    journalctl -u "$unit" -n 60 --no-pager 2>&1 | cut -c1-300 >&2 || true
  fi
  systemctl stop "$unit" 2>/dev/null || true
  systemctl reset-failed "$unit" 2>/dev/null || true
  rm -rf -- "$work" "$snapshot"
}
trap cleanup EXIT

mkdir "$work/data" "$work/audit"

# The NAS seal, unchanged; loopback only, so nothing but this host reaches it. The audit
# device is the running configuration's: after a restore, OpenBao refuses to unseal when a
# declared audit device differs from the restored audit table, even in its description. Its
# path stays too, on a directory of the throwaway's own (BindPaths).
jq --arg listen "$listen" --arg cluster "$cluster" --arg data "$work/data" --arg secrets "$secrets" '
  if .audit then . else error("no audit device in the running configuration") end
  | {
      api_addr: "http://\($listen)",
      cluster_addr: "https://\($cluster)",
      storage: {raft: {node_id: "nas", path: $data}},
      seal: {transit: (.seal.transit + {
        token: "file://\($secrets)/seal-token",
        tls_ca_cert: "\($secrets)/unseal-ca.crt"
      })},
      listener: {tcp: {address: $listen, cluster_address: $cluster, tls_disable: true}},
      audit: .audit
    }' "$running_config" >"$work/config.json"

systemd-run --quiet --unit="$unit" -p BindPaths="$work/audit:/openbao/audit" -p PrivateTmp=yes \
  "$bin" server -config="$work/config.json"
echo "throwaway OpenBao started ($bin)"

bao() {
  BAO_ADDR=http://$listen "$bin" "$@" </dev/null
}

# Waits for an audited request with the current token (see nas-init.sh).
wait_ready() {
  for _ in $(seq 60); do
    bao token lookup >/dev/null 2>&1 && return
    sleep 1
  done
  bao token lookup >/dev/null
}

# status: 2 sealed or not initialised, 0 unsealed, 1 not answering yet.
for _ in $(seq 30); do
  rc=0; BAO_TOKEN='' bao status >/dev/null 2>&1 || rc=$?
  [[ $rc != 1 ]] && break
  sleep 1
done

BAO_TOKEN='' bao operator init -recovery-shares=1 -recovery-threshold=1 -format=json >"$work/init.json"
BAO_TOKEN=$(jq -r .root_token "$work/init.json")
export BAO_TOKEN
wait_ready
echo "initialised and unsealed through the unlocker"

bao operator raft snapshot restore -force "$snapshot"
echo "snapshot restored"

# Unsealed again means the restored root key was unwrapped by nas-unseal on the unlocker.
for _ in $(seq 60); do
  BAO_TOKEN='' bao status >/dev/null 2>&1 && break
  sleep 1
done
BAO_TOKEN='' bao status >/dev/null
echo "unsealed with the restored data"

# The throwaway instance's own root token is gone with its data...
if bao token lookup >/dev/null 2>&1; then
  echo "the throwaway root token still works: the restore did not replace the data" >&2
  exit 1
fi
# ...and the snapshot job's token, which exists only in the NAS OpenBao, works.
BAO_TOKEN=$(cat "$token_file")
for _ in $(seq 30); do
  bao token renew >/dev/null 2>&1 && break
  sleep 1
done
bao token renew >/dev/null
echo "the snapshot job's token renews against the restored copy: it holds the NAS data"
echo "restore check passed; removing the throwaway instance"
