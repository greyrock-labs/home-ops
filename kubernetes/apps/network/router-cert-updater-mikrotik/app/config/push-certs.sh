#!/bin/sh
# Installs the RSA *.internal.greyrock.io certificate on office-gw and binds it
# to www-ssl. RouterOS is driven over SSH as the key-only `cert-updater` user;
# the PEM files go up over scp (SFTP) and are imported from the router's flash.
#
# Each certificate is imported under a name derived from the hash of the
# certificate and key, so "is this pair installed and bound?" is a name lookup
# and a re-run after a partial failure picks up where it stopped.

set -eu

CERT_FILE="${CERT_FILE:-/certs/tls.crt}"
HOST="${ROUTER_HOST:?set ROUTER_HOST}"
IDENTITY_FILE="${IDENTITY_FILE:-/credentials/private-key}"
KEY_FILE="${KEY_FILE:-/certs/tls.key}"
LOGIN="${ROUTER_USER:-cert-updater}"
URL="https://${HOST}/"
SSH_OPTS="-i /tmp/router-identity -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/script/known_hosts"

ros() {
    # Expanded locally on purpose: the argument is a RouterOS command line.
    # shellcheck disable=SC2029,SC2086
    ssh $SSH_OPTS "${LOGIN}@${HOST}" "$1"
}

serves_valid_tls() {
    wget -q --spider --timeout=30 "$URL"
}

cleanup() {
    rm -f /tmp/router-identity
}
trap cleanup EXIT INT TERM

[ -s "$CERT_FILE" ] || { echo "ERROR: no certificate in $CERT_FILE" >&2; exit 1; }
[ -s "$KEY_FILE" ] || { echo "ERROR: no private key in $KEY_FILE" >&2; exit 1; }
[ -s "$IDENTITY_FILE" ] || { echo "ERROR: no SSH identity in $IDENTITY_FILE" >&2; exit 1; }

cp "$IDENTITY_FILE" /tmp/router-identity
chmod 600 /tmp/router-identity

hash=$(cat "$CERT_FILE" "$KEY_FILE" | sha256sum | cut -c1-12)
BASE="cert-updater-${hash}"
# RouterOS names the certificates in an imported PEM <file-name>_0, _1, ...
# in file order; cert-manager writes the leaf first.
LEAF="${BASE}.crt_0"

bound=$(ros ':put [/ip service get [find name="www-ssl"] certificate]' | tr -d '\r')
if [ "$bound" = "$LEAF" ]; then
    serves_valid_tls || { echo "ERROR: $URL did not validate" >&2; exit 1; }
    echo "www-ssl already uses $LEAF and validates; nothing to do."
    exit 0
fi
echo "www-ssl uses '${bound}'; installing ${LEAF}."

have=$(ros ":put [:len [/certificate find where name=\"${LEAF}\" private-key]]" | tr -d '\r')
if [ "$have" != "1" ]; then
    # shellcheck disable=SC2086
    scp $SSH_OPTS "$CERT_FILE" "${LOGIN}@${HOST}:${BASE}.crt"
    # shellcheck disable=SC2086
    scp $SSH_OPTS "$KEY_FILE" "${LOGIN}@${HOST}:${BASE}.key"
    ros "/certificate import file-name=\"${BASE}.crt\" passphrase=\"\"; /certificate import file-name=\"${BASE}.key\" passphrase=\"\""
    have=$(ros ":put [:len [/certificate find where name=\"${LEAF}\" private-key]]" | tr -d '\r')
    [ "$have" = "1" ] || { echo "ERROR: ${LEAF} was not imported with its private key" >&2; exit 1; }
fi

ros "/ip service set [find name=\"www-ssl\"] certificate=\"${LEAF}\""

# Remove the leaves earlier runs of this job imported, and any upload the
# import left behind. CA certificates are never removed: RouterOS skips
# importing a certificate already in the store, so the intermediate this leaf
# chains through may sit under another name, and www-ssl serves the chain from
# the store. RouterOS reports script errors but ssh still exits 0, so the
# result is checked by counting afterwards.
OLD_LEAVES="name~\"^cert-updater-.*\\\\.crt_0\\\$\" and name!=\"${LEAF}\""
ros "/certificate remove [find where ${OLD_LEAVES}]; /file remove [find where name~\"^cert-updater-\"]"
left=$(ros ":put [:len [/certificate find where ${OLD_LEAVES}]]" | tr -d '\r')
[ "$left" = "0" ] || { echo "ERROR: ${left} old certificate(s) could not be removed" >&2; exit 1; }

attempt=1
while [ "$attempt" -le 6 ]; do
    if serves_valid_tls; then
        echo "office-gw is serving ${LEAF} and it validates."
        exit 0
    fi
    sleep 5
    attempt=$((attempt + 1))
done

echo "ERROR: $URL did not validate after binding ${LEAF}" >&2
exit 1
