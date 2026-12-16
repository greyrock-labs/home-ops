#!/usr/bin/env bash
# Restore drill (README.md, "Restore drill"): restores a decrypted Raft snapshot of the NAS
# OpenBao into a throwaway OpenBao on the NAS that unseals through the unlocker, proves it
# holds the real data, then removes it. Runs on the NAS as root:
#   ssh nas.internal.greyrock.io sudo bash -s < scripts/openbao/nas-restore-check.sh
# The snapshot must be at $SNAPSHOT (default /run/openbao-restore.snap, root only); it is
# deleted afterwards. The throwaway instance's own recovery key and root token stay in a tmpfs
# directory and are deleted with it. Nothing secret goes to stdout.
set -euo pipefail
umask 077

snapshot=${SNAPSHOT:-/run/openbao-restore.snap}
secrets=${SECRETS_DIR:-/home/truenas_admin/.config/openbao}
token_file=${TOKEN_FILE:-/mnt/tank/apps/openbao/backup/snapshot-token}
name=openbao-restore-check
docker=${DOCKER:-docker}

[[ -s $snapshot ]] || { echo "$snapshot is missing or empty" >&2; exit 1; }
gzip -t "$snapshot" || { echo "$snapshot is not a snapshot (gzip)" >&2; exit 1; }
! "$docker" container inspect "$name" >/dev/null 2>&1 || { echo "$name exists" >&2; exit 1; }

# The same image as the running OpenBao.
image=$("$docker" inspect openbao --format '{{.Config.Image}}')
work=$(mktemp -d -p /run openbao-restore.XXXXXX)
cleanup() {
  local rc=$?
  if [[ $rc != 0 ]]; then
    echo "failed (exit $rc); the throwaway instance's log:" >&2
    "$docker" logs --tail 60 "$name" 2>&1 | cut -c1-300 >&2 || true
  fi
  "$docker" rm -f "$name" >/dev/null 2>&1 || true
  rm -rf -- "$work" "$snapshot"
}
trap cleanup EXIT

mkdir "$work/data" "$work/audit" "$work/config"
cp "$snapshot" "$work/snapshot"
chown 100:1000 "$work/data" "$work/audit" "$work/snapshot"
chmod 755 "$work" "$work/config"

# The NAS seal, unchanged; loopback only, so nothing but this script reaches it. The audit
# stanza is copied from the running OpenBao's config: after a restore, OpenBao refuses to
# unseal when a declared audit device differs from the restored audit table, even in its
# description.
cat >"$work/config/config.hcl" <<'EOF'
api_addr     = "http://127.0.0.1:8200"
cluster_addr = "https://127.0.0.1:8201"

storage "raft" {
  node_id = "nas"
  path    = "/openbao/file"
}

seal "transit" {
  address     = "https://10.1.20.23:8200"
  token       = "file:///openbao/secrets/seal-token"
  key_name    = "nas-unseal"
  mount_path  = "transit/"
  tls_ca_cert = "/openbao/secrets/unseal-ca.crt"
}

listener "tcp" {
  address     = "127.0.0.1:8200"
  tls_disable = true
}
EOF
"$docker" exec openbao cat /openbao/config/config.hcl |
  awk '/^audit /,/^}/' >>"$work/config/config.hcl"
grep -q '^audit ' "$work/config/config.hcl" || { echo "no audit stanza in the running config" >&2; exit 1; }
chmod 644 "$work/config/config.hcl"

"$docker" run -d --name "$name" \
  -v "$work/config/config.hcl:/openbao/config/config.hcl:ro" \
  -v "$secrets:/openbao/secrets:ro" \
  -v "$work/data:/openbao/file" \
  -v "$work/audit:/openbao/audit" \
  -v "$work/snapshot:/openbao/snapshot:ro" \
  "$image" bao server -config=/openbao/config/config.hcl >/dev/null
echo "throwaway OpenBao started ($image)"

bao() {
  "$docker" exec -e BAO_ADDR=http://127.0.0.1:8200 -e BAO_TOKEN "$name" bao "$@" </dev/null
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
BAO_TOKEN=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["root_token"])' "$work/init.json")
export BAO_TOKEN
wait_ready
echo "initialised and unsealed through the unlocker"

bao operator raft snapshot restore -force /openbao/snapshot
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
