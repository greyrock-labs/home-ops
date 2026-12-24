#!/usr/bin/env bash
# Proves a nas-unseal backup rebuilds the unlocker's key (README.md, "Restore check"): restores
# the backup on stdin into a throwaway OpenBao dev server (podman, no network, removed
# afterwards) and decrypts a ciphertext the unlocker made of "unlocker restore check":
#   op document get 'Unlocker dns-01 - nas-unseal backup' --vault OpenBao |
#     scripts/openbao/unlocker-restore-check.sh "$(cat check.ciphertext)"
# Prints no key material.
set -euo pipefail

[[ $# -eq 1 ]] || { sed -n '2,7p' "$0" >&2; exit 2; }
ciphertext=$1
repo=$(cd "$(dirname "$0")/../.." && pwd)
# The version of the `bao` in .mise.toml, which Renovate updates.
version=$(sed -n 's/^openbao = "\(.*\)"$/\1/p' "$repo/.mise.toml")
[[ -n $version ]] || { echo "no openbao version in .mise.toml" >&2; exit 1; }
image=ghcr.io/openbao/openbao:$version
name=openbao-restore-check-$$

podman run -d --rm --name "$name" --network none -e BAO_DEV_ROOT_TOKEN_ID=check "$image" \
  server -dev >/dev/null
trap 'podman rm -f "$name" >/dev/null 2>&1' EXIT

bao() {
  podman exec -i -e BAO_ADDR=http://127.0.0.1:8200 -e BAO_TOKEN=check "$name" bao "$@"
}

for _ in $(seq 30); do
  bao status </dev/null >/dev/null 2>&1 && break
  sleep 1
done

bao secrets enable transit </dev/null >/dev/null
bao write transit/restore/nas-unseal backup=- >/dev/null
plaintext=$(bao write -field=plaintext transit/decrypt/nas-unseal ciphertext="$ciphertext" \
  </dev/null | base64 -d)

if [[ $plaintext == "unlocker restore check" ]]; then
  echo "ok: the restored nas-unseal decrypts the unlocker's ciphertext ($image)"
else
  echo "FAILED: the restored key did not decrypt the ciphertext" >&2
  exit 1
fi
