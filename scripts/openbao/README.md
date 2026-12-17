# OpenBao tooling

Scripts for the move from 1Password to OpenBao (`docs/plan.md`). The unlocker runs on dns-01
([docker/dns-01/README.md](../../docker/dns-01/README.md#openbao-unlocker)), the main OpenBao on
the NAS ([docker/nas/README.md](../../docker/nas/README.md#openbao)).

| Script | Runs on | Does |
| --- | --- | --- |
| `unlocker-keys.sh` | the owner's workstation | makes the unseal CA, the unlocker's certificate and its static seal key |
| `unlocker-init.sh` | the unlocker's host, as root | initialises the unlocker, creates `nas-unseal`, its backup, the seal policy and token |
| `unlocker-restore-check.sh` | the owner's workstation (podman) | proves a `nas-unseal` backup decrypts what the unlocker encrypted |
| `nas-init.sh` | the NAS, as root | initialises the NAS OpenBao and creates the snapshot job's token |
| `nas-restore-check.sh` | the NAS, as root | restores a snapshot into a throwaway OpenBao that unseals through the unlocker |
| `nas-owner-login.sh` | the owner's workstation | the owner policy, OIDC through Kanidm and userpass on the NAS OpenBao; then revokes the root token |
| `mapping.py` | the workstation | generates `mapping.yaml`: every 1Password value an automated consumer reads, and its `kv/` path and key |
| `host_policies.py` | the workstation, CI | generates `policies/host-<host>.hcl` from each host's `.doco-cd.yaml` |
| `apply.py` | the owner's workstation | applies the `kv/` mount, `policies/` and `roles/` to the NAS OpenBao; `plan` shows the changes first |
| `copy_items.py` | the owner's workstation | copies each mapped 1Password item into `kv/`, nothing on disk; `verify` compares by hash |
| `move_es.py` | the workstation | rewrites one namespace's ExternalSecrets from `onepassword-connect` to `openbao` by `mapping.yaml` (stage 7) |
| `inject.py` | the owner's workstation | the `op inject` of the Talos templates: replaces `kv:kv:<path>:<key>` with values from OpenBao |

None of them prints key material or a secret value. Everything they make that is secret goes only into the
`OpenBao` vault in the owner's 1Password, which no service account can read, never into the
repository or a log.

## Break-glass items

Documents in the `OpenBao` vault:

| Item | File | What |
| --- | --- | --- |
| `Unseal CA - key` | `unseal-ca.key` | the CA's private key, never on a host |
| `Unseal CA - certificate` | `unseal-ca.crt` | the CA the NAS OpenBao pins (`tls_ca_cert`) |
| `Unlocker dns-01 - static key` | `static.key` | the unlocker's static seal key; the dns playbook installs it |
| `Unlocker dns-01 - TLS certificate` | `tls.crt` | the unlocker's certificate; the dns playbook installs it |
| `Unlocker dns-01 - TLS key` | `tls.key` | its private key; the dns playbook installs it |
| `Unlocker dns-01 - init` | `init.json` | the unlocker's recovery key and root token |
| `Unlocker dns-01 - nas-unseal backup` | `nas-unseal.backup` | the transit backup that rebuilds a lost unlocker |
| `Unlocker dns-01 - seal token` | `seal-token.json` | the NAS seal's token; the nas playbook installs it |
| `NAS OpenBao - init` | `init.json` | the NAS OpenBao's recovery key and first root token |
| `NAS OpenBao - userpass` | (password item) | the owner's userpass fallback login (user `todd`) |

## Making the CA, certificate and static key

Once, on the workstation, in a directory on a tmpfs that only you can read:

```sh
repo=~/src/greyrock-labs/home-ops
dir=$(mktemp -d -p "${XDG_RUNTIME_DIR:-/dev/shm}")
cd "$dir"
"$repo/scripts/openbao/unlocker-keys.sh" ca
"$repo/scripts/openbao/unlocker-keys.sh" cert dns-01 10.1.20.23
"$repo/scripts/openbao/unlocker-keys.sh" static-key dns-01
```

The CA is valid 20 years, the certificate 10, with `dns-01.internal.greyrock.io` and
`10.1.20.23` as SANs (the seal connects by address). The static key is 32 random bytes as 64
hex characters without a trailing newline: OpenBao refuses the file with one. Store the five
files as the documents above (`op document create <file> --vault OpenBao --title <item>`),
then delete the directory.

## Re-issuing the unlocker's certificate

Prometheus warns 90 days before it expires. A new certificate from the same CA leaves the NAS
seal config unchanged. Restore the CA into a temporary directory, sign, store, install:

```sh
umask 077
repo=~/src/greyrock-labs/home-ops
dir=$(mktemp -d -p "${XDG_RUNTIME_DIR:-/dev/shm}")
cd "$dir"
op document get 'Unseal CA - key' --vault OpenBao --out-file unseal-ca.key
op document get 'Unseal CA - certificate' --vault OpenBao --out-file unseal-ca.crt
host=dns-01 addr=10.1.20.23
openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
  -keyout "$host-unseal.key" -subj "/CN=$host.internal.greyrock.io" \
  -addext "subjectAltName=DNS:$host.internal.greyrock.io,IP:$addr" |
  openssl x509 -req -CA unseal-ca.crt -CAkey unseal-ca.key -CAcreateserial \
    -days 3650 -copy_extensions copy -out "$host-unseal.crt"
chmod 600 "$host-unseal.key"
op document edit "Unlocker $host - TLS certificate" "$host-unseal.crt" --vault OpenBao
op document edit "Unlocker $host - TLS key" "$host-unseal.key" --vault OpenBao
cd "$repo" && rm -rf "$dir"
ansible-playbook -i ansible/dns/inventory.yaml ansible/dns/playbook.yaml -l "$host" --tags openbao-unseal
```

`unlocker-keys.sh cert` runs the same `openssl` pipeline. The playbook installs the new files
and restarts the unlocker, which reads them only at start.

## Initialising the unlocker

Once the stack runs (sealed, not initialised):

```sh
ssh dns-01.internal.greyrock.io sudo bash -s < scripts/openbao/unlocker-init.sh
```

It initialises with one recovery key, enables `transit`, creates `nas-unseal` with
`exportable=true` and `allow_plaintext_backup=true` (a key backs up only with both), takes its
backup, writes the `nas-unseal` policy (`transit/encrypt/nas-unseal`,
`transit/decrypt/nas-unseal`, `auth/token/renew-self`) and creates the seal token: orphan,
periodic at `768h` (the token mount's default maximum), only that policy. It prints the
SHA-256 of each secret file. The files are in `/run/openbao-unseal-init` on the host (tmpfs,
root only, gone at reboot): copy them into the vault straight from the host, compare the
hashes, then remove the directory.

The seal token lapses if nothing renews it for 768 hours: the NAS OpenBao renews it once it
uses it (stage 3).

## Restore check

Proves the `nas-unseal` backup rebuilds the key, in a throwaway dev server with no network:

```sh
op document get 'Unlocker dns-01 - nas-unseal backup' --vault OpenBao |
  scripts/openbao/unlocker-restore-check.sh "<ciphertext>"
```

`<ciphertext>` is one the unlocker made of `unlocker restore check` (`unlocker-init.sh` writes
it to `check.ciphertext`; it is not secret). For a later drill, make a new one in a shell on
dns-01: paste the root token from `Unlocker dns-01 - init` at the silent prompt (exported, so
`sudo` can pass it on), then encrypt:

```sh
read -rs BAO_TOKEN && export BAO_TOKEN
sudo --preserve-env=BAO_TOKEN docker exec -e BAO_ADDR=https://10.1.20.23:8200 \
  -e BAO_SKIP_VERIFY=true -e BAO_TOKEN openbao-unseal \
  bao write -field=ciphertext transit/encrypt/nas-unseal plaintext=dW5sb2NrZXIgcmVzdG9yZSBjaGVjaw==
unset BAO_TOKEN
```

It prints the ciphertext (`vault:v1:…`); pass it, quoted, as `<ciphertext>` above.

A rebuilt unlocker restores the backup the same way: `bao secrets enable transit`, then
`bao write transit/restore/nas-unseal backup=-` with the backup on stdin.

## Initialising the NAS OpenBao

Once the stack runs (sealed, not initialised) and the playbook has placed the seal files:

```sh
ssh nas.internal.greyrock.io sudo bash -s < scripts/openbao/nas-init.sh
```

It initialises with one recovery key; the seal then unseals OpenBao through the unlocker. The
audit device is set up again just after that first unseal, and until it is, OpenBao refuses
every request ("error fetching salt"), so the script waits for an audited request before going
on. A run that stopped after init carries on when it is run again, as long as `init.json` is
still in `/run/openbao-init`. It
writes the `openbao-snapshot` policy (`sys/storage/raft/snapshot` read, `auth/token/renew-self`)
and the snapshot job's token (orphan, periodic `768h`, only that policy) straight to
`/mnt/tank/apps/openbao/backup/snapshot-token`, where it stays. `init.json` goes to
`/run/openbao-init` (tmpfs, root only, gone at reboot) and the script prints its SHA-256. Copy it
into the vault straight from the NAS, compare the hashes, then remove the directory:

```sh
ssh nas.internal.greyrock.io sudo cat /run/openbao-init/init.json | op document create - --vault OpenBao --title 'NAS OpenBao - init' --file-name init.json >/dev/null
op document get 'NAS OpenBao - init' --vault OpenBao | sha256sum
ssh nas.internal.greyrock.io sudo rm -rf /run/openbao-init
```

The root token sets up the owner's logins (OIDC through Kanidm, a userpass fallback) and is
then revoked; a new one comes from the recovery key (`bao operator generate-root`).

If the snapshot token lapses (the NAS OpenBao or the job stopped for more than 768 hours),
`OpenBaoSnapshotMissing` fires; make a new one with the same `bao token create` line in
`nas-init.sh`, logged in as the owner, and write it to the same file.

## Owner logins

The owner logs in to the NAS OpenBao with OIDC through Kanidm, or with userpass when Kanidm is
down; both give the `owner` policy (`policies/owner.hcl`, everything). Then the root token is
revoked, and a new one is made only from the recovery key when needed
(`bao operator generate-root`).

- Kanidm: the OAuth2 client `openbao`
  (`kubernetes/apps/security/kanidm-operator/instance/oauth2-openbao.yaml`) releases tokens
  only to the `openbao_admins` group (`kanidm-provision`), with the claim
  `openbao_role: owner` that the OpenBao role requires. Kanidm signs with ES256 and allows
  `localhost` redirects only for public clients, so the CLI logs in with
  `callbackmode=direct` through `bao.greyrock.io`.
- `nas-owner-login.sh setup` writes the policy, `auth/oidc/config` (client secret from the
  `openbao-kanidm-oauth2-credentials` Secret, read from stdin), the roles `owner` and
  `owner-cli` (tokens 1h, at most 12h), and the userpass user `todd` (password from `NAS
  OpenBao - userpass`, read from stdin). It reads the root token from `NAS OpenBao - init`
  with the owner's `op`, so only the owner runs it. Running it again rewrites the same
  settings, for example after the client secret changes.
- Logins, from the repository (`bao` is pinned in `.mise.toml`); before `revoke-root`, OIDC
  last, since `revoke-root` checks the stored token is an OIDC login:

  ```sh
  op read "op://OpenBao/NAS OpenBao - userpass/password" | tr -d '\n' |
    mise x -- bao login -address=https://bao.greyrock.io -method=userpass username=todd password=-
  BAO_ADDR=https://bao.greyrock.io:443 mise x -- bao login -method=oidc role=owner-cli callbackmode=direct
  ```

  The OIDC login needs `BAO_ADDR` with the port: in direct mode the CLI ignores `-address`
  (it falls back to a `localhost` callback) and, without a port, builds
  `https://bao.greyrock.io:/v1/…`. The server answers a direct-mode login only for a role set
  to `callback_mode=direct`, which the UI cannot use: hence the UI's `owner` role (the default)
  and the CLI's `owner-cli`, with the same claim check and policy.

  OIDC in the UI does not work: the UI logs in through a popup that hands the result back with
  `window.opener.postMessage`, and Kanidm's `Cross-Origin-Opener-Policy: same-origin` cuts the
  popup off from its opener (`window.opener is null`; upstream openbao/openbao#4524, same-tab
  login #3251, both open). Kanidm is left as it is. In the UI, use the Token method with a
  token from the CLI login (`wl-copy < ~/.vault-token`), or userpass. The `owner` role stays
  for when the UI can use it.
- `nas-owner-login.sh revoke-root` first proves both logins: it logs in with userpass itself
  and checks the `owner` policy, and requires the token in `~/.vault-token` to be an OIDC
  login with `owner`. Then it revokes the root token and checks it is refused.

## Restore drill

Proves a snapshot in R2 restores: the newest object is decrypted on the workstation (the age
key is in `op://Docker/OpenBao Backups - age`), streamed to a root-only file in `/run` on the
NAS, and `nas-restore-check.sh` restores it into a throwaway OpenBao there with the NAS seal.
That instance unseals again only if `nas-unseal` on the unlocker unwraps the restored root key,
and the snapshot job's token, which exists only in the NAS OpenBao, must renew against it. The
script then removes the instance, its data and the snapshot file. In bash:

```sh
nas=nas.internal.greyrock.io bucket=r2:home-ops-openbao-backups
object=$(ssh $nas sudo docker exec openbao-backup rclone lsf "$bucket" 2>/dev/null | sort | tail -n 1)
ssh $nas sudo docker exec openbao-backup rclone cat "$bucket/$object" 2>/dev/null |
  age -d -i <(op read 'op://Docker/OpenBao Backups - age/password') |
  ssh $nas 'sudo sh -c "umask 077; cat > /run/openbao-restore.snap"'
ssh $nas sudo bash -s < scripts/openbao/nas-restore-check.sh
```

The key is post-quantum (`age1pq1…`), so `age` must be 1.3.0 or newer (`mise x age@1.4.0 -- age`).
A real recovery restores the same way into the rebuilt `openbao` container
(`bao operator raft snapshot restore -force`), logged in with a root token made from the
recovery key. Its `config.hcl` must declare the same audit device as the snapshot's, down to
the description: otherwise OpenBao seals itself right after the restore ("modifications to
audit devices are not allowed"). The drill copies the stanza from the running config for that
reason.

## Layout, policies and roles

`kv/` (KV v2, `max_versions=100`) is laid out by consumer (`docs/plan.md`, "Layout in
OpenBao"): `hosts/<host>/`, `shared/`, `cluster/`, `cluster-push/`, `ansible/<host>/`,
`workstation/` and `admin/`. `mapping.yaml` says where each 1Password value goes; it is
generated, never edited by hand:

```sh
scripts/openbao/mapping.py
```

It reads the `op://` references in `docker/*/.doco-cd.yaml` (a host already moved references
`kv:kv:<path>:<key>`, whose 1Password origin it reads back from the committed `mapping.yaml`, so
the mapping stays as copied), the playbooks' reads (rendered for each inventory host: the
`kv:kv:<path>:<key>` reference a task gives `inject.py` on stdin, read back the same way; an
`op read` in a playbook is refused), `kubernetes/talos/*.j2`, the ExternalSecrets and PushSecrets as
`flate build` renders them (HelmRelease values and components included; an ExternalSecret or
PushSecret already moved to the `openbao` store references `<path>` and a `property`, read
back through the committed `mapping.yaml` the same way), and a short list of
workstation values in the script. ExternalSecret items are looked up in the store's vaults in
its order (Kubernetes, then Infrastructure - Automation), so it lists the item titles of the
vaults through `op-sa` (titles only, five requests; `--titles` takes a saved list instead).
The rule that picks each path is in the script's docstring. Not mapped: the doco-cd
service-account tokens and the Connect credential, which end with 1Password, the owner's SSH
public key (committed as `ansible/todd.pub`), and any field no consumer reads (the backups' age private keys stay only in
1Password: an OpenBao backup cannot depend on OpenBao).

Policies, in `policies/`, one per consumer; the file name is the policy name:

| Policy | For | Grants |
| --- | --- | --- |
| `owner` | the owner's OIDC and userpass logins | everything |
| `host-<host>` | each Docker host's AppRole | read `kv/hosts/<host>/*` and each other path its `.doco-cd.yaml` references; generated by `host_policies.py` |
| `external-secrets` | Kubernetes role `external-secrets` | read `kv/cluster/*`; create, read and update `kv/cluster-push/*` and `kv/admin/kanidm-admin`, `kv/admin/kanidm-idm-admin`, data and metadata |
| `agent` | AppRole `claude-code`, Kubernetes role `hermes` | all of `kv/` but `kv/admin/`: write, soft-delete, undelete, read and list metadata; destroy and `kv/admin/` denied, no metadata changes |

A host policy must follow its `.doco-cd.yaml`: after changing a host's `external_secrets`, run
`scripts/openbao/host_policies.py` and commit the result; `host_policies.py --check` fails while
a policy is stale (the `Lint` workflow runs it), and refuses a reference to another host's
prefix, `kv/admin/` or `kv/ansible/`. While a host still uses `op://`, its references are
looked up in `mapping.yaml`.

Roles, in `roles/<method>/<name>.json`, each the body written to `auth/<method>/role/<name>`:

- `approle/<host>`: the seven Docker hosts with secrets; tokens 1h, at most 4h;
  `secret_id` without TTL or use limit, bound with the token to the address the host's requests
  arrive from (`secret_id_bound_cidrs`, `token_bound_cidrs`). OpenBao sees the real client
  address through Traefik's `X-Forwarded-For`. The NAS's own requests arrive from `10.1.25.21`
  (measured from the NAS's shell on 2026-12-16, and from a host-network container on
  2026-12-17); dns-01's from `10.1.20.23` and dns-02's from `10.1.20.25`, from the host network and
  from their `doco-cd_default` bridges alike (2026-12-17); the VPS hosts arrive with their tunnel
  addresses (resolver-01 from `10.254.53.2` and resolver-02 from `10.254.53.6`, from their `doco-cd_default` bridges, public-edge from `10.254.45.2` and fluxer from `10.254.46.2`, from their `edge` bridges, 2026-12-17). The `role_id` and `secret_id` are made and placed by each host's playbook in
  stage 6, and kept in `kv/admin/approle/<host>`: the `openbao-agent` tag of the nas, dns,
  dns-upstream, public-edge and fluxer playbooks ([docker/nas/README.md](../../docker/nas/README.md#doco-cd-and-openbao),
  [docker/dns-01/README.md](../../docker/dns-01/README.md#doco-cd-and-openbao),
  [docker/resolver-01/README.md](../../docker/resolver-01/README.md#doco-cd-and-openbao),
  [docker/resolver-02/README.md](../../docker/resolver-02/README.md#doco-cd-and-openbao),
  [docker/public-edge/README.md](../../docker/public-edge/README.md#doco-cd-and-openbao),
  [docker/fluxer/README.md](../../docker/fluxer/README.md#doco-cd-and-openbao)). From a
  bridge network a NAS container arrives from `172.16.9.1`, so the nas's agent and doco-cd use
  the host network; dns-01's, dns-02's, resolver-01's, resolver-02's, public-edge's and fluxer's stay on their bridge.
- `approle/claude-code`: Claude Code's login, policy `agent`, tokens 1h, at most 12h;
  `secret_id` without TTL, bound with the token to the owner's workstation (`10.1.10.15`) and
  desktop (`10.1.10.20`). A machine's `secret_id` is made with the owner's token and stored, with
  the `role_id`, in that machine's keyring, nothing printed:

  ```sh
  export BAO_ADDR=https://bao.greyrock.io
  mise x -- bao read -field=role_id auth/approle/role/claude-code/role-id |
    secret-tool store --label='OpenBao claude-code role_id' service openbao account claude-code-role-id
  mise x -- bao write -f -field=secret_id auth/approle/role/claude-code/secret-id |
    secret-tool store --label='OpenBao claude-code secret_id' service openbao account claude-code-secret-id
  ```

  The login and what an agent may do with it are in
  [.agents/instructions/openbao.instructions.md](../../.agents/instructions/openbao.instructions.md).
- `kubernetes/config.json`: the API server; `apply.py` adds the cluster's CA certificate from
  the `kube-root-ca.crt` configmap. No reviewer token is stored, so OpenBao reviews each client's
  own JWT, and each client's service account needs `system:auth-delegator` (stages 7 and 10).
- `kubernetes/external-secrets` (service account `external-secrets/external-secrets`) and
  `kubernetes/hermes` (`ai/hermes`, policy `agent`).

Applied with the owner's login, from the repository root; `plan` changes nothing and shows each
change as old -> new, each other step applies one part and then plans it again:

```sh
scripts/openbao/apply.py plan
scripts/openbao/apply.py kv
scripts/openbao/apply.py policies
scripts/openbao/apply.py roles
```

`apply.py` removes nothing: a live policy or role without a file is listed as kept, for the owner
to delete by hand. It reads the token from `BAO_TOKEN` or `~/.vault-token` and `BAO_ADDR`
(default `https://bao.greyrock.io`).

## Copying values

`copy_items.py` copies by `mapping.yaml`, one `op item get` per item (a file attachment costs one
`op read` more), the item kept in memory and written to its paths over HTTPS:

```sh
scripts/openbao/copy_items.py plan
scripts/openbao/copy_items.py copy
scripts/openbao/copy_items.py verify
```

`copy` writes a path only if it does not exist yet; an existing path is compared by hash and a
difference fails the run, never overwritten. The PushSecret targets
(`external_secrets_targets`) get `custom_metadata` `managed-by=external-secrets` once written or
found equal; a differing one stays unmarked, so External Secrets cannot replace it. Fields the
mapping leaves out are named, labels only. It reads 1Password through `op-sa` by default;
`--op op` uses the owner's own `op`, which authorizes once per shell while 1Password is
unlocked and does not spend the service accounts' daily requests (a full run is about 116).
`--from '<item>'` resumes a stopped run. `verify` reads both sides again and compares by
SHA-256; run it for a host's items before moving that host, since 1Password stays the source
until then and `copy` never overwrites a value changed there since.

## Moving ExternalSecrets

`move_es.py <namespace>` rewrites the ExternalSecrets in `kubernetes/apps/<namespace>/` that
use `onepassword-connect`, top-level ones and those in a HelmRelease's app-template values
(`values.externalSecrets.<name>`): the store becomes `openbao`, an
item title becomes `cluster/<path>` and the field the kv key from `mapping.yaml` (a missing
`property` was the 1Password store's `password` and is written out, since the Vault provider
returns the whole secret without one), and a `dataFrom.extract` key becomes `cluster/<path>`.
It edits lines in place, so formatting and comments stay. It leaves an ExternalSecret that
reads a PushSecret target (it moves with its PushSecret) or has a per-entry `sourceRef`, and
names anything else that uses the store (PushSecrets) for a hand edit. It prints, as JSON, the
ExternalSecrets moved with their target Secrets and the items to `verify`; `--dry-run` writes
nothing. `mapping.py --check` afterwards proves every new reference resolves to the item it
replaced.

## Rendering Talos

`inject.py` replaces each `kv:kv:<path>:<key>` in its input with the value from OpenBao, reading
each path once, and fails without output if any is missing:

```sh
minijinja-cli kubernetes/talos/controlplane.yaml.j2 | scripts/openbao/inject.py | talosctl …
```

`.justfile`'s `template` recipe is this pipe, so it runs whenever a `just talos` recipe renders
configuration or a schematic.
The Talos values are in `kv/admin/talos`, which only the owner's login reads: log in first
("Owner logins").

`talos_render_check.sh BASE` renders every node at a git ref and in the working tree and compares
the two by hash; it prints only each node's size, unresolved references and verdict, and fails
if the two trees have different nodes or a render fails. Stage 8 used it with BASE `9cf47ffb`,
the last commit rendering through `op inject`, to prove the move changed no render; with a
later BASE it compares two OpenBao renders.
