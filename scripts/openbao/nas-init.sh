#!/usr/bin/env bash
# Initialises the NAS OpenBao once (README.md, "Initialising the NAS OpenBao"). Runs on the NAS
# as root:
#   ssh nas.internal.greyrock.io sudo bash -s < scripts/openbao/nas-init.sh
# It unseals itself through the unlocker (seal "transit"), so init returns recovery keys, not
# unseal keys. Secrets never go to stdout:
#   /run/openbao-init/init.json   (tmpfs, root only) the recovery key and root token; the owner
#                                 copies it into the OpenBao vault in 1Password, then the
#                                 directory is removed
#   /mnt/tank/apps/openbao/backup/snapshot-token
#                                 the snapshot job's token (snapshot read and renew-self only);
#                                 it never leaves the NAS
set -euo pipefail
umask 077

container=${CONTAINER:-openbao}
out=${OUT_DIR:-/run/openbao-init}
token_dir=${TOKEN_DIR:-/mnt/tank/apps/openbao/backup}
docker=${DOCKER:-docker}

# stdin is /dev/null unless a call passes -i: with `bash -s` the script itself arrives on stdin.
bao() {
  local stdin=(/dev/null)
  if [[ $1 == -i ]]; then
    stdin=(/dev/stdin)
    shift
  fi
  "$docker" exec -i -e BAO_ADDR=http://127.0.0.1:8200 -e BAO_TOKEN "$container" \
    bao "$@" <"${stdin[0]}"
}

[[ -d $token_dir ]] || { echo "$token_dir is missing (the dataset step makes it)" >&2; exit 1; }
[[ ! -e $token_dir/snapshot-token ]] || { echo "$token_dir/snapshot-token exists" >&2; exit 1; }

# init -status: 0 initialised, 2 not, anything else an error. An initialised OpenBao whose
# init.json is still in $out is a run that stopped after init: it carries on from there.
rc=0
BAO_TOKEN='' bao operator init -status >/dev/null || rc=$?
case $rc in
  2)
    mkdir -m 700 "$out" 2>/dev/null || chmod 700 "$out"
    [[ ! -e "$out/init.json" ]] || { echo "$out/init.json exists, but OpenBao is not initialised" >&2; exit 1; }
    BAO_TOKEN='' bao operator init -recovery-shares=1 -recovery-threshold=1 -format=json >"$out/init.json"
    echo "initialised"
    ;;
  0)
    [[ -s "$out/init.json" ]] || { echo "OpenBao is already initialised; nothing to do" >&2; exit 1; }
    echo "already initialised; carrying on with $out/init.json"
    ;;
  *) echo "cannot read OpenBao's init status (exit $rc)" >&2; exit 1 ;;
esac
BAO_TOKEN=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["root_token"])' "$out/init.json")
export BAO_TOKEN

# The seal unseals it through the unlocker right after init.
for _ in $(seq 30); do
  bao status >/dev/null 2>&1 && break
  sleep 1
done
bao status >/dev/null
echo "unsealed through the unlocker"

# The audit device (config.hcl) is set up again just after the first unseal; until then every
# request fails with "error fetching salt", because OpenBao refuses what it cannot audit. The
# same check proves the root token belongs to this OpenBao before anything is written.
for _ in $(seq 30); do
  bao token lookup >/dev/null 2>&1 && break
  sleep 1
done
bao token lookup >/dev/null || {
  echo "the root token in $out/init.json is refused (left from another init?), or requests" >&2
  echo "are still not audited (OpenBao's log); nothing was written" >&2
  exit 1
}
echo "requests are audited; the root token works"

bao -i policy write openbao-snapshot - >/dev/null <<'EOF'
path "sys/storage/raft/snapshot" {
  capabilities = ["read"]
}

path "auth/token/renew-self" {
  capabilities = ["update"]
}
EOF
echo "policy openbao-snapshot written"

# Periodic, renewed by every nightly run (docker/nas/07-openbao/backup.sh).
bao token create -orphan -no-default-policy -policy=openbao-snapshot -period=768h \
  -display-name=openbao-snapshot -field=token >"$token_dir/snapshot-token"
chmod 400 "$token_dir/snapshot-token"
echo "snapshot token written to $token_dir/snapshot-token"

cd "$out" && sha256sum init.json
