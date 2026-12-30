#!/usr/bin/env bash
# The owner's logins on the NAS OpenBao: the owner policy, OIDC through Pocket ID and a userpass
# fallback (`setup`), then the root token revoked once both logins work (`revoke-root`).
# Run by the owner on the workstation, from the repository root:
#   scripts/openbao/nas-owner-login.sh setup
#   scripts/openbao/nas-owner-login.sh revoke-root   (after logging in with OIDC; checks both logins)
# The root token (until it is revoked) comes from `NAS OpenBao - init`, otherwise `setup` uses
# the owner's own login, and the userpass password comes from
# `NAS OpenBao - userpass` in the owner's `OpenBao` vault, read with the owner's own `op`; the
# OIDC client secret from the Secret the Pocket ID operator writes. Nothing secret is printed or
# passed on a command line. See README.md, "Owner logins".
set -euo pipefail

export BAO_ADDR=https://bao.greyrock.io
issuer=https://auth.greyrock.io
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
# bao is pinned in the repository's .mise.toml, which mise reads only from inside it.
bao() { mise -C "$repo" x -- bao "$@"; }

root_token() {
  op document get "NAS OpenBao - init" --vault OpenBao |
    python3 -c 'import json, sys; print(json.load(sys.stdin)["root_token"])'
}

# `setup` runs with the owner's own login (~/.vault-token, from `bao login`) when it carries the
# owner policy, which is how it is rerun once the root token is revoked; otherwise, and for
# `revoke-root`, with the root token.
owner_login() {
  env -u BAO_TOKEN bao token lookup -format=json 2>/dev/null |
    python3 -c 'import json, sys; sys.exit("owner" not in json.load(sys.stdin)["data"]["policies"])' 2>/dev/null
}
if [ "${1:-}" = setup ] && owner_login; then
  unset BAO_TOKEN
else
  BAO_TOKEN=$(root_token)
  export BAO_TOKEN
  if ! bao token lookup >/dev/null 2>&1; then
    echo "the root token from 'NAS OpenBao - init' is refused (revoked already?): log in as the owner first (README.md, \"Owner logins\") and rerun" >&2
    exit 1
  fi
fi

enabled() { bao auth list -format=json | python3 -c 'import json, sys; sys.exit(sys.argv[1] + "/" not in json.load(sys.stdin))' "$1"; }

case "${1:-}" in
setup)
  bao policy write owner "$here/policies/owner.hcl"

  enabled oidc || bao auth enable oidc
  # unauth listing puts OIDC first on the UI login page; token and userpass sit under "Other"
  bao auth tune -listing-visibility=unauth oidc/ >/dev/null
  client_id=$(kubectl -n auth get secret openbao-oidc-credentials -o jsonpath='{.data.client_id}' | base64 -d)
  kubectl -n auth get secret openbao-oidc-credentials -o jsonpath='{.data.client_secret}' | base64 -d |
    bao write auth/oidc/config \
      oidc_discovery_url="$issuer" \
      bound_issuer="$issuer" \
      oidc_client_id="$client_id" \
      oidc_client_secret=- \
      jwt_supported_algs=RS256 \
      default_role=owner >/dev/null
  # Pocket ID releases openbao_role (a custom claim of the openbao-admins group) only to members
  # of that group, which the client is limited to (oidc-openbao.yaml).
  # Two roles, the same check and policy: `owner` for the UI (the default role), `owner-cli`
  # for `bao login`, which must be a direct-callback role (no localhost redirect to register on
  # the client). The CLI's direct callback always carries a port (`:443`);
  # OpenBao compares redirects as strings, so that form is listed too.
  # Initial token lifetime: 12h for the CLI, 1h for the UI.
  # role MODE TOKEN_TTL REDIRECT_URI...
  role() {
    python3 - "$@" <<'PY'
import json, sys
mode, ttl, *uris = sys.argv[1:]
role = {
    "role_type": "oidc",
    "user_claim": "preferred_username",
    "oidc_scopes": ["profile", "email", "groups"],
    "bound_claims": {"openbao_role": "owner"},
    "allowed_redirect_uris": uris,
    "callback_mode": mode,
    "token_policies": ["owner"],
    "token_ttl": ttl,
    "token_max_ttl": "12h",
}
print(json.dumps(role))
PY
  }
  role client 1h https://bao.greyrock.io/ui/vault/auth/oidc/oidc/callback |
    bao write auth/oidc/role/owner - >/dev/null
  role direct 12h https://bao.greyrock.io/v1/auth/oidc/oidc/callback \
    https://bao.greyrock.io:443/v1/auth/oidc/oidc/callback |
    bao write auth/oidc/role/owner-cli - >/dev/null

  enabled userpass || bao auth enable userpass
  op read "op://OpenBao/NAS OpenBao - userpass/password" | tr -d '\n' |
    bao write auth/userpass/users/todd password=- token_policies=owner token_ttl=1h token_max_ttl=12h >/dev/null

  echo "owner policy, oidc (roles owner, owner-cli) and userpass (user todd) are set up; test both logins"
  ;;
revoke-root)
  # Both logins must work first. userpass: log in here and check the policy. OIDC: the token
  # the owner's last `bao login -method=oidc` left in ~/.vault-token must be an OIDC token
  # with the owner policy.
  has_owner='import json, sys; d = json.load(sys.stdin); d = d.get("auth") or d["data"]; sys.exit("owner" not in d["policies"] or not sys.argv[1] in d.get("path", sys.argv[1]))'
  up=$(op read "op://OpenBao/NAS OpenBao - userpass/password" | tr -d '\n' |
    BAO_TOKEN='' bao write -format=json auth/userpass/login/todd password=-) ||
    { echo "userpass login as todd failed: run setup first" >&2; exit 1; }
  printf '%s' "$up" | python3 -c "$has_owner" auth/userpass/ ||
    { echo "the userpass login does not carry the owner policy" >&2; exit 1; }
  BAO_TOKEN=$(printf '%s' "$up" | python3 -c 'import json, sys; print(json.load(sys.stdin)["auth"]["client_token"])') \
    bao token revoke -self >/dev/null
  stored=$(env -u BAO_TOKEN mise -C "$repo" x -- bao token lookup -format=json 2>/dev/null) || stored='{}'
  printf '%s' "$stored" | python3 -c "$has_owner" auth/oidc/ 2>/dev/null ||
    { echo "log in with OIDC first (README.md, \"Owner logins\"): the stored token is not an OIDC login with the owner policy" >&2; exit 1; }
  echo "both logins verified; revoking the root token"
  bao token revoke -self
  if bao token lookup >/dev/null 2>&1; then
    echo "the root token still works after revoke" >&2
    exit 1
  fi
  echo "root token revoked; a new one comes from the recovery key (bao operator generate-root)"
  ;;
*)
  echo "usage: $0 setup|revoke-root" >&2
  exit 2
  ;;
esac
