# Plan: from 1Password to OpenBao

Every automated secret consumer moves from 1Password to OpenBao: the Docker hosts (doco-cd),
the cluster (External Secrets), Talos rendering, the Ansible playbooks and the agents (op-sa).
Afterwards no machine, workload, CI job or agent reads or writes 1Password. 1Password stays a
human password manager and holds OpenBao's break-glass material.

Why: on 2026-12-16 the Families account's limit of 1,000 requests a day, shared by all service
accounts, ran out and every doco-cd deploy failed with `rate limit exceeded`. doco-cd resolves
every `op://` reference of a host once per stack on every hourly poll, before its skip check:
42 stacks with secrets is at least 1,008 requests a day before any change. The owner will not
pay 1Password more, and wants secrets that work without the internet and per-host access.

This plan is deleted when its last item is done.

## Current state

- **Done:** stage 0 (this plan, #1559); stage 1, the checks (2026-12-16, #1560); stage 2, the
  unlocker on dns-01 (2026-12-16, #1567, #1568): running, initialised, unseals itself;
  `nas-unseal`, its policy and the seal token exist; every break-glass item is in `OpenBao`.
  The checks changed the design: the unlocker on the host network, a seal token that may
  renew itself, `kv/` laid out by consumer instead of by 1Password vault, and how the values
  are copied.
  Stage 3, OpenBao on the NAS (2026-12-16): behind Traefik at `bao.greyrock.io`, unsealed
  through the unlocker (all three unseal tests passed), nightly encrypted snapshots in R2 with
  a passed restore drill, alerts tested, the owner's logins (OIDC through Kanidm, userpass),
  root token revoked; `NAS OpenBao - init` and `NAS OpenBao - userpass` are in `OpenBao`.
  Stage 4, policies and tools (2026-12-17): the mapping, copy, inject and policy tools in
  `scripts/openbao/`; `kv/`, the policies and the roles applied to the NAS OpenBao.
  Stage 5, values (2026-12-17): all 114 mapped items copied into 130 `kv/` paths (208 keys),
  equal to 1Password by hash, the 9 PushSecret targets marked.
  Stage 6, Docker hosts (2026-12-17, #1594 to #1613): every doco-cd reads OpenBao through
  its own agent and AppRole.
  Stage 7's first item (2026-12-17, #1618, test removed in #1619): ClusterSecretStore `openbao`
  Ready beside `onepassword-connect`, a test read and push proven. Stage 7's fourth item
  (#1650): 1Password Connect and its bootstrap secret removed.
  Stage 7's second and third items (2026-12-17, the ticks under stage 7): every app
  ExternalSecret and every PushSecret uses `openbao`, each checked by hash after its merge.
  Stage 8, Talos (2026-12-17, #1654): `.justfile`'s `template` recipe renders through
  `scripts/openbao/inject.py`, the templates reference `kv:kv:admin/talos:<key>`, and
  kerfuffle's render is unchanged by hash; nothing was applied to a node.
  Stage 9, Ansible (2026-12-17, #1663 to #1675): every playbook reads OpenBao through
  `scripts/openbao/inject.py`, `mapping.py` refuses `op read` in `ansible/`, the owner's SSH
  public key is `ansible/todd.pub`; nothing was applied to a host.
  Stage 10, agents (2026-12-17, #1677 to #1679, dotfiles #14): Claude Code logs in with its
  own AppRole (`secret_id` in the workstation's KWallet), Hermes with Kubernetes auth, both
  with policy `agent`, tested; the dotfiles read OpenBao; op-sa's token is off the workstation.
  Stage 11, off 1Password (2026-12-17, #1683 and this stage's cleanup PR): nothing automated
  reads 1Password; the owner deleted every service account, the Connect server and the
  `Docker` vault; the leftovers (seven `1pw_token` files, the `op-sa` wrapper, the stage 10
  scratch path) are removed.
- **Owner's decisions since (2026-12-16):** one unlocker, on dns-01, reached by address (#1561);
  values copied item by item from 1Password straight into `kv/`, no export file, 111 items
(114 by the generator, stage 4);
  `op-sa` goes away and agents use `bao` with their own AppRole; the dotfiles move too
  (#1562); agents may soft-delete and undelete, never destroy or change metadata (#1563); the
  `kv/admin/` list (#1564); the seal token keeps the default 768h period; both age keys move
  (#1565). `claude-code`'s `secret_id` and tokens are bound to the workstation
  (`10.1.10.15`) and todds-desktop (`10.1.10.20`) (owner, 2026-12-17, stage 10). Cleaning up the 1Password vaults after stage 11 is the owner's. Agents never read
  the `OpenBao` vault: the owner runs anything that does, playbooks included (stage 2).
  For stage 6 on resolver-02 and every later host (owner, 2026-12-17): the proven steps run
  without a go per step (the verify, the stage 1 network changes, the address probe, the
  `openbao-agent` tag with his OpenBao login, stopping the old doco-cd, the merge once CI and
  Kritika pass, the `doco-cd` tag and doco-cd restarts); anything risky or outside that pattern
  (a `DIFFERS` value, a failed check, a change beyond the host's pattern) is still stated and
  waits for his go.
  For stage 7's ExternalSecret moves after renovate (owner, 2026-12-17): the proven steps run
  without a go per namespace (`copy_items.py verify --op op` with his `op`, the hashes, the
  PR, the merge once CI passes and the latest Kritika review is read, the checks after the
  merge, the docs PR); his token in `~/.vault-token` may be used for the rest of stage 7
  (owner, 2026-12-17), `ttl` checked first. A `DIFFERS`, a failed check or anything outside that pattern still waits for his go.
- **In flight:** nothing. Stages 0 to 11 are done (2026-12-17).
- **Next step:** stage 12 (this plan deleted), when the owner says so: he has more questions to
  discuss first (open questions below).
- **Learned in stage 6, still useful:** the pattern is in each `docker/<host>/README.md`, "doco-cd
  and OpenBao" (dns-02's in dns-01's); a provider change is a cutover (stop the old consumer,
  merge, start the new one), never a poll that mixes references; the audit log (path,
  `remote_address`, error, policies) is how a move is proven, read only those fields.
  `gen_office_gw.py` has no `wg-fluxer` at all (interface, address, input accept, drop, and
  the OpenBao accept), reported to the owner 2026-12-17 and left; its "public edge:
  public-edge to attic on builder", which the router does not have, also left. A
  `mapping.py --check` failed once inside its `flate build` (exit 1) and passed on a rerun.
- **Learned in stage 9, still useful:**
  - A playbook reads OpenBao with an `ansible.builtin.command` task on localhost:
    `argv: ["{{ playbook_dir }}/../../scripts/openbao/inject.py"]`, `stdin:` a
    `kv:kv:<path>:<key>` reference (the loop item), `stdin_add_newline: false`, `no_log`,
    `check_mode: false`. The read carries its consumers' tags, never `always`, so
    `--tags openbao` (nas) and `--tags openbao-unseal` (dns) read nothing from the NAS
    OpenBao (`--list-tasks` shows only the break-glass read and its two install tasks).
    Playbooks run with `-i <fqdn>,` name their host in the path literally; `inventory_hostname`
    is the FQDN there.
  - `--check` runs are not all clean on main, and that drift predates stage 9: tailscale-exit-01
    (the doco-cd compose file, two sshd tasks), scrypted-worker (the doco-cd compose file),
    public-edge (`geo-block | Render update script`), resolver-02 (the weekly update reboot
    timer), dns-01 and dns-02 (two sshd tasks). dns-upstream's `technitium | Apply settings`
    fails in check mode on both resolvers, because the `uri` login is skipped under `--check`;
    `--tags geo-block` checks what comes after it. None of these were changed.
  - Agents run `op` (or anything calling it, `copy_items.py --op op` included) only with the
    owner's explicit go for that call (owner, 2026-12-17, after stage 11); then one batched
    call, never parallel, said just before it runs.
- **For stage 12 (this plan deleted), handoff:**
  - 14 files still point at `docs/plan.md`, most of them in `scripts/openbao/` (docstrings,
    the policies' comments, `host_policies.py`'s "Auth and policies") plus `docs/README.md`,
    the add-docker-app skill and the nas and dns-01 READMEs (`git grep -l plan.md`). Move what
    they rely on (the auth and policy design, the `kv/` layout rule, the break-glass list) into
    `scripts/openbao/README.md` first, then delete the plan and fix every reference in the same
    PR; keep the "still useful" lessons that are not already there.
  - What still reads 1Password on purpose, all by the owner: the `OpenBao` vault (seal files,
    NAS init, userpass fallback, the unlocker backup), and since 2026-12-17 the three items moved
    there from `Docker` (`Cloudflare - R2 - OpenBao Backups`, `OpenBao Backups - age`,
    `Technitium Backups - age`); `copy_items.py` with his `op`. `scripts/openbao/mapping.yaml`
    still names the `Docker` vault as the origin of copied items: a record of the copy, not a
    reference.
  - The owner's 1Password cleanup (2026-12-17): only `Private`, `OpenBao`, `Developer`
    (`Personal SSH Key`, which the 1Password SSH agent loads, the two cosign keys, the keymaker
    login and the tea token), `Infrastructure` (`Ruckus Unleashed`) and `Shared` (personal
    logins) are left; `Docker`, `Kubernetes` and `Infrastructure - Automation` are deleted,
    and so is the office-gw backup and export pair (Unimus keeps the config history). The docs
    name OpenBao paths in place of the deleted items (stage 11's last PR, labels-only listing
    with the owner's go).
  - Open: OIDC login in the OpenBao UI (below).
- **Learned in stage 10, still useful:**
  - The login token file needs `umask 077` (it was 644 the first time; the documented command
    now sets it). A `bao` call without `BAO_TOKEN` silently uses `~/.vault-token`, the
    owner's login.
  - A KV v2 `bao kv delete` without `-versions` soft-deletes only the latest version; removing
    a path by soft-delete needs every version (`-versions=1,2,…`).
  - Outside the repository `bao` is the mise shim, which has no version unless a global config
    sets one: the dotfiles add `openbao` to the global mise tools. `chezmoi init` regenerates the
    config after `.chezmoi.toml.tmpl` changes.
- **Learned in stage 8, still useful:** `scripts/openbao/talos_render_check.sh BASE` compares
  every node's render at a ref with the working tree's by hash (BASE `9cf47ffb` is the last
  `op inject` one and reads no OpenBao); each OpenBao-backed render reads `kv/data/admin/talos`
  twice (cluster and role template).
  `mapping.py` now refuses an `op://` reference in the Talos templates.
- **General, still useful:**
  - The NAS OpenBao audit log is read on the NAS (`/usr/bin/ssh nas.internal.greyrock.io`,
    `sudo -n jq` on `/mnt/tank/apps/openbao/audit/audit.log`), only time, type,
    `request.path`, `request.remote_address`, `auth.policies` and `error`. External Secrets
    comes from `10.1.20.10`, the owner's workstation from `10.1.10.15`.
  - Stage 7's PushSecrets: External Secrets v2.15.0's Vault push needs
    `managed-by=external-secrets` on an existing path and skips writing an equal value;
    `IfNotExists` skips when the path holds the property
    (`providers/v1/vault/client_push.go`, `client_get.go`).
  - Logins: the owner logs in with
    `env BAO_ADDR=https://bao.greyrock.io:443 mise x -- bao login -no-print -method=oidc role=owner-cli callbackmode=direct`
    or the userpass fallback (`scripts/openbao/README.md`, "Owner logins"). Agents log in with
    their own credential and policy `agent` (stage 10); making a host's `secret_id`, and
    anything else beyond the agent policy, runs with the owner's token. On 2026-12-17 the owner let the agent use the OIDC login in
    `~/.vault-token` for the copy and for each stage 6 host; ask again per task, checking its
    `ttl` first.
  - `kv/` holds 1Password as it was on 2026-12-17, each path at version 1. 1Password stays
    the source until a consumer moves: before a consumer's cutover, run
    `scripts/openbao/copy_items.py verify --op op <its items>` (each item in `mapping.yaml`
    lists its `used_by`). A value changed in 1Password since shows as `DIFFERS`; `copy`
    never overwrites, so the owner writes the new value (a new version) after a go.
  - The owner's own `op` authorizes once per shell while 1Password is unlocked, not per call,
    and does not spend the service accounts' daily requests: the copy and the verify (about
    230 requests) used it. `op-sa` is gone from the workstation (stage 10).
  - Live now: `kv/` KV v2 with `max_versions=100` and the 130 paths; policies `owner`,
    `agent`, `external-secrets`, `host-<host>` (7), `openbao-snapshot`; auth `approle/`
    (seven hosts, `claude-code`) and `kubernetes/` (roles `external-secrets`, `hermes`).
  - OpenBao applies only the most specific matching policy rule; a deny meant to beat a
    grant needs its own, more specific path (Auth and policies).
  - `bao.greyrock.io` answers only while OpenBao is unsealed. OpenBao 2.7 refuses API changes
    to audit devices; the audit log rotates nightly at 00:05 (`audit-YYYY-MM-DD.log.gz`).
  - Tooling and docs: `scripts/openbao/README.md`, `docker/nas/README.md` ("OpenBao"),
    `docs/monitoring/alerting.md`.
- **Break-glass vault:** `OpenBao` in the owner's 1Password. No service account may have
  access to it.
- **Open questions for the owner:** one, for the end of the migration: the OIDC login in
  the UI with Kanidm (end of this file).

## Design

### Topology

- **Main OpenBao on the NAS** (`docker/nas/07-openbao`): one node, Raft storage on a TrueNAS
  dataset, behind the NAS Traefik at `bao.greyrock.io` (`10.1.25.21`, the wildcard certificate,
  dexd writes the record). It holds every secret and is the source of truth: values are
  created and changed there.
- **Image:** `ghcr.io/openbao/openbao`, the 2.7 line. The `transit` and `static` seals are
  built into the standalone binary; 2.7 dropped only vendor KMS seals to plugins.
- **One unlocker on dns-01** (an `openbao-unseal` stack, next free number): a second, small
  OpenBao running only the transit engine. It unseals itself with the built-in `static` seal
  from a key file on its own disk and holds the transit key `nas-unseal`. The NAS OpenBao uses
  `seal "transit"` with that key at `https://10.1.20.23:8200`, an address rather than a name, so
  unsealing needs no DNS (Technitium runs on the same host).
- **When the unlocker is away:** a running NAS OpenBao is unaffected; it needs the unlocker only
  to unseal. If dns-01 is down when the NAS OpenBao starts, it cannot configure its seal and
  exits; Docker restarts it until dns-01 returns, and `OpenBaoDown` fires (stage 3 tests). If dns-01 is lost, a new unlocker on any host the NAS
  reaches restores `nas-unseal` from the break-glass backup, gets a new seal token, and the NAS
  seal config's address and token change; no secret is lost.
- **The unseal path has no extra dependencies:** the unlocker serves TLS itself, not through
  Traefik or ACME. It runs with `network_mode: host`, like Technitium and Kea: a port Docker
  publishes lands in Docker's firewalld zone, which accepts it from anywhere
  (`docker/dns-01/README.md`, Firewall), so only a host-network listener is limited by the
  public zone. A rich rule there admits `8200/tcp` only from the NAS (`10.1.20.12`, the
  address its traffic to VLAN 20 leaves from). Metrics get a second listener on their own port
  with `unauthenticated_metrics_access`, admitted only from the cluster nodes' addresses.
- **The unlocker's TLS:** a private CA, created once (valid 20 years), signs the unlocker's
  certificate, valid 10 years, with the host's name and its address as SANs (the seal
  connects by address). The NAS OpenBao trusts only that CA: it is pinned
  in the seal config (`seal "transit"` → `tls_ca_cert`). Prometheus alerts on the
  certificate's expiry 90 days ahead. Re-issuing signs a new certificate with the same CA, so
  the NAS seal config does not change; the dns playbook installs it and the unlocker is
  restarted. The command, run on the owner's machine with the CA files restored from
  break-glass into a temporary directory (documented again beside the tooling under
  `scripts/openbao/`):

  ```sh
  umask 077
  host=dns-01 addr=10.1.20.23
  openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
    -keyout "$host-unseal.key" -subj "/CN=$host.internal.greyrock.io" \
    -addext "subjectAltName=DNS:$host.internal.greyrock.io,IP:$addr" |
    openssl x509 -req -CA unseal-ca.crt -CAkey unseal-ca.key -CAcreateserial \
      -days 3650 -copy_extensions copy -out "$host-unseal.crt"
  chmod 600 "$host-unseal.key"
  ```

  The CA key lives in the `OpenBao` break-glass vault in the owner's 1Password, never on a host.
- **Cold start without the internet:** after a power cut the unlocker unseals from its key
  file, then the NAS unseals through it. Nothing outside the house is involved.
- **The unlocker may not depend on the NAS OpenBao:** its stack reads no external secrets, and
  its static key comes from the `OpenBao` break-glass vault through the dns playbook
  run by hand.

### Layout in OpenBao

- One KV v2 mount, `kv/`, laid out by **consumer**, not by 1Password vault, so each policy is
  a prefix and grants only what its consumer uses (owner's decision, 2026-12-16: the vaults
  need not map one to one as long as every secret is covered). Item names are slugged
  (lowercase, spaces to `-`):
  - `kv/hosts/<host>/<item>`: values exactly one Docker host's stacks use.
    `op://Docker/Technitium - dexd - dns-01/token` becomes `kv/hosts/dns-01/technitium-dexd`
    field `token`. An item whose fields serve different hosts is split per host
    (`Google Trust Services - EAB` field `nas hmac` becomes `kv/hosts/nas/google-trust-services-eab`
    field `hmac`).
  - `kv/shared/<item>`: values more than one host uses, granted path by path. A value the
    cluster pushes and a host reads (`Kanidm - Zot`, read by the NAS's Zot) stays in
    `kv/cluster-push/`, and one the cluster and a host both read (`CrowdSec`, `Pushover`) in
    `kv/cluster/`; that host's policy grants the one path.
  - `kv/cluster/<item>`: the ExternalSecrets' sources.
  - `kv/cluster-push/<item>`: the PushSecrets' targets, the only non-admin paths External
    Secrets can write.
  - `kv/ansible/<host>/<item>`: values only the playbooks use (WireGuard keys, doco-cd's API and
    webhook secrets).
  - `kv/workstation/<item>`: values tools on the owner's workstation use: mise's GitHub token,
    and the Fluxer backups' age private key (`op://Docker/Fluxer Backups - age`), which
    decrypts the R2 backups on the workstation during a restore (`docker/fluxer/README.md`).
    It stays readable by agents, like the other backup keys.
  - `kv/admin/<item>`: below.

  The mapping (every old reference to its new path and key) is a committed file,
  `scripts/openbao/mapping.yaml`, generated by rule (one consumer → its prefix, several →
  `kv/shared/`; `scripts/openbao/mapping.py`) and reviewed before the import; the import tool
  reads it. The 1Password Connect credentials and
  the seven doco-cd service-account tokens are not copied: they end with 1Password. The
  owner's SSH public key (`op://Developer/Personal SSH Key/public key`) is not a secret and is
  in the repository as `ansible/todd.pub` (stage 9).
- doco-cd references are `kv:<mount>:<path>:<key>`, so `kv:kv:hosts/dns-01/technitium-dexd:token`;
  a path may contain `/`, no part may contain `:` (none of today's items or fields does).
- **Restricted paths, `kv/admin/`:** no agent policy can read them. The rule: a credential
  goes here when it mints or changes other access, or is root over a whole system, and routine
  agent work never needs it. Agents run and repair the services, so app credentials, API
  tokens, OAuth client secrets, backup and R2 keys stay readable. The list (2026-12-16):
  - `kv/admin/talos`: the Talos machine secrets and client config (`op://infrastructure/talos`),
    root over every node and the cluster PKI. The owner renders Talos with his own login.
  - `kv/admin/kanidm-admin` and `kv/admin/kanidm-idm-admin`: Kanidm's `admin` and `idm_admin`,
    which can create any account or grant any group, so every SSO login. External Secrets
    writes exactly these two paths (`kubernetes/apps/security/kanidm-operator/instance/pushsecret.yaml`)
    and cannot read any other admin path.
  - `kv/admin/approle/<host>`: each Docker host's AppRole `role_id` and `secret_id`, placed by
    the playbooks. Reading one would let an agent act as that host; the address binding
    limits that, but nothing routine needs them.
  - `kv/admin/sops-age-keys`: the age private keys the dotfiles render to
    `~/.config/sops/age/keys.txt`. Nothing is sops-encrypted today; the owner keeps them for
    later use.

  Not here: OpenBao's own root material (recovery keys, root tokens, the unlocker's static key
  and CA key) is never in `kv/` at all; it lives only in the `OpenBao` break-glass vault.
- **PushSecret targets must be marked:** External Secrets refuses to overwrite an existing KV
  v2 secret unless its metadata carries `custom_metadata` `managed-by=external-secrets`
  (`providers/v1/vault/client_push.go`). The import tool sets that on every PushSecret target it
  copies, so the cluster can keep writing them.
- **KV v2 keeps versions, and a delete goes to a trash can.** `bao kv delete` is a soft
  delete: the version is marked deleted, its data stays in storage, and `bao kv undelete`
  restores it. An overwritten value is recovered by rolling back to an earlier version. Data is
  gone for good only through `bao kv destroy` (a version), `bao kv metadata delete` (every
  version and the metadata), or when a key has more than `max_versions` versions (the oldest
  is then removed; 10 when unset). So agents may write, soft-delete and undelete, including
  deleting a secret they created by mistake, but never destroy, delete metadata, or change
  metadata: `max_versions` and `delete_version_after` are metadata, and lowering them would
  erase history without a destroy. The mount keeps `max_versions=100`, so a burst of writes
  cannot push a good version out. An audit device (file, on the NAS dataset) records every
  request.

### Auth and policies

| Consumer | Auth | Policy |
| --- | --- | --- |
| Each Docker host | AppRole per host; `secret_id` without TTL, bound to the host's source address (`secret_id_bound_cidrs`, `token_bound_cidrs`); short token TTL | Read `kv/hosts/<host>/*` and the `kv/shared/` paths its `.doco-cd.yaml` references. The shared list is generated from those files by a committed script, so a new reference updates the policy in the same PR |
| doco-cd on that host | the host's token file | doco-cd's `openbao` provider takes only a token (`SECRET_PROVIDER_ACCESS_TOKEN_FILE`) and re-reads the file on every call (`internal/secretprovider/openbao/token_file.go`), so an OpenBao Agent beside it logs in with the AppRole and keeps the file current. doco-cd exits at start if the file is missing or empty, but does not contact OpenBao then, so the agent must write the file before doco-cd's first start and OpenBao may be down |
| External Secrets | Kubernetes auth, role `external-secrets`; OpenBao sends the client's own JWT to the TokenReview API (no reviewer token stored), so the `external-secrets` service account needs a `system:auth-delegator` binding (none exists today) | Read `kv/cluster/*`; read, create and update `kv/cluster-push/*` and the two Kanidm paths in `kv/admin/`, on both `data/` and `metadata/` (PushSecret reads and writes the metadata) |
| Talos rendering, Ansible | the owner's own login (OIDC through Kanidm, a userpass fallback) | Owner policy |
| Agents (Claude Code, Hermes) | Claude Code: the `bao` CLI directly, logged in with its own AppRole (a new `role_id` and `secret_id` in the keyring, bound to the workstation's and desktop's addresses; no wrapper, the token passed as `BAO_TOKEN` so `~/.vault-token` stays the owner's; `op-sa` goes away); Hermes: Kubernetes auth | On `kv/` except `kv/admin/`: create, read, update and delete on `data/` (the delete is soft); update on `delete/` and `undelete/`; read and list on `metadata/`. `kv/destroy/*` carries an explicit `deny`, which overrides any broader grant added later; `metadata/` gets no update or delete (a deny there would also block the read and list). OpenBao applies the most specific matching rule, so `kv/admin/` is denied endpoint by endpoint (`kv/data/admin/*`, `kv/metadata/admin/*`, …): `kv/+/admin/*` ranks below `kv/data/*` and denied nothing (stage 4 tests). Stage 10 tests `bao kv destroy` and `bao kv metadata put` as denied. Written rules for writes and deletes in `.agents/instructions/openbao.instructions.md` |
| NAS → unlocker | one orphan periodic token, period `768h`, the token mount's default maximum (owner, 2026-12-16: the NAS OpenBao is never off for 32 days, so no tuning) | `transit/encrypt/nas-unseal`, `transit/decrypt/nas-unseal` and `auth/token/renew-self` (without it the seal logs "unable to renew token" and stops renewing) |

No credential in this design expires on a timer that nobody renews: the host AppRole
`secret_id`s have no TTL and are bound to an address, tokens are short and renewed by the agent
that holds them, and the transit seal renews its own token at every start and while it runs.
The token lapses only if the NAS OpenBao stays off for more than 32 days.

### Backups and monitoring

- Raft snapshots from a scheduled job on the NAS, encrypted with age and copied to R2 like the
  Technitium backups (`docker/dns-01/07-backup`), never only on the NAS.
- Break-glass in the `OpenBao` vault in the owner's 1Password, read by no automation: the unlocker's static key, the
  recovery keys, the first root tokens (revoked after setup), the unlocker's CA key and
  certificate, and a transit backup of `nas-unseal`, the one thing that rebuilds a lost unlocker (a key backs up only when created with
  `exportable=true` and `allow_plaintext_backup=true`).
- A restore is tested before stage 6: a snapshot restored into a scratch OpenBao that unseals
  through the unlocker.
- Prometheus scrapes OpenBao's metrics on both. Alerts: either instance sealed, snapshot
  older than a day, certificate expiry, audit device failing. The unlocker's certificate warns
  90 days ahead; `bao.greyrock.io` carries the wildcard certificate, itself valid only 90 days
  and renewed by Traefik, so it gets the blackbox alerts every Traefik certificate has (21 and
  7 days).

## How the work runs

- One stage at a time, in order. Inside a stage, one host or one namespace at a time.
- Every live change is stated before it is made (CLAUDE.md). Each stage lists its checks;
  results are ticked into this file with the date and what was seen.
- Values are copied as they are, never rotated (owner's decision). Existing containers keep
  their configuration hash when their values are unchanged, so moving a host should recreate
  nothing; a recreated container is a finding.
- 1Password stays valid for everything until stage 11, so every stage rolls back by reverting
  its PR. Nothing is revoked or deleted in 1Password before stage 11.
- The Docker hosts move before the cluster: they are the ones exhausting the daily limit.
- Tooling (policy generator, import, inject) is committed under `scripts/openbao/` with its
  docs, never left in scratch space.
- No secret value is printed, logged or committed. Values are compared by hash.
- Anything left behind on purpose during a stage (an old file, credential, item or setting
  no longer used) goes on stage 11's cleanup list when it is found, not only into a note; all
  of it is cleaned up at the end of the plan (owner, 2026-12-17).

## Steps

### 0. This plan

- [x] This plan: merged in #1559 (2026-12-16)

### 1. Checks before building

No live changes. Each answer goes into this file, and the design changes where it is wrong.
Tests ran against throwaway local OpenBao 2.7.3 dev servers (podman, removed afterwards) and
the doco-cd v0.141.1 and External Secrets v2.15.0 sources; nothing in the house changed.

- [x] The OpenBao image and version (2026-12-16): `ghcr.io/openbao/openbao`, the 2.7 line
      (2.7.3 is the latest release; 2.6.6 is the maintained older line). The seal docs at the
      v2.7.3 tag say `transit` and `static` are "built into OpenBao and [do] not require an
      external KMS provider plugin"; 2.7 moved only vendor KMS seals to plugins. Design updated
      (Topology, Image).
- [x] Transit backup and restore (2026-12-16): a key created on one instance, backed up from
      `transit/backup/` and restored on the other through `transit/restore/`; each instance
      decrypted the other's ciphertext. A backup needs `exportable=true` as well as
      `allow_plaintext_backup=true`: a key with only the latter refused to back up. Design
      updated (break-glass).
- [x] The seal's address, fixed token IDs and renewal (2026-12-16):
      - `seal "transit"` takes one `address` (the go-kms-wrapping transit wrapper builds one API
        client). Tested instead: a name with two hosts-file entries, the first refusing; the
        client fell through to the second in either order. Chosen over a proxy (no extra
        container in the unseal path). Design updated (One seal address that fails over).
      - The same token ID was created on both instances with `token create -id=…` as root, and
        encrypted on both. An ID with `.` is refused; OpenBao warns that a custom ID is hashed
        with SHA1.
      - The seal renews its token at start and with a lifetime watcher, through renew-self. A
        token limited to encrypt and decrypt got 403 on renew-self, so the policy needs
        `auth/token/renew-self`. The period is capped at the token mount's maximum (768h by
        default; `-period=87600h` gave 768h until `auth tune -max-lease-ttl=87600h token/`).
        The seal renews only the unlocker it reached, so a second copy would need its own
        renewer. Design updated (Auth and policies). Superseded the same day by the owner's
        choice of one unlocker: the seal points at dns-01's address, and the failover name,
        the shared token ID and the second renewer are gone.
- [x] doco-cd document inheritance (2026-12-16): a document without `auto_discovery` is kept
      as written and inherits nothing (`GetConfigsWithOrigins` in `internal/config/deploy/deploy.go`),
      so `name: doco-cd` gets no base `external_secrets`. Discovered stacks clone the base
      document, and a stack's own `.doco-cd.yaml` is merged into it key by key
      (`mergeConfig` in `auto_discovery.go`): it can add or replace secrets, never remove
      them. Auto-discovery only picks directories with a default compose name (`compose.yaml`,
      `compose.yml`, `docker-compose.yml`, `docker-compose.yaml`), which is why `.doco-cd/`
      with `docker-compose.app.yaml` is skipped. So the OpenBao stacks get a compose file with a
      non-default name and their own named document, like `name: doco-cd`; the OpenBao Agent
      lives in doco-cd's own stack, which already inherits nothing.
- [x] doco-cd's reference format (2026-12-16): `kv:kv:docker/technitium-dexd-dns-01:token`,
      `kv:root:kv:…` (explicit namespace), a top-level path and a leading `/` all resolved
      through the provider's `GetSecret` against a local server; a missing path fails with
      "secret not found". The parser splits on `:` only (`parseReference` in `client.go`), so
      `/` in paths is fine and `:` cannot appear; none of the 85 `op://` references has one.
- [x] External Secrets' Vault provider against OpenBao (2026-12-16, from source, not run
      against the cluster): KV v2 reads with `version: v2`; Kubernetes auth with the
      controller's own projected token or a TokenRequest for `serviceAccountRef`
      (`auth_kubernetes.go`); OpenBao's Kubernetes auth uses that client JWT as the reviewer
      when `token_reviewer_jwt` is omitted, and each client service account then needs
      `system:auth-delegator`. Live: only `metrics-server` and `prometheus-adapter` have that
      binding. PushSecret writes `custom_metadata managed-by=external-secrets` to the
      metadata path and refuses an existing secret without it (`client_push.go`). The NAS
      reaches the API server (`k8s.internal.greyrock.io:6443`) on the LAN, which the router
      does not filter. Design updated (Layout, Auth and policies). The end-to-end test is
      stage 7's first item.
- [x] The VPS hosts reaching `10.1.25.21` (2026-12-16, router read over SSH, nothing changed).
      The router has no source NAT for the tunnels (only WAN masquerade and the LAN DNS
      redirect), so each VPS arrives with its tunnel address, which its AppRole is bound to:
      resolver-01 `10.254.53.2`, resolver-02 `10.254.53.6`, public-edge `10.254.45.2`, fluxer
      `10.254.46.2`. Changes for stage 6:
      - resolver-01 and resolver-02: `10.1.25.21/32` in `AllowedIPs`
        (`ansible/dns-upstream/templates/wg-home.conf.j2`, a new variable rather than
        `wg_home_sources`, which lists home sources); on the router a forward accept for new
        tcp/443 to `10.1.25.21` from `wg-resolver-01` / `wg-resolver-02`, before the
        "upstream dns: drop new from wg-resolver-0x" rules.
      - fluxer: `10.1.25.21/32` in `ansible/fluxer/templates/wg-home.conf.j2`; a router accept
        before "fluxer: drop new from wg-fluxer".
      - public-edge: `10.1.25.21/32` in `ansible/public-edge/templates/public-edge.conf.j2`, and
        a route for it in `public-edge-route.service` (the tunnel has `Table = off`); a router
        accept before "public edge: drop everything else". The router rules go into
        `docs/network/tools/gen_office_gw.py` too, which so far carries only public-edge's.
      - Each VPS's doco-cd resolves `bao.greyrock.io` to `10.1.25.21` through `extra_hosts`:
        the record lives only in the internal zone.
- [x] Copying the values (2026-12-16; method set by the owner the same day): no export file.
      The copy tool reads each 1Password item once (`op item get … --format json`, one request
      per item) and writes its fields straight to their new `kv/` paths by the mapping file
      (`bao kv put` with the values on stdin), so a value exists only in the pipe between the
      two and is never written to disk or printed. It uses `op-sa` while the service accounts'
      daily budget allows, and the owner's own `op` for the rest (each call prompts; the owner
      agreed to that). Rejected: the desktop app's 1PUX export, which writes the whole account,
      Private vault included, to a plaintext file. Items referenced today, by `op://` and the
      playbooks: Docker 26, Infrastructure 13, Infrastructure - Automation 4, Kubernetes 3,
      Developer 1 (47). ExternalSecrets name 76 items across Kubernetes and Infrastructure -
      Automation, 6 of them already among the 47 (70 more). Not copied: the seven doco-cd
      service-account tokens, the Connect credential and the public key (9). Added:
      `GitHub - Mise` and the dotfiles' age keys (below), and `Fluxer Backups - age`, named only
      in `docker/fluxer/README.md`'s restore commands. So 47 + 70 − 9 + 3 = 111 items, one
      request each.
      Vault totals were not counted: `op-sa` was still rate-limited (15:53 "Too many
      requests"), and counting through Connect was refused in this session. Stage 5 checks the
      referenced items, not vault totals.
- [x] Every automated 1Password consumer (2026-12-16):
      - Repository: doco-cd on the seven hosts with secrets (`SECRET_PROVIDER_ACCESS_TOKEN_FILE`
        pointing at `1pw_token`); the playbooks' `op read` in `ansible/dns`, `dns-upstream`,
        `fluxer`, `nas`, `public-edge`, `scrypted-worker` and `tailscale-exit-01`, run by hand;
        `.justfile`'s `op inject` (Talos); the `onepassword-connect` ClusterSecretStore with
        its ExternalSecrets (also inside the prowlarr, radarr, sabnzbd, sonarr, recyclarr and
        kopia HelmRelease values) and nine PushSecret targets; the bootstrap secret
        `kubernetes/bootstrap/kustomize/external-secrets/secret.yaml`; `op-sa` in
        `docs/backups/restore-from-r2.md` and `docker/dns-01/README.md`.
      - Hermes PVC (`/opt/data`, `/etc/hermes`, skipping repository checkouts and caches): no
        `op` binary, no `OP_` variables, no script or skill calling 1Password; the only hits
        are the Ansible collection's own onepassword plugins.
      - Hosts (nas, dns-01, dns-02, resolver-01, resolver-02, public-edge, fluxer,
        scrypted-worker, tailscale-exit-01; cron, systemd units, `/usr/local`, `/opt`, home
        directories, as root): no `op` binary and no reference on any of them.
      - This machine, the owner's Linux workstation (cron, user and system systemd units,
        `~/.local/bin`, shell and agent configs): mise's `credential_command` in
        `~/.config/mise/config.toml` runs `op read 'op://Developer/GitHub - Mise/password'`
        for its GitHub token, so that moves too (stage 10, beside `op-sa`); `op-sa` itself is
        the agents' wrapper, not managed by chezmoi. No timers or cron jobs call 1Password.
      - The dotfiles (chezmoi, `greyrock-labs/dotfiles`; raised by the owner): that mise config
        comes from `dot_config/mise/config.toml.tmpl`. Templates also call `onepasswordRead` at
        `chezmoi apply`: the same GitHub token again (`dot_config/mise/secrets.env.toml.tmpl`),
        the sops age private keys (`dot_config/sops/age/private_keys.txt.tmpl`), and the SSH
        signing public key (`dot_config/git/config.tmpl`, `private_dot_ssh/allowed_signers.tmpl`,
        `.chezmoiscripts/run_onchange_after_99-configure-system-linux.sh.tmpl`).
        `.chezmoi.toml.tmpl` sets `[onepassword] mode = "service"` on machines that are not
        the workstation, so applying there reads through a service account. chezmoi reads
        OpenBao through its generic secret support (`[secret] command = "bao"`,
        `secretJSON "kv" "get" "-format=json" "<path>"`, the documented skeleton for the Vault
        CLI, whose `kv get` OpenBao's CLI keeps).
      - Not searched: other Forgejo repositories; stage 11 asks again.

### 2. The unlocker on dns-01

- [x] The private CA and the unlocker's certificate (SANs as in Topology); the CA key and
      certificate into break-glass (2026-12-16): made with `scripts/openbao/unlocker-keys.sh`
      in a tmpfs directory on the workstation; CA valid to 2046-12-11, certificate to
      2036-12-13 with `DNS:dns-01.internal.greyrock.io, IP:10.1.20.23`. The owner stored the
      CA key and certificate, the static key and the TLS key and certificate as documents in
      `OpenBao`; the local copies were deleted. `op-sa` lists five vaults, not `OpenBao`.
- [x] `ansible/dns`, dns-01 only: the static key file (from break-glass), the certificate,
      firewalld admitting `8200/tcp` only from `10.1.20.12` and the metrics port only from the
      cluster nodes (2026-12-16, run by the owner, no failures): rich rules for 8200/tcp from
      `10.1.20.12` and 9201/tcp (the metrics listener) from `10.1.20.10`, kerfuffle, the only
      node; `/var/opt/openbao-unseal` 0700 and `static.key`, `tls.crt`, `tls.key` 0400, owned by
      uid 100, each matching the stored copy by SHA-256.
- [x] The `openbao-unseal` stack in `docker/dns-01`: `network_mode: host`, a compose file with a
      non-default name and its own named document in `.doco-cd.yaml`, so it inherits no
      external secrets (2026-12-16, #1567): `09-openbao-unseal`, deployed after a doco-cd
      restart; OpenBao 2.7.3, static seal `dns-01-1`, single-node Raft (2.7 has no `file`
      storage), listening on `10.1.20.23:8200` (TLS) and `:9201` (metrics only). No other
      container on dns-01 restarted. From the workstation (10.1.10.15) both ports refuse.
- [x] Initialised; transit enabled; `nas-unseal` created with `exportable=true` and
      `allow_plaintext_backup=true` and backed up into break-glass; the backup restored into a
      scratch OpenBao decrypts what the unlocker encrypted (2026-12-16, `unlocker-init.sh`):
      one recovery key; `nas-unseal` aes256-gcm96, exportable, plaintext backup allowed. The
      owner stored `init.json` (recovery key and root token), `nas-unseal.backup` and
      `seal-token.json` in `OpenBao` straight from dns-01; his SHA-256 of each stored document
      matched the host's. `unlocker-restore-check.sh` restored the backup from dns-01 into a
      throwaway local dev server, which decrypted the unlocker's ciphertext. The root token is
      kept, not revoked. `/run/openbao-unseal-init` was then removed.
- [x] The seal policy and the orphan periodic token (`768h`) (2026-12-16): policy
      `nas-unseal` with update on `transit/encrypt/nas-unseal`, `transit/decrypt/nas-unseal`
      and `auth/token/renew-self`; the token is orphan, renewable, period 2764800 s (768h),
      policies `nas-unseal` only (no `default`). Unused until stage 3, it lapses about
      2027-01-17 unless the NAS OpenBao starts using it by then. The same policy unsealed a
      transit-sealed local test instance and renewed without errors (#1567).
- [x] Restarted: unseals by itself (2026-12-16): after `docker restart openbao-unseal`,
      initialised and unsealed, seal type static; the container healthy.
- [x] NetBox: nothing changes for a container; record what was checked (2026-12-16): dns-01
      has no services recorded in NetBox (none for Technitium, Kea or Traefik either), and the
      unlocker uses the host's address 10.1.20.23, already recorded on enp85s0. No change.

### 3. OpenBao on the NAS

- [x] `docker/nas/07-openbao`: Raft on a dataset, `seal "transit"` to `https://10.1.20.23:8200`
      with the CA pinned, behind Traefik at `bao.greyrock.io`, audit device on; a non-default
      compose name and its own document, as for the unlocker (2026-12-16, #1570, merged as
      `f63ce726`): after a doco-cd restart, `openbao`, `openbao-audit-rotate`,
      `openbao-backup` and `node-exporter` (textfile collector) started; no other container
      restarted; no doco-cd warning or error. dexd wrote `bao.greyrock.io` → `10.1.25.21`.
      Flux applied the scrape config, rules and probe (Ready). Traefik routes only to a healthy,
      so unsealed, container (docs updated). Tested locally first (OpenBao 2.7.3): `token =
      "file://…"` works only without a trailing newline; audit devices must be declared in the
      config (2.7 refuses `audit enable`); SIGHUP reopens the audit file. Found after:
      doco-cd's default reconciliation restarted the sealed (so unhealthy) OpenBao twice
      before init, and `openbao-audit-rotate`, sharing its PID namespace, died with it and
      Docker did not restart it. #1572 moves the rotation into the container's own command
      (`start.sh`, tested locally: rotation, a forwarded SIGHUP, a clean stop) and sets
      `reconciliation: false` on the `openbao` document.
      - Seal files (2026-12-16, the owner's nas playbook run, `--tags openbao`):
        `/home/truenas_admin/.config/openbao` 0700, `seal-token` (26 bytes, printable, no
        trailing newline) and `unseal-ca.crt` (CN "OpenBao unseal CA", to 2046-12-11), both
        0400, uid 100, gid 1000.
      - Directories (2026-12-16): `/mnt/tank/apps/openbao` (root, 0755) with `data` and `audit`
        (uid 100, gid 1000, 0700) and `backup` (root, 0700); `/mnt/tank/apps/node-exporter`
        (root, 0755). Plain directories in `tank/apps`, as for zot; no snapshot or replication
        task covers that dataset.
      - Snapshot job's secrets (2026-12-16, made by the owner): R2 bucket
        `home-ops-openbao-backups` with a token for it only, `Cloudflare - R2 - OpenBao Backups`
        (key ID 32 characters, secret 64, endpoint an R2 S3 URL) and `OpenBao Backups - age`, a
        post-quantum hybrid key from age 1.4.0 (`age1pq1…`); the container's age is 1.4.0, as
        on dns-01.
- [x] Initialised with auto-unseal; recovery keys and root token into break-glass (2026-12-16,
      `nas-init.sh`): one recovery key; unsealed through the unlocker, healthy,
      `bao.greyrock.io/v1/sys/health` initialised and unsealed. The first run stopped at the
      policy write (500: the declarative audit device was not ready yet just after init,
      "error fetching salt"); the script now waits for an audited request and resumes from
      `init.json`, and the rerun wrote policy `openbao-snapshot` and the snapshot token
      (root, 0400). The seal token is in use: the unlocker counted token renewals at the NAS
      OpenBao's start and init, so the 2027-01-17 lapse no longer applies. The owner stored
      `init.json` as `NAS OpenBao - init` in `OpenBao`; its SHA-256 matched the host's
      (`a2b3b995…6066`); `/run/openbao-init` removed. The root token is not revoked yet (last
      item).
- [x] Unseal tests: NAS OpenBao restarted with the unlocker up (unseals), then with the unlocker
      stopped (stays sealed, unseals once it returns), then with dns-01 rebooted while the NAS
      OpenBao runs (stays unsealed) (2026-12-16):
      - Unlocker up, `docker restart openbao` (17:27): unsealed with the stored key about 1 s
        after start, healthy, audit records written.
      - Unlocker stopped (17:34:03), `docker restart openbao`: it does not stay sealed: the
        transit seal's start-up test encrypt fails ("Error configuring seal transit … dial
        tcp 10.1.20.23:8200") and the process exits; Docker restarted it 4 times. Unlocker
        started (17:34:45): it unsealed itself, and the NAS OpenBao was unsealed at 17:34:50
        on its next restart. While it loops, its metrics listener is down, so `OpenBaoDown`
        fires rather than `OpenBaoSealed`. Design and NAS README corrected.
      - dns-01 rebooted (17:35:44, back about 17:37, every container up, the unlocker unsealed
        from its key file): the NAS OpenBao stayed up and unsealed; its start time
        (17:34:38) and restart count did not change, and its log has no error or warning in
        that window.
- [x] Snapshot job to R2; a restore into a scratch instance tested (2026-12-16):
      `backup.sh now` uploaded `nas-20261216T223840Z.snap.age` (19,993 bytes before
      encryption, 21,652 in R2); the snapshot age and the unlocker certificate's expiry
      (2036-12-13, 3,650 days) reached Prometheus and the two pending alerts cleared. Drill
      (`nas-restore-check.sh`): the object decrypted on the workstation (hash equal on both
      ends) and restored into a throwaway OpenBao on the NAS with the NAS seal; it unsealed
      again with the restored data (the root key unwrapped by `nas-unseal`), its own root
      token was gone and the snapshot job's token renewed against it; then removed. The first
      two runs sealed after the restore: 2.7 refuses a declared audit device that differs from
      the restored one, even in its description; the drill now copies the running config's
      audit stanza (README).
- [x] Metrics scraped; the alerts above firing in a test
      - Metrics (2026-12-16): Prometheus scrapes both instances (`up` 1, `vault_core_unsealed`
        on both). `OpenBaoAuditFailing` did not fire when OpenBao refused two requests it
        could not audit (17:23): OpenBao creates each failure counter at its first failure,
        already at 1, which `increase()` does not count. The rule now also counts a newly
        appeared counter (#1575; promtool unit test and a backtest on that afternoon's data).
      - Unit tests (2026-12-16, `scripts/openbao/alert-tests.yaml`, run as in its README): all
        five alerts, 15 checks, pass against the deployed rules, including the "metric missing"
        branches and the cases that must stay quiet; a deliberately wrong expectation fails.
      - Live (2026-12-16): the unlocker stopped at 17:47:55; `OpenBaoDown{openbao="unlocker"}`
        pending 17:49:15, firing 17:59:18, active in Alertmanager on the `pushover` receiver;
        Alertmanager's Pushover sends rose by two (firing, resolved), no failures. Unlocker
        started 17:59:54, unsealed itself; the alert resolved. The NAS OpenBao stayed unsealed
        throughout (start time and restart count unchanged).
- [x] OIDC login through Kanidm for the owner, a userpass fallback, then the root token revoked
      - 2026-12-16 (#1579, #1581, `kanidm-provision` #4): Kanidm group `openbao_admins` and
        client `openbao` Ready; the owner ran `nas-owner-login.sh setup`; userpass (`todd`)
        and OIDC (role `owner-cli`, through Kanidm) each gave a token with the `owner`
        policy; `revoke-root` checked both logins, revoked the root token and saw it refused
        (19:52). Found on the way: the 2.7.3 CLI ignores `-address` in direct callback mode
        and needs a port in `BAO_ADDR`, and the server answers a direct login only for a role
        with `callback_mode=direct`, so the UI keeps the role `owner` and the CLI uses
        `owner-cli`. OIDC in the UI fails (`window.opener is null`): Kanidm's
        `Cross-Origin-Opener-Policy` breaks the UI's popup (openbao/openbao#4524); the owner
        keeps Kanidm as it is and uses the CLI token or userpass in the UI.

### 4. Policies and tools

- [x] `scripts/openbao/`: the policy generator (`.doco-cd.yaml` to one policy per host), the
      copy tool (each 1Password item read once and written straight to its `kv/` paths by the
      committed mapping file, nothing on disk), and the inject tool for Talos (2026-12-16):
      `mapping.py` → `mapping.yaml`, 114 items in 130 paths: 39 from the doco-cd files,
      playbooks and Talos, 78 from the ExternalSecrets and PushSecrets as `flate` renders them
      (the hand count in stage 1 had 76), 6 in both, and the 3 workstation values (stage 1's
      111 was that hand count); 9 PushSecret targets to mark. `host_policies.py` writes seven
      host policies, translating `op://` through the mapping until stage 6, and its `--check`
      runs in the `Lint` workflow; it refused a stale policy and another host's path in a test.
      `copy_items.py` and `inject.py`, tested against a local OpenBao 2.7.3 dev server with a
      fake `op`: one `op item get` per item (one `op read` more for a file attachment), none of
      the 33 test values in the output, an existing path compared and never overwritten
      (check-and-set 0), a changed value reported as differing, duplicate labels refused, the
      PushSecret target marked `managed-by=external-secrets`; inject filled every reference,
      failed without output on a missing path or key, and an `agent` token got 403 on
      `kv/admin/talos`. All five vaults' item titles came from `op-sa` (titles only, five
      requests); no value was read.
- [x] Policies and roles for the hosts, External Secrets, agents and the owner, as committed
      files applied by a documented command; the `kv/` mount configured with
      `max_versions=100`
      - Files and command (2026-12-16): `policies/` (owner, `agent`, `external-secrets`,
        `host-<host>`), `roles/approle/` (seven hosts, `claude-code`), `roles/kubernetes/`
        (config, `external-secrets`, `hermes`), applied by `scripts/openbao/apply.py
        plan|kv|policies|roles` (README.md, "Layout, policies and roles"). Locally: each step
        applied, then planned again with no change; drift in a policy and a role showed as
        old -> new; 48 policy checks pass (hosts read only their paths, External Secrets
        writes only `cluster-push/` and the two Kanidm paths, agents write, soft-delete and
        undelete but cannot destroy, change metadata or touch `kv/admin/`); the first run
        found the `kv/+/admin/*` deny ineffective (Auth and policies). AppRole: `dns-01` from
        127.0.0.1 refused by its address binding, `claude-code` logged in with `agent`.
        Host addresses: the NAS's own requests reach OpenBao from `10.1.25.21` (a 403 probe
        from the NAS's shell, read from the audit log; stage 6 checks it from the agent's
        container); dns-01 and dns-02 from their host addresses, the VPS hosts from their
        tunnel addresses (stage 1).
      - On the NAS OpenBao (2026-12-17, the owner's OIDC login, each step after the owner's
        go): `apply.py plan` showed exactly the changes above (only `openbao-snapshot` live
        without a file, kept). `kv` stopped after enabling the mount: the retry for the new
        mount's upgrade matched "upgrad" case-sensitively and OpenBao says "Upgrading"
        (fixed); run again, it set `max_versions=100`. `policies` wrote the nine new policies
        (`owner` unchanged); `roles` enabled `approle/` and `kubernetes/` and wrote the
        config and the eleven roles. A final `plan`: no change in kv, policies or roles.
      - The first nightly audit-log rotation ran (2026-12-17): `audit-2026-12-16.log.gz`
        written at 00:05, a fresh `audit.log`, no "rotation failed" in the OpenBao log.

### 5. Values

- [x] Every mapped item copied by the copy tool (`op-sa`, then the owner's `op` for the rest);
      PushSecret targets marked `managed-by=external-secrets`
      - 2026-12-17, the owner's OIDC login and his own `op` for every item (the service
        accounts had 235 of 1,000 requests left, which doco-cd needed): `mapping.py --check`
        first, current (only image and chart versions had changed since #1583); `kv/` empty
        before. `copy_items.py copy --op op`: 114 items, 130 paths written, none existing,
        nothing differing, exit 0. The 208 mapped fields went to 208 keys; the four items
        split by host (Google Trust Services - EAB, Doco-CD, Kea Sync, Gatus) hold 41
        distinct values, compared by hash, so no value is in two places by the mapping.
        Fields left behind, labels only: `notesPlain` on every item, and usernames, public
        keys, certificate-style metadata (`expires`, `filename`, `hostname`, `type`,
        `valid from`), `Pushover`'s `radarr_token` and `sonarr_token`, the cameras'
        `scrypted`; none is referenced by a consumer (the GTS `kid` the cluster uses is in
        `clusterissuer.yaml`). All 9 PushSecret targets read back with `custom_metadata`
        `managed-by=external-secrets`, version 1.
- [x] Every referenced item present, values match by hash
      - 2026-12-17: `copy_items.py verify --op op`: 130 of 130 paths `same` by SHA-256, none
        missing, none unmarked, exit 0.
- [x] The reference table committed beside the tools
      - 2026-12-17: `scripts/openbao/mapping.yaml` (#1583), with each item's `fields`
        (1Password label to `kv` path and key) and `used_by`; `mapping.py --check` keeps it
        current.

### 6. Docker hosts

Order: nas, dns-02, dns-01, resolver-02, resolver-01, public-edge, fluxer. scrypted-worker and
tailscale-exit-01 read no external secrets; they change only in stage 9 (Ansible).

For each host:

- [x] AppRole and policy; `role_id` and `secret_id` placed by its playbook
      (2026-12-17, all seven hosts: nas #1594, dns-02 #1597, dns-01 #1601, resolver-02 #1604,
      resolver-01 #1606, public-edge #1610, fluxer #1613)
      - nas (2026-12-17, #1594): policy `host-nas` unchanged (`host_policies.py --check`
        passed after the move). The playbook's `openbao-agent` tag, run with the owner's
        OIDC token after his go, made one `secret_id` (one accessor on the role), stored both in
        `kv/admin/approle/nas` (version 1) and placed `openbao-approle/role_id` and `secret_id`
        (uid 100, gid 1000, 0400; directory 0700), equal to the stored values by hash. The
        second run (`--tags doco-cd`) reused them (the three write tasks skipped).
      - dns-02: the dns playbook's `openbao-agent` block, for hosts with `dococd_openbao`
        (inventory); dns-01 keeps its 1Password token until it moves. `host-dns-02` unchanged
        (`host_policies.py --check` and `mapping.py --check` passed after the move). The
        `openbao-agent` tag (`-l dns-02`), run with the owner's OIDC token after his go
        (2026-12-17), made one `secret_id` (one accessor on the role), stored both in
        `kv/admin/approle/dns-02` (version 1) and placed `openbao-approle/role_id` and
        `secret_id` (100:1000, 0400; directories 0700), equal to the stored values by hash.
      - dns-01: the same block; with dns-01 moved no dns host reads 1Password for doco-cd, so
        `dococd_openbao`, the `Read doco-cd's 1Password token` task, `doco_1pw_sa_token` and the
        `1pw_token` secret item are gone. `host-dns-01` unchanged (`host_policies.py --check`
        and `mapping.py --check` passed after the move). The `openbao-agent` tag (`-l dns-01`),
        run with the owner's OIDC token after his go (2026-12-17), made one `secret_id` (one
        accessor on the role), stored both in `kv/admin/approle/dns-01` (version 1) and placed
        `openbao-approle/role_id` and `secret_id` (100:1000, 0400; directories 0700), equal to
        the stored values by hash.
      - resolver-02: the dns playbook's block in `ansible/dns-upstream/playbook.yaml`, for hosts
        with `dococd_openbao` (inventory); resolver-01 keeps its 1Password token until it moves
        (the token read is its own task again, skipped for a moved host). `host-resolver-02`
        unchanged (`host_policies.py --check` and `mapping.py --check` passed after the move).
        The `openbao-agent` tag (`-l resolver-02`), run with the owner's OIDC token after his go
        (2026-12-17), made one `secret_id` (one accessor on the role), stored both in
        `kv/admin/approle/resolver-02` (version 1) and placed `openbao-approle/role_id` and
        `secret_id` (100:1000, 0400; directories 0700), equal to the stored values by hash.
      - resolver-01: the same block; with resolver-01 moved no resolver reads 1Password for
        doco-cd, so `dococd_openbao`, the `Read doco-cd's 1Password token` task,
        `doco_1pw_sa_token` and the `1pw_token` secret item are gone (#1606). `host-resolver-01`
        unchanged (`host_policies.py --check` and `mapping.py --check` passed after the move).
        The `openbao-agent` tag (`-l resolver-01`), run with the owner's OIDC token after his go
        (2026-12-17), made one `secret_id` (one accessor on the role), stored both in
        `kv/admin/approle/resolver-01` (version 1) and placed `openbao-approle/role_id` and
        `secret_id` (100:1000, 0400; directories 0700), equal to the stored values by hash.
      - public-edge: the resolvers' block in `ansible/public-edge/playbook.yaml`, unconditional,
        with `openbao_approle: public-edge` (`inventory_hostname` is the FQDN there) and
        `dococd_config_dir` in the play vars; `Infrastructure/1Password - Doco-CD - public-edge`,
        `doco_1pw_sa_token` and the `1pw_token` secret item are gone. `host-public-edge`
        unchanged (`host_policies.py --check` and `mapping.py --check` passed after the move).
        The `openbao-agent` tag, run with the owner's OIDC token after his go (2026-12-17), made
        one `secret_id` (one accessor on the role), stored both in
        `kv/admin/approle/public-edge` (version 1) and placed `openbao-approle/role_id` and
        `secret_id` (100:1000, 0400; directories 0700), equal to the stored values by hash.
      - fluxer: public-edge's block in `ansible/fluxer/playbook.yaml`, with
        `openbao_approle: fluxer` and `dococd_config_dir` in the play vars;
        `Infrastructure/1Password - Doco-CD - fluxer`, `doco_1pw_sa_token` and the `1pw_token`
        secret item are gone. With fluxer moved no doco-cd reads 1Password. `host-fluxer`
        unchanged (`host_policies.py --check` and `mapping.py --check` passed after the move).
        The `openbao-agent` tag, run with the owner's OIDC token after his go (2026-12-17), made
        one `secret_id` (one accessor on the role), stored both in `kv/admin/approle/fluxer`
        (version 1) and placed `openbao-approle/role_id` and `secret_id` (100:1000, 0400;
        directories 0700), equal to the stored values by hash.
- [x] OpenBao Agent beside doco-cd in `.doco-cd/docker-compose.app.yaml` (its own stack, so
      it needs no external secrets), writing the token file doco-cd reads
      (2026-12-17, all seven hosts: nas #1594, dns-02 #1597, dns-01 #1601, resolver-02 #1604,
      resolver-01 #1606, public-edge #1610, fluxer #1613)
      - nas (2026-12-17, #1594): `doco-cd-openbao-agent` (OpenBao 2.7.3, `bao agent` as the
        image's `openbao` user), healthy once the token file exists; doco-cd depends on it.
        Tested first against a local dev server: bound AppRole login, token written, the
        `secret_id` file kept, the token file kept across an agent restart with OpenBao down.
        The source address, checked before the change with two throwaway containers and the
        audit log: from `doco-cd_default` the NAS reaches OpenBao from `172.16.9.1` (the `apps`
        bridge's gateway, refused by the binding), from the host network from `10.1.25.21`; so
        the agent and doco-cd use `network_mode: host`. After the cutover every AppRole login,
        token renewal and kv read came from `10.1.25.21` with `host-nas`, none refused.
      - dns-02: the same agent, on the `doco-cd_default` bridge with `label:disable` (SELinux),
        healthy after the cutover (2026-12-17); its log shows the AppRole login and the renewal
        process, no error.
        The source address, checked before the change (2026-12-17) with two throwaway
        containers (403 probes) and the audit log: from `doco-cd_default` and from the host
        network alike, `10.1.20.25`, the address the role is bound to; so both stay on the
        bridge.
      - dns-01: dns-02's compose file with `dns-01` paths and names. The source address,
        checked before the change (2026-12-17) with two throwaway containers (403 probes) and
        the audit log: from `doco-cd_default` and from the host network alike, `10.1.20.23`
        (the host's first address, not Kea's `10.1.20.29`), the address the role is bound to;
        so both stay on the bridge.
      - resolver-02: dns-01's compose file with `resolver-02` paths and names, `extra_hosts`
        `bao.greyrock.io:10.1.25.21` on both, no `label:disable` (Docker runs without SELinux
        support there). The source address, checked before the change (2026-12-17) with a
        throwaway container on `doco-cd_default` (403 probe) and the audit log: `10.254.53.6`,
        the tunnel address the role is bound to; so both stay on the bridge.
      - resolver-01: resolver-02's compose file with `resolver-01` paths, names and address.
        The source address, checked before the change (2026-12-17) with a throwaway container
        on `doco-cd_default` (403 probe) and the audit log: `10.254.53.2`, the tunnel address
        the role is bound to; so both stay on the bridge.
      - public-edge: resolver-01's compose file with `public-edge` paths, names and address,
        and its `networks:` block kept (doco-cd on the external `edge` network). The source
        address, checked before the change (2026-12-17) with a throwaway container on `edge`
        (403 probe) and the audit log: `10.254.45.2`, the tunnel address the role is bound to;
        so both stay on `edge`.
      - fluxer: public-edge's compose file with `fluxer` paths, names and address, the
        `networks:` block kept (doco-cd on `edge`). The source address, checked before the
        change (2026-12-17) with a throwaway container on `edge` (403 probe) and the audit log:
        `10.254.46.2`, the tunnel address the role is bound to; so both stay on `edge`.
- [x] `SECRET_PROVIDER: openbao`, `SECRET_PROVIDER_SITE_URL`, the token file; every `op://`
      in `.doco-cd.yaml` replaced by its `kv:` reference
      (2026-12-17, all seven hosts: nas #1594, dns-02 #1597, dns-01 #1601, resolver-02 #1604,
      resolver-01 #1606, public-edge #1610, fluxer #1613); no `op://` left in
      `docker/*/.doco-cd.yaml`
      - nas (2026-12-17, #1594): all 12 references; `mapping.py` now traces a moved `kv:`
        reference back through `mapping.yaml`, so `--check` stays current (the old script
        failed on the change). Before the change, `copy_items.py verify --op op` on the nas's 8
        items: 37 paths `same`, no `DIFFERS`. Cutover: `docker stop doco-cd` right before the
        merge (`4fcaac91`), then the playbook `--tags doco-cd` from `main`, so the 1Password
        doco-cd never read a `kv:` reference.
      - dns-02: all 7 references. Before the change (2026-12-17), `copy_items.py verify --op op`
        on its 6 items (the 5 its `.doco-cd.yaml` names and `Infrastructure/Doco-CD`): 22
        paths `same`, no `DIFFERS`, exit 0. Cutover: `docker stop doco-cd` right before the
        merge (`9dca3928`), then the playbook `--tags doco-cd -l dns-02` from `main`; the
        doco-cd log shows `secret provider initialized` with `openbao`.
      - dns-01: all 15 references (`kv/hosts/dns-01/*`, `kv/shared/technitium`). Before the
        change (2026-12-17), `copy_items.py verify --op op` on its 11 items (the 10 its
        `.doco-cd.yaml` names and `Infrastructure/Doco-CD`): 26 paths `same`, no `DIFFERS`,
        exit 0. doco-cd's parser splits a reference on `:` only, so the key `netbox token`
        resolves as written (`internal/secretprovider/openbao/client.go`).
      - resolver-02: all 10 references (`kv/hosts/resolver-02/*`, `kv/cluster/crowdsec`,
        `kv/cluster/gatus`, `kv/cluster/pushover`, `kv/shared/pushover-gatus`). Before the
        change (2026-12-17), `copy_items.py verify --op op` on its 9 items (the 8 its
        `.doco-cd.yaml` names and `Infrastructure/Doco-CD`): 24 paths `same`, no `DIFFERS`,
        exit 0.
      - resolver-01: all 10 references (`kv/hosts/resolver-01/*`, `kv/cluster/crowdsec`,
        `kv/cluster/gatus`, `kv/cluster/pushover`, `kv/shared/pushover-gatus`). Before the
        change (2026-12-17), `copy_items.py verify --op op` on its 9 items (the 8 its
        `.doco-cd.yaml` names and `Infrastructure/Doco-CD`): 24 paths `same`, no `DIFFERS`,
        exit 0.
      - public-edge: all 9 references (`kv/hosts/public-edge/*`, `kv/cluster/crowdsec`,
        `kv/cluster/gatus`, `kv/cluster/pushover`, `kv/shared/public-edge-acme`,
        `kv/shared/pushover-gatus`). Before the change (2026-12-17), `copy_items.py verify --op
        op` on its 7 items (the 6 its `.doco-cd.yaml` names and `Infrastructure/Doco-CD`): 22
        paths `same`, no `DIFFERS`, exit 0.
      - fluxer: all 6 references (`kv/hosts/fluxer/*`, `kv/cluster/crowdsec`,
        `kv/shared/public-edge-acme`). Before the change (2026-12-17), `copy_items.py verify
        --op op` on its 5 items (the 4 its `.doco-cd.yaml` names and `Infrastructure/Doco-CD`):
        21 paths `same`, no `DIFFERS`, exit 0.
- [x] VPS only: tunnel `AllowedIPs`, public-edge's route, router firewall and `extra_hosts`,
      as listed in stage 1 (2026-12-17, the four VPS hosts)
      - resolver-02 (2026-12-17, after the owner's go): on office-gw the forward accept
        "upstream dns: resolver-02 doco-cd to NAS OpenBao" (new tcp/443 to `10.1.25.21` from
        `wg-resolver-02`) placed right before "upstream dns: drop new from wg-resolver-02", and
        in `docs/network/tools/gen_office_gw.py`; `10.1.25.21/32` in the tunnel's `AllowedIPs`
        through `wg_openbao_address` (`--tags wireguard -l resolver-02`): `wg show` lists it, the
        handshake renewed after the restart, the route to it leaves `wg-home` from
        `10.254.53.6`. `extra_hosts` in the compose file.
      - resolver-01 (2026-12-17): on office-gw the forward accept "upstream dns: resolver-01
        doco-cd to NAS OpenBao" (new tcp/443 to `10.1.25.21` from `wg-resolver-01`) placed right
        before "upstream dns: drop new from wg-resolver-01", and in `gen_office_gw.py`;
        `--tags wireguard -l resolver-01`: `wg show` lists `10.1.25.21/32`, the handshake renewed
        after the restart, the route to it leaves `wg-home` from `10.254.53.2`. `extra_hosts` in
        the compose file.
      - public-edge (2026-12-17): on office-gw the forward accept "public edge: public-edge
        doco-cd to NAS OpenBao" (new tcp/443 to `10.1.25.21` from `wg-public-edge`) placed right
        before "public edge: drop everything else", and in `gen_office_gw.py`; `10.1.25.21/32`
        in `AllowedIPs` in `public-edge.conf.j2` and its route in `public-edge-route.service`,
        applied by `--tags public-edge` after the owner's go for the ingress blip (11:35
        Eastern): `wg show` lists `10.1.25.21/32`, the handshake renewed after the restart, the
        routes to `10.1.25.21` and `10.1.25.41` leave `public-edge` from `10.254.45.2`, public
        HTTPS answered through the VPS again (git 200, idm 303). `extra_hosts` in the compose
        file. The generator also lists "public edge: public-edge to attic on builder", which the
        router does not have; left as it is.
      - fluxer (2026-12-17): on office-gw the forward accept "fluxer: fluxer doco-cd to NAS
        OpenBao" (new tcp/443 to `10.1.25.21` from `wg-fluxer`) placed right before "fluxer:
        drop new from wg-fluxer"; `10.1.25.21/32` in `AllowedIPs` in `wg-home.conf.j2`
        (`--tags wireguard`; wg-quick adds the route): `wg show` lists it, the handshake renewed
        after the restart, the route to it leaves `wg-home` from `10.254.46.2`, and Prometheus
        scraped `fluxer.internal.greyrock.io:9100` with `up` 1 right after the restart.
        `extra_hosts` in the compose file. `gen_office_gw.py` has no `wg-fluxer` at all (no
        interface, address, input accept or drop), so the new accept is not in it either; left
        for the owner rather than half added.
- [x] Checked: every stack deploys on the next poll, no container recreated, doco-cd logs no
      secret errors
      (2026-12-17, all seven hosts: nas #1594, dns-02 #1597, dns-01 #1601, resolver-02 #1604,
      resolver-01 #1606, public-edge #1610, fluxer #1613): no app container recreated on any
      host; only doco-cd's own stack changed, by design (the playbook's start, then one
      redeploy of the agent on doco-cd's first poll), and the next poll recreated nothing
      - nas (2026-12-17): the 10 containers before the cutover kept their IDs (Docker events:
        no app container created, stopped or destroyed). Only doco-cd's own stack changed: the
        playbook's `compose up` (09:54:20 Eastern) created the agent and doco-cd, whose first
        poll then redeployed its own stack once (compose-started containers carry neither
        doco-cd's labels nor its paths): the agent recreated at 09:54:29, doco-cd self-updated
        through the applier at 09:54:39. doco-cd restarted at 09:55:53 to poll again: all 9
        deploy configs `init` success and `pre-deploy` skipped (secrets resolved from OpenBao,
        unchanged), job completed; no warning or error in its log; agent log clean.
      - dns-02 (2026-12-17, #1597): the old doco-cd stopped at 10:30 Eastern, merge
        `9dca3928`, then the playbook `--tags doco-cd -l dns-02` from `main` (the three write
        tasks skipped, the credentials reused, `api_keys` and `webhook_secret` unchanged).
        The 7 app containers kept their IDs (Docker events since 10:29: only doco-cd, its
        agent and the throwaway probe containers created or destroyed). doco-cd's first poll
        (10:30:42) redeployed its own stack once: the agent recreated at 10:30:48, doco-cd
        itself "self service configuration is unchanged"; 6 deploy configs `init` success, 5
        `pre-deploy` skipped, job completed. Restarted at 10:31:59 to poll again: 6 `init`
        success, 6 `pre-deploy` skipped, the agent not recreated. No warning or error in
        doco-cd's log, none in the agent's. Audit log since the cutover: 2 AppRole logins,
        2 renewals and 35 kv reads (`kv/hosts/dns-02/*`, `kv/shared/technitium`), all from
        `10.1.20.25` with `host-dns-02`, none refused.
      - dns-01 (2026-12-17, #1601): the old doco-cd stopped at 10:48:04 Eastern, merge
        `9730dc24`, then the playbook `--tags doco-cd -l dns-01` from `main` (the three write
        tasks skipped, the credentials reused, `api_keys` and `webhook_secret` unchanged; only
        the compose file and `compose up` changed). The 11 other containers, the OpenBao
        unlocker included, kept their IDs (Docker events since 10:47: only doco-cd, its agent
        and the throwaway probe containers created or destroyed). doco-cd's first poll
        (10:48:57, `secret provider initialized` with `openbao`) redeployed its own stack once:
        the agent recreated at 10:49:01, doco-cd itself "self service configuration is
        unchanged"; 9 deploy configs `init` success, 8 `pre-deploy` skipped, job completed.
        Restarted at 10:50:32 to poll again: 9 `init` success, 9 `pre-deploy` skipped, the
        agent not recreated. doco-cd's only warning is "new application version available"
        (0.142.0), no secret error; the agent's log shows the AppRole login and renewal, no
        warning or error. Audit log since the cutover: 2 AppRole logins, 2 renewals and 210 kv
        reads (`kv/hosts/dns-01/*`, `kv/shared/technitium`), all from `10.1.20.23` with
        `host-dns-01`, none refused.
      - resolver-02 (2026-12-17, #1604): the old doco-cd stopped at 11:07:34 Eastern, merge
        `4a5bb269`, then the playbook `--tags doco-cd -l resolver-02` from `main` (the three
        write tasks skipped, the credentials reused, `api_keys` and `webhook_secret` unchanged;
        only the compose file and `compose up` changed). The 7 app containers kept their IDs
        (Docker events since 11:06: only doco-cd, its agent and the throwaway probe containers
        created or destroyed). doco-cd's first poll (11:08:56, `secret provider initialized`
        with `openbao`) redeployed its own stack once: the agent recreated, doco-cd itself
        "self service configuration is unchanged"; 8 deploy configs `init` success, 7
        `pre-deploy` skipped, job completed. Restarted at 11:09:48 to poll again: 8 `init`
        success, 8 `pre-deploy` skipped, the agent not recreated. doco-cd's only warning is
        "new application version available" (0.142.0, #1603), no secret error; the agent's log
        shows the AppRole login and renewal, no warning or error. Audit log since the cutover:
        2 AppRole logins, 2 renewals and 140 kv reads (`kv/hosts/resolver-02/*`,
        `kv/cluster/crowdsec`, `kv/cluster/gatus`, `kv/cluster/pushover`,
        `kv/shared/pushover-gatus`), all from `10.254.53.6` with `host-resolver-02`, none
        refused.
      - resolver-01 (2026-12-17, #1606): the old doco-cd stopped at 11:20:23 Eastern, merge
        `5a1987cb`, then the playbook `--tags doco-cd -l resolver-01` from `main` (the three
        write tasks skipped, the credentials reused; only the compose file and `compose up`
        changed). The 7 app containers kept their IDs (Docker events since 11:19: only doco-cd,
        its agent and the throwaway metrics containers created or destroyed). doco-cd's first
        poll (11:21:27, `secret provider initialized` with `openbao`) redeployed its own stack
        once: the agent recreated, doco-cd itself "self service configuration is unchanged";
        job completed. Restarted at 11:22:19 to poll again: 8 `init` success, 8 `pre-deploy`
        skipped, the agent not recreated. doco-cd's only warning is "new application version
        available" (0.142.0, #1603), no error; the agent's log shows the AppRole login and
        renewal, no warning or error. Audit log since the cutover: 2 AppRole logins, 2 renewals
        and 140 kv reads, all from `10.254.53.2` with `host-resolver-01`, none refused.
      - public-edge (2026-12-17, #1610): the old doco-cd stopped at 11:40:24 Eastern, merge
        `bead1aff`, then the playbook `--tags doco-cd` from `main` (the three write tasks
        skipped, the credentials reused; only the compose file and `compose up` changed). The 5
        app containers kept their IDs (Docker events since 11:39: only doco-cd, its agent and
        the throwaway metrics container created or destroyed). doco-cd's first poll (11:41:32,
        `secret provider initialized`) redeployed its own stack once: the agent recreated at
        11:41:37, doco-cd itself "self service configuration is unchanged"; job completed.
        Restarted at 11:42:13 to poll again: 6 `init` success, 6 `pre-deploy` skipped, the agent
        not recreated. No warning or error in doco-cd's log; the agent's log shows the AppRole
        login and renewal, no warning or error. Audit log since the cutover: 2 AppRole logins, 2
        renewals and 90 kv reads (`kv/hosts/public-edge/*`, `kv/cluster/crowdsec`,
        `kv/cluster/gatus`, `kv/cluster/pushover`, `kv/shared/public-edge-acme`,
        `kv/shared/pushover-gatus`), all from `10.254.45.2` with `host-public-edge`, none
        refused.
      - fluxer (2026-12-17, #1613): the old doco-cd stopped at 12:00:27 Eastern, merge
        `642c5296`, then the playbook `--tags doco-cd` from `main` (the three write tasks
        skipped, the credentials reused; only the compose file and `compose up` changed). The 5
        app containers kept their IDs (Docker events since 11:59: only doco-cd, its agent and
        the throwaway metrics container created or destroyed). doco-cd's first poll (12:01:31,
        `secret provider initialized` with `openbao`) redeployed its own stack once: the agent
        recreated, doco-cd itself "self service configuration is unchanged"; job completed.
        Restarted at 12:02:06 to poll again: 6 `init` success, 6 `pre-deploy` skipped, the agent
        not recreated. doco-cd's only warning is "new application version available", no
        secret error; the agent's log shows the AppRole login and renewal, no warning or error.
        Audit log since the cutover: 2 AppRole logins, 2 renewals and 60 kv reads
        (`kv/hosts/fluxer/*`, `kv/cluster/crowdsec`, `kv/shared/public-edge-acme`), all from
        `10.254.46.2` with `host-fluxer`, none refused.
- [x] Per host:
  - [x] nas (2026-12-17, #1594)
  - [x] dns-02 (2026-12-17, #1597)
  - [x] dns-01 (2026-12-17, #1601)
  - [x] resolver-02 (2026-12-17, #1604)
  - [x] resolver-01 (2026-12-17, #1606)
  - [x] public-edge (2026-12-17, #1610)
  - [x] fluxer (2026-12-17, #1613)

### 7. Cluster

- [x] ClusterSecretStore `openbao` beside `onepassword-connect`; the Kubernetes auth role; a
      `system:auth-delegator` ClusterRoleBinding for the `external-secrets` service account;
      a test ExternalSecret and PushSecret against it
      - 2026-12-17, #1618 (merge `80c8e458`): `kubernetes/apps/external-secrets/openbao/`.
        Before: `mapping.py --check` and `host_policies.py --check` passed; `apply.py plan`
        (the owner's token, read only) no change, so the live `external-secrets` role and
        Kubernetes auth config match their files; `kv/cluster-push/openbao-test` absent.
        After the merge: Kustomization `openbao` Ready at the merge commit, health check
        passed; store `openbao` Ready ("store validated"); ExternalSecret `openbao-test`
        (`kv/cluster/tmdb`, `credential`) Ready, its Secret equal by hash to the kv value
        (version 1); PushSecret `openbao-test` Synced, `kv/cluster-push/openbao-test` version 1,
        key `value` equal by hash to its source Secret, `custom_metadata`
        `managed-by=external-secrets`. Audit log: 5 Kubernetes logins with role
        `external-secrets`, the read of `kv/data/cluster/tmdb`, the push (metadata create,
        data read and update), token lookups and revokes, all from `10.1.20.10` with policy
        `external-secrets`; no refused request since the merge. `onepassword-connect`: its
        store Ready, its Kustomization Ready, 91 of 91 ExternalSecrets in the cluster Ready. Kritika's concern about `system:auth-delegator` answered on the PR (required
        without a reviewer token). Test resources removed in #1619; the owner deleted
        `kv/cluster-push/openbao-test` himself (metadata read 2026-12-17: gone).
- [x] ExternalSecrets moved namespace by namespace (store name and key), including the
      components (`kubernetes/components/cnpg`, `kubernetes/components/kopiur`) and the
      ExternalSecrets inside HelmRelease values; each Ready, each target Secret's data unchanged
      by hash
      - [x] renovate: 2026-12-17, #1620 (merge `65ff6259`), which also taught `mapping.py` to
        read `openbao` references back. Before: `copy_items.py verify --op op` on its 3 items
        all `same`; `renovate-secret` hashed (3 keys); `mapping.py --check` and
        `host_policies.py --check` passed. After: Kustomization `renovate-operator-jobs` Ready
        at the merge commit; ExternalSecret `renovate` Ready on `openbao` (synced 17:21:36
        UTC); `renovate-secret` equal by hash (3 keys). Audit log from 17:20 UTC: a Kubernetes
        login and the reads of `kv/data/cluster/forgejo-renovate`, `github-renovate` and
        `renovate` from `10.1.20.10` with policy `external-secrets` (plus the owner's verify
        reads from `10.1.10.15`); 28 records, none with an error. `onepassword-connect` store
        and Kustomization Ready; 90 of 90 ExternalSecrets Ready (83 on `onepassword-connect`,
        1 on `openbao`, 6 without a store, generators). Kritika 4/5, no findings; its note
        that the OpenBao values were unverified answered on the PR (the verify hashes both
        sides).
      - [x] cert-manager: 2026-12-17, #1623 (merge `f1b4060d`). Before: `copy_items.py verify
        --op op` on `Cloudflare - Cert Manager` and `Google Trust Services - EAB` both `same`;
        both target Secrets hashed (1 key each); `mapping.py --check` and
        `host_policies.py --check` passed. After: Kustomization `cert-manager` Ready and
        Healthy at the merge commit; ExternalSecrets `cert-manager-cloudflare` and
        `cert-manager-gts` Ready on `openbao` (synced 17:27:09 and 17:27:10 UTC);
        `cert-manager-cloudflare-secret` and `cert-manager-gts-secret` equal by hash.
        Audit log from 17:26:30 UTC: 2 Kubernetes logins and the reads of
        `kv/data/cluster/cloudflare-cert-manager` and `google-trust-services-eab` from
        `10.1.20.10` with policy `external-secrets`; 16 records, none with an error.
        `onepassword-connect` store and Kustomization Ready; 90 of 90 ExternalSecrets Ready
        (81 on `onepassword-connect`, 3 on `openbao`, 6 generators); ClusterIssuer `gts`
        Ready. Kritika 3/5 with one finding, that the token note in Current state was too
        broad; answered on the thread (it records the owner's own words).
      - [x] crowdsec: 2026-12-17, #1625 (merge `3e0caaef`). Before: `copy_items.py verify
        --op op` on `Infrastructure - Automation/CrowdSec` `same` (10 keys; the owner's `op`
        prompt was dismissed twice while 1Password was locked, passed once unlocked);
        `crowdsec-secret` hashed (10 keys); `mapping.py --check` and `host_policies.py
        --check` passed. After: Kustomization `crowdsec` Ready at the merge commit;
        ExternalSecret `crowdsec` Ready on `openbao` (synced 17:35:12 UTC); `crowdsec-secret`
        equal by hash (10 keys); no crowdsec pod restarted. Audit log from 17:34:30 UTC: a
        Kubernetes login and 10 reads of `kv/data/cluster/crowdsec` (one per `data` entry) from
        `10.1.20.10` with policy `external-secrets`; 26 records, none with an error.
        `onepassword-connect` store and Kustomization Ready; 90 of 90 ExternalSecrets Ready (80
        on `onepassword-connect`, 4 on `openbao`, 6 generators). Kritika 4/5, no findings.
        `docs/network/public-edge.md` names OpenBao as CrowdSec's source.
      - [x] home-automation: 2026-12-17, #1626 (merge `c3a228d5`, 17:36:50 UTC). Before:
        `copy_items.py verify --op op` on `Kubernetes/scrypted` `same`; `scrypted-secret`
        hashed (1 key); both `--check`s passed. After: Kustomization `scrypted` Ready at the
        merge commit; ExternalSecret `scrypted` Ready on `openbao` (synced 17:37:20 UTC);
        `scrypted-secret` equal by hash; no scrypted pod restarted. Audit log from 17:36 UTC: 2
        Kubernetes logins and the read of `kv/data/cluster/scrypted` from `10.1.20.10` with
        policy `external-secrets`; 16 records, none with an error. `onepassword-connect` store
        and Kustomization Ready; 90 of 90 ExternalSecrets Ready (79 on `onepassword-connect`, 5 on `openbao`, 6
        generators). Kritika 5/5, no findings. The worker's playbook still reads 1Password
        (stage 9).
      - [x] forgejo-runner: 2026-12-17, #1627 (merge `b425ecb9`). Before: `copy_items.py
        verify --op op` on `Kubernetes/Forgejo - Kubernetes Runner` `same` (3 keys, mapped
        `*`); `forgejo-runner-secret` hashed (2 keys); both `--check`s passed. After:
        Kustomization `forgejo-runner` Ready at the merge commit; ExternalSecret
        `forgejo-runner` (`dataFrom.extract`, rewrite and template unchanged) Ready on
        `openbao` (synced 17:39:13 UTC); `forgejo-runner-secret` equal by hash; runner pods
        not restarted. Audit log from 17:38 UTC: a Kubernetes login and the read of
        `kv/data/cluster/forgejo-kubernetes-runner` from `10.1.20.10` with policy
        `external-secrets`; 10 records, none with an error. `onepassword-connect` store and
        Kustomization Ready; 90 of 90 ExternalSecrets Ready (78 on `onepassword-connect`, 6
        on `openbao`, 6 generators). Kritika 4/5, no findings.
      - [x] flux-system: 2026-12-17, #1628 (merge `56806750`). Before: `verify` on `Flux`,
        `Forgejo - Konflate`, `Konflate` all `same`; `konflate-secret` (2 keys) and
        `github-webhook-token-secret` (1 key) hashed; both `--check`s passed. After:
        Kustomizations `konflate` and `flux-instance` Ready at the merge commit;
        ExternalSecrets `konflate` and `github-webhook-token` Ready on `openbao`; both Secrets
        equal by hash. Audit log from 17:40 UTC: 3 Kubernetes logins and the reads of
        `kv/data/cluster/flux`, `forgejo-konflate` and `konflate` with policy
        `external-secrets`; 26 records, none with an error. `onepassword-connect` Ready; 90 of 90
        ExternalSecrets Ready (76, 8 on `openbao`, 6 generators). Kritika 5/5, no findings.
      - [x] dev: 2026-12-17, #1629 (merge `7633e3ec`), the first made by
        `scripts/openbao/move_es.py`. `forgejo-signing-key`, `forgejo-mailer` and `kritika`
        moved; `agentgateway-kritika` left (reads a PushSecret target). Before: `verify` on
        the 5 items all `same`; the 3 Secrets hashed; both `--check`s passed. After:
        Kustomizations `forgejo` and `kritika` Ready at the merge commit; the 3 ExternalSecrets
        Ready on `openbao`, their Secrets equal by hash. Audit log from 17:46 UTC: 4 Kubernetes
        logins and the reads of `kv/data/cluster/cloudflare-email`, `forgejo`,
        `forgejo-kritika`, `kritika-admin`, `openrouter-kritika` with policy
        `external-secrets`; 40 records, none with an error. 90 of 90 ExternalSecrets Ready (73,
        11 on `openbao`, 6 generators); `onepassword-connect` Ready. Kritika found that a
        per-entry `sourceRef` naming the old store would have kept it; fixed in the PR (such an
        ExternalSecret is left for a hand edit; none exists).
      - [x] system: 2026-12-17, #1630 (merge `8e2f68d4`). `move_es.py`: `kopia` and `offsite-sync` (HelmRelease values) and `kopiur-r2`;
        `kopiur-nas` is the kopiur component's. Before: `verify` on the 5 items all `same`; Secrets
        hashed; both `--check`s passed. After: Kustomizations `kopia`, `kopiur-repository`,
        `offsite-sync` Ready at the merge commit, HelmReleases `kopia` and `offsite-sync`
        `UpgradeSucceeded`; the 3 ExternalSecrets Ready on `openbao`, their Secrets equal by hash.
        Audit log from 17:49:30 UTC: the `kv/data/cluster/` reads of `cloudflare-r2-backups`,
        `kopiur`, `truenas-s3-cnpg`, `truenas-s3-kanidm`, `truenas-s3-kopiur` with policy
        `external-secrets`; none refused. 90 of 90 ExternalSecrets Ready (70, 14 on `openbao`, 6
        generators); `onepassword-connect` Ready. Kritika 5/5, no findings.
      - [x] security: 2026-12-17, #1631 (merge `73b3fc37`). `move_es.py`: `kanidm-backup` and `forgejo-kanidm-provision`;
        the Kanidm PushSecrets wait for the third item. Before: `verify` on the 3 items all `same`;
        Secrets hashed; both `--check`s passed. After: Kustomization `kanidm-instance` Ready and
        Healthy at the merge commit; both ExternalSecrets Ready on `openbao`, their Secrets equal by
        hash. Audit log from 17:52 UTC: the reads of `kv/data/cluster/forgejo-kanidm-provision-flux`,
        `kanidm`, `truenas-s3-kanidm` with policy `external-secrets`; 36 records, none with an error.
        90 of 90 ExternalSecrets Ready (68, 16 on `openbao`, 6 generators); `onepassword-connect`
        Ready. Kritika 4/5, no findings.
      - [x] observability: 2026-12-17, #1632 (merge `c747bd80`). `move_es.py`: `alertmanager`, `gatus-cadshosting`,
        `stackdriver-exporter`. Before: `verify` on the 5 items all `same`; Secrets hashed; both
        `--check`s passed. After: Kustomizations `gatus-cadshosting`, `kube-prometheus-stack`,
        `stackdriver-exporter` Ready at the merge commit; the 3 ExternalSecrets Ready on `openbao`,
        their Secrets equal by hash. Audit log from 17:54 UTC: the reads of
        `kv/data/cluster/gatus`, `gatus-fluxer-backup-heartbeat`, `pushover`, `pushover-alertmanager`,
        `stackdriver-exporter` with policy `external-secrets`; 46 records, none with an error. 90 of
        90 ExternalSecrets Ready (65, 19 on `openbao`, 6 generators); `onepassword-connect` Ready.
        Kritika 4/5, no findings. `docs/monitoring/alerting.md` names the OpenBao copies.
      - [x] downloads: 2026-12-17, #1634 (merge `f9cff7a8`). `move_es.py`: the HelmRelease ExternalSecrets of `prowlarr`,
        `radarr`, `sabnzbd`, `sonarr`; `recyclarr` waits for its PushSecret. Before: the 4 items
        `same` in the 17:48 UTC bulk verify (a rerun at 17:57 stopped at the owner's locked 1Password);
        Secrets hashed; both `--check`s passed. After: the 4 Kustomizations Ready at the merge commit,
        HelmReleases `UpgradeSucceeded`; the 4 ExternalSecrets Ready on `openbao`, their Secrets equal
        by hash. Audit log from 17:58 UTC: the reads of `kv/data/cluster/prowlarr`, `radarr`,
        `sabnzbd`, `sonarr` with policy `external-secrets`; 44 records, none with an error. 90 of 90
        ExternalSecrets Ready (61, 23 on `openbao`, 6 generators); `onepassword-connect` Ready. Kritika
        5/5, no findings.
      - [x] selfhosted: 2026-12-17, #1635 (merge `08d5dd23`). `move_es.py`: the HelmRelease ExternalSecrets of `karakeep`,
        `manyfold`, `paperless`, `searxng`, and `nextcloud`. Before: `verify` on the 5 items all
        `same`; Secrets hashed; both `--check`s passed. After: the 5 Kustomizations Ready at the
        merge commit, the 4 HelmReleases `UpgradeSucceeded`; the 5 ExternalSecrets Ready on `openbao`,
        their Secrets equal by hash. Audit log from 18:00 UTC: the reads of `kv/data/cluster/karakeep`,
        `manyfold`, `nextcloud-admin`, `paperless`, `searxng` with policy `external-secrets`; 48
        records, none with an error. 90 of 90 ExternalSecrets Ready (56, 28 on `openbao`, 6
        generators); `onepassword-connect` Ready. Kritika 4/5, no findings.
      - [x] media: 2026-12-17, #1637 (merge `3b71264c`). `move_es.py`: the HelmRelease ExternalSecrets of `bookboss` and
        `plex-image-cleanup`, and `miru`, `posteryard`, `posteryard-plex`; `bookorbit` waits for its
        PushSecret. Before: `verify` on the 8 items all `same`; Secrets hashed; both `--check`s
        passed. After: the 5 Kustomizations Ready at the merge commit, both HelmReleases
        `UpgradeSucceeded`; the 5 ExternalSecrets Ready on `openbao`, their Secrets equal by hash.
        Audit log from 18:02:30 UTC: the reads of `kv/data/cluster/bookboss`, `fanart-tv`,
        `hardcover-bookboss`, `jellyfin-posteryard`, `miru`, `plex`, `posteryard`, `tmdb` with policy
        `external-secrets`; 62 records, none with an error. 90 of 90 ExternalSecrets Ready (51, 33 on
        `openbao`, 6 generators); `onepassword-connect` Ready. Kritika 4/5, no findings.
      - [x] network: 2026-12-17, #1638 (merge `a108d388`). `move_es.py`: the HelmRelease ExternalSecrets of the nine cert
        updaters and `netbox-inbound`, and `externaldns-cloudflare`, `externaldns-technitium`,
        `netbox`, `netbox-superuser`, `unleashed-voucher-manager` (14, 15 items). Before: `verify` on
        the 15 items all `same`; Secrets hashed; both `--check`s passed. After: the 13 Kustomizations
        Ready at the merge commit, the 9 HelmReleases `UpgradeSucceeded`; the 14 ExternalSecrets Ready
        on `openbao`, their Secrets equal by hash. Audit log from 18:05 UTC: 15 Kubernetes logins and
        the reads of each of the 15 `kv/data/cluster/` paths with policy `external-secrets`; 182
        records, none with an error. 90 of 90 ExternalSecrets Ready (37, 47 on `openbao`, 6
        generators); `onepassword-connect` Ready. Kritika 5/5, no findings. The BMC cert-updater
        designs name the `openbao` store.
      - [x] ai: 2026-12-17, #1639 (merge `16019c69`). `move_es.py`: `agentgateway-context7`, `agentgateway-netbox`,
        `agentgateway-cliproxyapi`, `agentgateway-mistral`, `cliproxyapi`, `hermes`, `hermes-forgejo`,
        `home-assistant-mcp`, `netbox-mcp`; the `agentgateway-client-*` ExternalSecrets and
        `agentgateway-hermes` wait for the PushSecrets. Before: the 8 items `same` in the 17:48 UTC
        bulk verify (the owner's token had expired by the PR); Secrets hashed; both `--check`s passed.
        After: Kustomizations `agentgateway-config`, `cliproxyapi`, `hermes`, `home-assistant-mcp`,
        `netbox-mcp` Ready at the merge commit; the 9 ExternalSecrets Ready on `openbao`, their Secrets
        equal by hash. Audit log from 18:15 UTC: the reads of the 8 `kv/data/cluster/` paths with
        policy `external-secrets`; 114 records, none with an error. 90 of 90 ExternalSecrets Ready (28,
        56 on `openbao`, 6 generators); `onepassword-connect` Ready. Kritika 5/5, no findings.
      - [x] kopiur: 2026-12-17, #1640 (merge `ad58ff43`). The component `kubernetes/components/kopiur/secret`:
        `kopiur-nas` in the 10 namespaces that include it. Before: `verify` on `TrueNAS S3 - Kopiur`
        and `Kopiur` `same` (live, the owner's renewed token); every `kopiur-nas-secret` hashed; both
        `--check`s passed. After: Kustomization `cluster-apps` Ready at the merge commit; the 10
        ExternalSecrets Ready on `openbao`, every Secret equal by hash. Audit log from 18:19 UTC: 10
        Kubernetes logins, 10 reads of `kv/data/cluster/kopiur` and 20 of `truenas-s3-kopiur` with
        policy `external-secrets`; 122 records, none with an error. 90 of 90 ExternalSecrets Ready
        (18, 66 on `openbao`, 6 generators); `onepassword-connect` Ready. Kritika 4/5, no findings.
      - [x] cnpg: 2026-12-17, #1641 (merge `9fb60af4`). The component `kubernetes/components/cnpg`: `<app>-postgres-objectstore`
        for the 6 clusters that include it (forgejo, bookorbit, miru, netbox, unimus, miniflux). Before:
        `verify` on `TrueNAS S3 - CNPG` `same` (live); every objectstore Secret hashed; both
        `--check`s passed. After: the 6 Kustomizations Ready at the merge commit; the 6 ExternalSecrets
        Ready on `openbao`, every Secret equal by hash; all 7 Postgres clusters healthy. Audit log
        from 18:22 UTC: 12 reads of `kv/data/cluster/truenas-s3-cnpg` with policy `external-secrets`;
        224 records, none with an error. 90 of 90 ExternalSecrets Ready (12, 72 on `openbao`, 6
        generators); `onepassword-connect` Ready. Kritika 5/5, no findings.
        `docs/backups/restore-from-r2.md` names the openbao path for the R2 switch.
      - [x] anubis: 2026-12-17, #1642 (merge `3f657ac7`). The component `kubernetes/components/anubis` (dev/forgejo's
        `forgejo-anubis` HelmRelease). Before: `verify` on `Kubernetes/Anubis` `same` (live);
        `forgejo-anubis-key` hashed; both `--check`s passed. After: Kustomization `forgejo` Ready at
        the merge commit, HelmRelease `forgejo-anubis` `UpgradeSucceeded`; ExternalSecret
        `forgejo-anubis-key` Ready on `openbao`, its Secret equal by hash. Audit log from 18:23:30 UTC:
        the read of `kv/data/cluster/anubis` with policy `external-secrets`; 16 records, none with an
        error. 90 of 90 ExternalSecrets Ready (11, 73 on `openbao`, 6 generators);
        `onepassword-connect` Ready. Kritika 5/5, no findings.
      - The 9 ExternalSecrets that read PushSecret targets moved with the third item (#1644 to
        #1647); every app ExternalSecret reads `openbao` (2026-12-17).
- [x] PushSecrets (agentgateway clients, kanidm `sso-admin`, recyclarr, bookorbit) writing to
      `kv/`, with the ExternalSecrets that read their targets
      - [x] kguardian client: 2026-12-17, #1644 (merge `10393c77`), which also taught
        `mapping.py` to read `openbao` PushSecrets back. PushSecret
        `ai/agentgateway-client-kguardian` → `cluster-push/agent-gateway-kguardian`, its readers
        `ai/agentgateway-client-kguardian` and `kguardian/agentgateway-kguardian` moved with it.
        Before: the source Secret equal to the kv value by hash, `verify` `same`, both readers'
        Secrets hashed, both `--check`s passed. External Secrets v2.15.0's Vault push
        (`providers/v1/vault/client_push.go`) needs `managed-by=external-secrets` and skips a
        write when the value is equal; `IfNotExists` skips when the path holds the property.
        After: Kustomizations `agentgateway-config` and `kguardian` Ready at the merge commit;
        PushSecret Synced on `openbao`; the path still at version 1 (nothing written); both
        ExternalSecrets Ready on `openbao`, Secrets equal by hash. Audit log: only reads of the
        path's data and metadata with policy `external-secrets`, none refused. Kritika's first
        run stopped with an error; the rerun scored 4/5, no findings.
      - [x] claude-code, hermes and kritika clients: 2026-12-17, #1645 (merge `0424ddba`). The
        three PushSecrets → `cluster-push/agent-gateway-{claude-code,hermes,kritika}`; readers
        the three `ai/agentgateway-client-*`, `ai/agentgateway-hermes`,
        `dev/agentgateway-kritika`. Before: each source Secret equal to its kv value by hash,
        `verify` `same`, the 5 reader Secrets hashed, both `--check`s passed. After:
        Kustomizations `agentgateway-config`, `hermes`, `kritika` Ready at the merge commit; the
        3 PushSecrets Synced on `openbao`, each path still at version 1; the 5 ExternalSecrets
        Ready on `openbao`, Secrets equal by hash. Audit log: only reads, policy
        `external-secrets`, none refused. Kritika 5/5, no findings.
      - [x] kanidm: 2026-12-17, #1646 (merge `6056f6cb`). `sso-admin` →
        `admin/kanidm-admin` and `admin/kanidm-idm-admin`; `zot-kanidm-oauth2-credentials` →
        `cluster-push/kanidm-zot` (the NAS's Zot reads it); the 1Password-only
        `PushSecretMetadata` dropped. Before: Zot's source Secret equal to kv by hash, `verify`
        on `Kanidm - Zot` `same`; the admin paths' values not read (agents never read
        `kv/admin/`), only their metadata; both `--check`s passed. After: Kustomization
        `kanidm-instance` Ready at the merge commit; both PushSecrets Synced on `openbao`; all
        three paths still at version 1 with `managed-by=external-secrets` (nothing written).
        Audit log: only reads of those paths with policy `external-secrets`, none refused.
        Kritika 5/5, no findings.
      - [x] recyclarr and bookorbit: 2026-12-17, #1647 (merge `40932050`). Generator
        PushSecrets with `updatePolicy: IfNotExists` → `cluster-push/recyclarr` and
        `cluster-push/bookorbit`, their ExternalSecrets moved with them (recyclarr also
        `cluster/radarr`, `cluster/sonarr`). v2.15.0's Vault `SecretExists`
        (`providers/v1/vault/client_get.go`) is true when the path holds the property, so the
        push is skipped. Before: readers' Secrets equal to kv by hash, `verify` on the 4 items
        `same`, both paths at version 1 and marked; both `--check`s passed. After: both
        Kustomizations Ready at the merge commit; both PushSecrets Synced ("Existing secrets in
        providers unchanged"), both paths still at version 1; both ExternalSecrets Ready on
        `openbao`, Secrets equal by hash. Audit log: only reads, none refused. Kritika 4/5, no
        findings. All 8 PushSecrets now push to `openbao`; 82 ExternalSecrets read it.
- [x] `onepassword-connect` and its bootstrap secret
      (`kubernetes/bootstrap/kustomize/external-secrets/secret.yaml`) removed; the bootstrap
      docs say how External Secrets reaches OpenBao on a new cluster
      - 2026-12-17, #1650 (merge `d864771f`), the owner's go. Before: Connect's access log
        showed every item last read before or at its move's merge, then only the store's vault
        checks; `flate diff` removed only Connect's 9 documents; both `--check`s passed. The
        bootstrap applies the `openbao` store and binding after External Secrets
        (`docs/platform.md`, "Bootstrap"). After: Kustomizations `cluster-apps`,
        `external-secrets` and `openbao` Ready at the merge commit; Kustomization
        `onepassword-connect` and its HelmRelease, OCIRepository, Deployment, Service,
        ServiceMonitor, ClusterSecretStore, ExternalSecrets and Secrets gone; store `openbao`
        Ready, 82 of 82 ExternalSecrets and 8 of 8 PushSecrets Ready; no Kustomization or
        HelmRelease not Ready. Kritika 5/5, no findings.

### 8. Talos

- [x] `.justfile`'s `op inject` replaced by the inject tool; the templates' `op://` references
      replaced: 2026-12-17, #1654 (merge `a49611c5`). The `template` recipe pipes into
      `scripts/openbao/inject.py`; the 16 references (6 in `cluster.yaml.j2`, 10 in
      `controlplane.yaml.j2`) are `kv:kv:admin/talos:<key>`; `mapping.py` traces them through
      `mapping.yaml` and refuses `op://` there; the bootstrap runbooks say OpenBao must be up
      and unsealed first (userpass while Kanidm is down; a lost NAS OpenBao restored from R2
      with the bucket keys in 1Password). After the merge `mapping.py --check` and
      `host_policies.py --check` passed. Kritika 3/5 (seven findings, all fixed), 3/5 (one, the
      snapshot fetch on a lost NAS, fixed), then 4/5 with none; each answered on its thread.
- [x] The render of every node is unchanged (compared by hash, never printed): 2026-12-17,
      `talos_render_check.sh 9cf47ffb` on main after the merge, kerfuffle (the only node):
      16120 bytes both sides, 0 unresolved, `same`; the same before the merge. The audit log
      shows 6 reads of `kv/data/admin/talos` (19:03 to 19:12 UTC, three renders), all from
      `10.1.10.15` with `default,owner`, none refused. Nothing was applied to a node.

### 9. Ansible

- [x] Every `op read` in `ansible/` replaced; each playbook's `--check` run shows no change
      on its host: 2026-12-17, #1663 (`mapping.py` reads kv references, merge `69bcc4be`),
      then one PR per playbook: tailscale-exit-01 #1668 (`033e84c3`), scrypted-worker #1669
      (`84c073a6`), public-edge #1670 (`967ca18e`), fluxer #1672 (`7e9c1d68`), dns-upstream
      #1673 (`25453d82`), dns #1674 (`43329f95`), nas #1675 (`961533b3`, which also makes
      `mapping.py` refuse `op read` in `ansible/`). Each read goes through
      `scripts/openbao/inject.py`, tagged with its consumers' tags in place of `always`; the
      SSH public key is `ansible/todd.pub` (equal to the 1Password field by hash). The break-glass
      `op document get … --vault OpenBao` reads are unchanged, and `--list-tasks` for
      `--tags openbao` (nas) and `--tags openbao-unseal` (dns) shows no OpenBao read. After
      each merge:
      - Values: every moved reference equal by hash between 1Password and OpenBao
        (`copy_items.py verify --op op`): `Infrastructure/Doco-CD` for all nine hosts (2 keys
        each), the WireGuard items of fluxer, public-edge, resolver-01 and resolver-02 (2
        each), `Docker/Technitium - resolver-01` and `- resolver-02`, `Docker/Cloudflare - R2 -
        Fluxer Backups` (3), `Kubernetes/Gatus - Fluxer Backup Heartbeat` and
        `Kubernetes/scrypted`; all `same`.
      - `--check` on each host (agents skip `openbao-unseal` on dns and `openbao` on nas), run on
        main before, on the branch and on main after: the same recap all three times. No
        change from stage 9: tailscale-exit-01 `changed=3`, scrypted-worker 1, public-edge 1,
        fluxer 0, resolver-01 0 and resolver-02 1, dns-01 2 and dns-02 2, nas 0 (the drift
        under "Learned in stage 9"). The authorized key, doco-cd's secrets, the WireGuard
        profiles, rclone config and the Scrypted cluster secret were `ok` everywhere.
        dns-upstream stops at `technitium | Apply settings` in check mode on main as on the
        branch; its `--tags geo-block` run shows `changed=0`.
      - `mapping.py --check` and `host_policies.py --check` passed after every merge.
      - Audit log: each after-merge run's reads, `kv/data/ansible/<host>/…`,
        `kv/data/hosts/resolver-0N/technitium`, `kv/data/cluster/scrypted` and
        `kv/data/cluster/gatus-fluxer-backup-heartbeat`, all from `10.1.10.15` with
        `default,owner`; no record in any window carried an error (38, 40, 70, 218, 190, 72
        and 148 records).
      - Kritika errored on every PR (its ChatGPT limit). The owner allowed force-merging stage
        9's PRs past that one check once every other check passed (2026-12-17).

### 10. Agents

- [x] Claude Code: its own AppRole credential, created for it and stored in the keyring; the
      `bao` CLI used directly, with a documented login command (no wrapper); `op-sa` and its
      token removed from the workstation (owner, 2026-12-16); the agent
      policy tested: reads, writes, soft-deletes and undeletes on `kv/`; cannot read `kv/admin/`,
      destroy a version, delete metadata or change `max_versions`
      - 2026-12-17, #1677 (merge `fd6a7643`). After the owner's go, with his OIDC
        token (`ttl` 4485 s): `apply.py plan` showed only `auth/approle/role/claude-code`
        `secret_id_bound_cidrs` and `token_bound_cidrs` `[]` -> `10.1.10.15`, `10.1.10.20`;
        `apply.py roles` applied it and planned no change after. One `secret_id` made; it and
        the `role_id` went straight into KWallet (`secret-tool`, 36 bytes each), nothing
        printed. The documented login gave a token with `agent`, ttl 3599 s, bound to both
        addresses. On `kv/scratch/claude-code-stage10` with that token, 16 of 16 as expected:
        write v1 and v2, read, metadata read, soft-delete v2 and undelete v2 allowed; destroy,
        `metadata put -max-versions=1`, `metadata delete`, and read, list, metadata read,
        delete, undelete and write under `kv/admin/` refused (403). The path was then
        soft-deleted (versions 1 and 2, neither destroyed). The audit log shows every request
        from `10.1.10.15` with policies `agent`, `default`, and `permission denied` on each
        refused one. op-sa's KWallet token was removed by the owner (lookup returns 0 bytes);
        the `~/.local/bin/op-sa` wrapper is on stage 11's cleanup list.
- [x] Dotfiles (`greyrock-labs/dotfiles`, chezmoi): `[secret] command = "bao"` in place of
      `[onepassword]`; every `onepasswordRead` replaced by `secretJSON` on `kv/workstation/`
      (the mise GitHub token, in both `config.toml.tmpl`'s `credential_command` and
      `secrets.env.toml.tmpl`); the sops age keys from `kv/admin/sops-age-keys`;
      the SSH signing public key, not a secret, written into the templates. `chezmoi apply`
      runs with the owner's OpenBao login, never an agent's: the agent policy cannot read
      `kv/admin/`, so an agent cannot render the age keys, by design. The owner's
      `chezmoi apply --dry-run` shows no change to the rendered files
      - [x] 2026-12-17, dotfiles #14 (merge `ba4e276`); the public key is
        `.personal.ssh_public_key` (equal by hash to `ansible/todd.pub`), `openbao` a global
        mise tool, the service-account mode gone. Rendered against a scratch config,
        `~/.config/git/config` and `~/.ssh/allowed_signers` were identical by hash;
        `kv/workstation/github-mise` equal by hash to the rendered `secrets.env.toml`. The
        owner ran `chezmoi init`, `chezmoi apply ~/.config/mise/config.toml` and
        `chezmoi status`: only `.config/kwinrulesrc` (KDE's own edits, from dotfiles #12) and
        the mise-packages script (keyed to `config.toml.tmpl`'s hash) listed; no secret-bearing
        file (age keys, `secrets.env.toml`, git config, `allowed_signers`, the sudo-key script)
        differs. The owner then ran `chezmoi apply`: `keys.txt` and `secrets.env.toml` kept
        their 2026-12-15 modification times (equal, not rewritten), mise's `credential_command`
        is `bao`, and `bao` runs outside the repository.
- [x] Hermes: a token through Kubernetes auth with the agent policy (its service account bound
      to `system:auth-delegator`); its PVC has no 1Password access to replace (stage 1)
      - 2026-12-17, #1678 (merge `b66bdc4f`): Kustomization applied that revision, HelmRelease
        upgraded, pod ready with the projected token at `/mnt/secrets/openbao/token` and
        `BAO_ADDR`. `openbao = "2.7.3"` added to the PVC's `/opt/data/shared/mise.toml` and
        installed. From the pod: login with `agent`, ttl 3600, renewable; metadata read of
        `kv/cluster/kopiur` allowed, `kv/admin/talos` refused (403); the audit log shows them
        from `10.1.20.10` with `agent`.
- [x] `.agents/instructions/openbao.instructions.md`: when an agent may write or delete, and
      what it reports after each (path, version, and how to undo it): #1677, Hermes' login
      #1678, `umask 077` in this tick's PR
- [x] Docs and commands that read 1Password (`op-sa` in `docs/backups/restore-from-r2.md` and
      `docker/dns-01/README.md`, `op read` in `docker/fluxer/README.md`'s restore, others found
      by search) changed to `bao`
      - 2026-12-17, #1679 (merge `68c435d3`): `mapping.py` reads no 1Password (refuses
        `onepassword-connect`), `copy_items.py` defaults to the owner's `op`, the R2 restore and
        Fluxer restore read `bao`, the three EAB-key commands write
        `kv/hosts/<host>/google-trust-services-eab`. After the merge `mapping.py --check` and
        `host_policies.py --check` passed on main. A search afterwards found only break-glass
        reads (the OpenBao restore's R2 keys and age key, the userpass fallback, `op document`
        of the `OpenBao` vault) and `copy_items.py`.

### 11. Off 1Password

- [x] Search again: no automated consumer left
      - 2026-12-17: this repository (every `op` call, `op://`, `OP_*`, `onepassword`), the nine
        Docker hosts (token files, an `op` binary, `OP_*` env and 1Password mounts in every
        running container, systemd, cron, doco-cd and container config), the cluster (stores,
        secrets, `OP_*` env in every pod), the Hermes PVC (config, bin, cron, hooks, skills,
        profiles; its secrets command reads a mounted file), the workstation (`~/.config`,
        `~/.local/bin`, the Claude and Codex config, `OP_*` env; `~/.claude/CLAUDE.md` now
        names OpenBao) and the other six Forgejo repositories with their Actions secrets.
        Found only the cleanup list's seven `1pw_token` files and the `op-sa` wrapper; the
        Hermes PVC's hits are caches and an old home-ops clone, the dotfiles' the 1Password
        app and its SSH agent. `mapping.py` and `host_policies.py` now refuse `op://` in
        `.doco-cd.yaml` (stage 11 PR).
- [x] Revoked: the seven doco-cd service accounts, op-sa, the Connect server and its token
      - 2026-12-17: the owner deleted every 1Password service account and the Connect server.
        Afterwards: every ExternalSecret and PushSecret Ready (96), store `openbao` valid,
        Hermes' and Claude Code's logins give `agent`, doco-cd logs without an error on all
        nine hosts, and the audit log has no denial but stage 10's expected test refusals.
- [x] Cleanup list (owner, 2026-12-17: everything left in place along the way is cleaned up
      here, each removal stated and done after the owner's go; one-time cleanup by hand, never
      as a playbook task):
  - [x] The old doco-cd 1Password token files on every moved host: nas
        (`/home/truenas_admin/.config/doco-cd/1pw_token`), dns-02
        (`/var/opt/doco-cd/1pw_token`), dns-01 (`/var/opt/doco-cd/1pw_token`), resolver-02
        (`/var/opt/doco-cd/1pw_token`), resolver-01 (`/var/opt/doco-cd/1pw_token`), public-edge
        (`/var/opt/doco-cd/1pw_token`), fluxer (`/var/opt/doco-cd/1pw_token`)
        - 2026-12-17, after the owner's go: removed by hand on all seven (`sudo rm`), a
          `test -e` afterwards finds none.
  - [x] In the 1Password console (the owner's): the seven doco-cd service accounts and
        `op-sa` deleted with their tokens, the Connect server deleted, and the items holding
        their tokens (`Infrastructure/1Password - Doco-CD - <host>`, the Connect credentials and
        token) deleted
        - 2026-12-17: the owner deleted every service account and the Connect server; the
          owner's labels-only listing of Infrastructure and Kubernetes the same day has no
          `1Password - Doco-CD` or `1Password Connect` item left. op-sa's token item is in his
          `Private` vault, which agents do not read.
  - [x] op-sa's token removed from the workstation (stage 10) and the Connect bootstrap secret
        from the cluster (stage 7), if either is still there; op-sa's token is gone (2026-12-17),
        its wrapper `~/.local/bin/op-sa` is still there
        - 2026-12-17, after the owner's go: the wrapper removed; the Connect bootstrap secret
          was already gone (no secret matching `onepassword` or `connect` in the cluster).
  - [x] The NAS OpenBao: `kv/scratch/claude-code-stage10`'s metadata (both versions
        soft-deleted in stage 10; `bao kv metadata delete` with the owner's login)
        - 2026-12-17, after the owner's go, with his token (`ttl` 3436 s): deleted; a
          metadata read finds no value at the path.
- [x] Docs: CLAUDE.md/AGENTS.md secrets section, the add-app and add-docker-app skills,
      `docs/platform.md`, `docs/operations.md`, READMEs; every `op://` left in the repository
      is in break-glass instructions only
      - 2026-12-17, stage 11 PR: AGENTS.md's secrets and owner-commands lines, `docs/README.md`,
        `docs/overview.md`, the dns-01, scrypted and forgejo-runner READMEs and
        `scripts/openbao/README.md`; the skills, `docs/platform.md` and `docs/operations.md`
        were already current. Every `op://` left is break-glass (the seal files, the userpass
        fallback, the OpenBao restore's R2 and age keys), `copy_items.py` (the owner's `op`) or
        the tools' refusal.
- [x] The copied items left in 1Password are the owner's to clean up (owner, 2026-12-16); this
      stage only removes every automated way to read them
      - 2026-12-17: the owner moved the three break-glass items out of `Docker` into `OpenBao`
        and deleted `Docker`; a labels-only review of the other four vaults (with his go)
        is in the stage 12 handoff.

### 12. This plan deleted

## Open questions for the owner

- After stage 11, before this plan is deleted: OIDC login in the OpenBao UI, blocked by
  Kanidm's `Cross-Origin-Opener-Policy: same-origin` (`scripts/openbao/README.md`, "Owner
  logins"; openbao/openbao#4524). The owner has more questions to discuss (2026-12-17).
