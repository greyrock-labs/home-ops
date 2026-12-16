#!/usr/bin/env bash
# Makes the unlocker's key material in the current directory (see README.md):
#   unlocker-keys.sh ca                  private CA, valid 20 years: unseal-ca.key, unseal-ca.crt
#   unlocker-keys.sh cert <host> <addr>  certificate signed by that CA, valid 10 years, with
#                                        <host>.internal.greyrock.io and <addr> as SANs:
#                                        <host>-unseal.key, <host>-unseal.crt
#   unlocker-keys.sh static-key <host>   the static seal key, 32 random bytes as hex:
#                                        <host>-static.key
# Run it in a directory nobody else can read (a fresh mktemp -d on a tmpfs), never in the
# repository. It prints no key material.
set -euo pipefail
umask 077

usage() {
  sed -n '2,10p' "$0" >&2
  exit 2
}

[[ $# -ge 1 ]] || usage

case "$1" in
  ca)
    [[ $# -eq 1 ]] || usage
    [[ ! -e unseal-ca.key ]] || { echo "unseal-ca.key exists; not overwriting" >&2; exit 1; }
    openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
      -keyout unseal-ca.key -out unseal-ca.crt -days 7300 -subj "/CN=OpenBao unseal CA" \
      -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
      -addext "keyUsage=critical,keyCertSign,cRLSign" 2>/dev/null
    chmod 600 unseal-ca.key
    ;;
  cert)
    [[ $# -eq 3 ]] || usage
    host=$2 addr=$3
    [[ -r unseal-ca.key && -r unseal-ca.crt ]] || { echo "unseal-ca.key and unseal-ca.crt must be here" >&2; exit 1; }
    # The re-issue command in docs/plan.md and README.md, unchanged.
    openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
      -keyout "$host-unseal.key" -subj "/CN=$host.internal.greyrock.io" \
      -addext "subjectAltName=DNS:$host.internal.greyrock.io,IP:$addr" 2>/dev/null |
      openssl x509 -req -CA unseal-ca.crt -CAkey unseal-ca.key -CAcreateserial \
        -days 3650 -copy_extensions copy -out "$host-unseal.crt" 2>/dev/null
    chmod 600 "$host-unseal.key"
    openssl verify -CAfile unseal-ca.crt "$host-unseal.crt" >/dev/null
    ;;
  static-key)
    [[ $# -eq 2 ]] || usage
    host=$2
    [[ ! -e "$host-static.key" ]] || { echo "$host-static.key exists; not overwriting" >&2; exit 1; }
    # No trailing newline: OpenBao rejects the key otherwise.
    openssl rand -hex 32 | tr -d '\n' >"$host-static.key"
    chmod 600 "$host-static.key"
    ;;
  *)
    usage
    ;;
esac
