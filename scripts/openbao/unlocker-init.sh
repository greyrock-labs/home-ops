#!/usr/bin/env bash
# Initialises the unlocker once (README.md, "Initialise"). Runs on the unlocker's host as root:
#   ssh dns-01.internal.greyrock.io sudo bash -s < scripts/openbao/unlocker-init.sh
# Every secret it makes goes into /run/openbao-unseal-init (tmpfs, root only), never to
# stdout; the owner copies each into the OpenBao vault in 1Password, then the directory is
# removed:
#   init.json            the recovery key and root token
#   nas-unseal.backup    the transit backup of nas-unseal
#   seal-token.json      the NAS seal's orphan periodic token
#   check.ciphertext     not secret: a known plaintext encrypted with nas-unseal, for
#                        unlocker-restore-check.sh
set -euo pipefail
umask 077

container=${CONTAINER:-openbao-unseal}
addr=${UNLOCKER_ADDR:-https://10.1.20.23:8200}
out=${OUT_DIR:-/run/openbao-unseal-init}
docker=${DOCKER:-docker}

# Local to the host; the certificate's CA is not on it. stdin is /dev/null unless a call
# passes -i: with `bash -s` the script itself arrives on stdin.
bao() {
  local stdin=(/dev/null)
  if [[ $1 == -i ]]; then
    stdin=(/dev/stdin)
    shift
  fi
  "$docker" exec -i -e BAO_ADDR="$addr" -e BAO_SKIP_VERIFY=true -e BAO_TOKEN "$container" \
    bao "$@" <"${stdin[0]}"
}

# init -status: 0 initialised, 2 not, anything else an error.
rc=0
BAO_TOKEN='' bao operator init -status >/dev/null || rc=$?
case $rc in
  2) ;;
  0) echo "the unlocker is already initialised; nothing to do" >&2; exit 1 ;;
  *) echo "cannot read the unlocker's init status (exit $rc)" >&2; exit 1 ;;
esac

mkdir -m 700 "$out" 2>/dev/null || chmod 700 "$out"
[[ ! -e "$out/init.json" ]] || { echo "$out/init.json exists; already initialised?" >&2; exit 1; }

BAO_TOKEN='' bao operator init -recovery-shares=1 -recovery-threshold=1 -format=json >"$out/init.json"
BAO_TOKEN=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["root_token"])' "$out/init.json")
export BAO_TOKEN
echo "initialised"

for _ in $(seq 30); do
  bao status >/dev/null 2>&1 && break
  sleep 1
done
bao status >/dev/null
echo "unsealed"

bao secrets enable transit >/dev/null
bao write -f transit/keys/nas-unseal exportable=true allow_plaintext_backup=true >/dev/null
echo "transit key nas-unseal created (exportable, plaintext backup allowed)"

bao read -field=backup transit/backup/nas-unseal >"$out/nas-unseal.backup"
echo "backup written"

bao -i policy write nas-unseal - >/dev/null <<'EOF'
path "transit/encrypt/nas-unseal" {
  capabilities = ["update"]
}

path "transit/decrypt/nas-unseal" {
  capabilities = ["update"]
}

path "auth/token/renew-self" {
  capabilities = ["update"]
}
EOF
echo "policy nas-unseal written"

bao token create -orphan -no-default-policy -policy=nas-unseal -period=768h \
  -display-name=nas-unseal -format=json >"$out/seal-token.json"
echo "seal token created"

# "unlocker restore check", base64.
bao write -field=ciphertext transit/encrypt/nas-unseal plaintext=dW5sb2NrZXIgcmVzdG9yZSBjaGVjaw== \
  >"$out/check.ciphertext"
echo "check ciphertext written"

cd "$out" && sha256sum init.json nas-unseal.backup seal-token.json
