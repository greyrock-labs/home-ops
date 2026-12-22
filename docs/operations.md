# How things operate

How a change moves from a branch to running infrastructure, what checks it on the way, and what
happens around it. What is expected of the person or agent making the change is policy, and
lives in [AGENTS.md](../AGENTS.md) under "How work is expected to happen".

## The life of a change

1. **Branch and commit.** Work happens on a branch of
   `git.greyrock.io/greyrock-labs/home-ops` (Forgejo). Commit subjects follow Conventional
   Commits with a scope, for example `feat(kea): …`, `fix(container): …`, `docs(network): …`.
2. **Validate locally.** Use the mise-managed tools. For Kubernetes changes, render the impact
   with `flate`:

   ```sh
   flate test all --path ./kubernetes/flux/cluster
   flate diff all --path ./kubernetes/flux/cluster --base origin/main
   ```

   `flate` reads the working tree, so commit every new file before trusting a clean render.
3. **Open a pull request** against `main`. These run on it:
   - **Lint** (`.forgejo/workflows/lint.yaml`) and **Labeler** (`.forgejo/workflows/labeler.yaml`).
   - **Docs check** (`.forgejo/workflows/docs-check.yaml`) fails a change to `kubernetes/`,
     `docker/`, `ansible/` or the `just` recipes that touches no Markdown, unless a commit or the
     description has `Docs: none - <reason>`. Renovate branches are exempt. The same script
     (`.forgejo/scripts/docs_check.py`) blocks `git push` and PR creation in Claude Code and
     Codex sessions through `.claude/settings.json` and `.codex/hooks.json`, respectively.
     In Codex, review and trust the hook using `/hooks` before it can run; new or changed hooks
     are skipped until trusted.
   - **konflate** (`kubernetes/apps/flux-system/konflate/`) renders the Flux tree for the PR,
     posts a status check and a comment with the rendered diff, and verifies images.
   - **kritika** (`kubernetes/apps/dev/kritika/`) posts an AI code review. `.kritika.yaml` gives
     it `AGENTS.md` and `.agents/instructions/pr-review.instructions.md` as context, loads the
     `renovate-review` skill into every review, and gives its runners `flate` and `crane` (pinned
     there, bumped by Renovate); it also picks up the rule files in `.agents/rules/` and the other skills in
     `.agents/skills/`. It reads
     these from `main`, so a change to them applies from the next pull request on. It scores
     every PR from 0 to 5. `Kritika / Review` fails below 5 on Renovate's PRs only; on any other
     PR the score and findings are advice and the check passes. A finding that does not apply is
     answered on the thread and re-run with `@lab-assistant review`.
4. **Merge.** Squash merge, branch deleted. Merging is deploying: there is no separate release
   step. Branch protection on `main` (home-ops, esphome-config, unleashed-voucher-manager,
   dexd-technitium, renovate-config) requires `Kritika / Review` and each repository's CI jobs,
   and refuses direct pushes. Admins can still force-merge past a failing check; only the owner
   does.
5. **Deploy.** Depends on what changed; see below.
6. **Watch.** Flux reports failures to Alertmanager (`kubernetes/components/flux-alerts/`), and
   from there to Pushover.

## How each part is deployed

### Kubernetes (`kubernetes/`)

Flux does not read Forgejo directly. Forgejo push-mirrors the repository to
`github.com/greyrock-labs/home-ops` on every commit, and the `FluxInstance`
(`kubernetes/apps/flux-system/flux-instance/`) syncs from the mirror. A GitHub webhook calls the
Flux `Receiver`, which refreshes the `flux-system` GitRepository; every Kustomization then
reconciles on the new revision. The 1-hour interval on the GitRepository and Kustomizations is
only a fallback for a missed webhook.

The entry point is `kubernetes/flux/cluster/ks.yaml` (`cluster-apps`). It applies
`kubernetes/apps/` and patches every HelmRelease with shared install and upgrade defaults: CRDs
created and replaced, retry on install failure, remediation with two retries on upgrade.

After a merge, check the Flux object's conditions once its last applied revision equals the
merge commit. A Kustomization or HelmRelease that stays failed after its cause is cleared (for
example after a node reboot) is suspended and resumed. Changes made with `kubectl` to
Flux-managed objects are reverted at the next reconcile.

### Docker hosts (`docker/<host>/`)

Each host runs doco-cd (`docker/<host>/.doco-cd/`, configured by `docker/<host>/.doco-cd.yaml`).
It polls `main` every 5 minutes and deploys each stack directory one level deep. Stack directories are
numbered for order (`01-traefik`, `02-technitium`, …). Deletion is on: removing or renaming a
stack directory removes the running stack.

The `dns` (dns-01, dns-02), `dns-upstream` (resolver-01), `public-edge` and `fluxer`
playbooks authorize two keys for `todd`: yours
(`ansible/todd.pub`) and Claude Code's (`ansible/tank.pub`, private half in OpenBao
`kv/workstation/forgejo-tank`). There is no separate account, so on the hosts Claude Code's
actions appear as `todd`. On the NAS (TrueNAS, users managed in its UI) the key is saved on
`truenas_admin`.

doco-cd updates itself: the `name: doco-cd` document in each `.doco-cd.yaml` deploys
`.doco-cd/docker-compose.app.yaml` with `SELF_UPDATE_ENABLED`, so a merged doco-cd bump is applied
at the next poll. With `container_name` set it uses the `applier` strategy, a short restart per
update. Ansible only bootstraps doco-cd on a new host. Each host has its own
doco-cd credentials and its own API key and webhook secret (`api_secret_<host_>` and
`webhook_secret_<host_>` in the `Doco-CD` item). The nas, dns-01, dns-02, resolver-01,
public-edge and fluxer read their secrets from OpenBao through their own AppRoles
([docker/nas/README.md](../docker/nas/README.md#doco-cd-and-openbao),
[docker/dns-01/README.md](../docker/dns-01/README.md#doco-cd-and-openbao),
[docker/resolver-01/README.md](../docker/resolver-01/README.md#doco-cd-and-openbao),
[docker/public-edge/README.md](../docker/public-edge/README.md#doco-cd-and-openbao),
[docker/fluxer/README.md](../docker/fluxer/README.md#doco-cd-and-openbao)).

### Hosts (`ansible/`)

Playbooks are run by hand from a workstation, as written; there is no automation that applies
them. Each host has its own directory (`ansible/nas/`, `ansible/public-edge/`, `ansible/fluxer/`;
`ansible/dns/` for dns-01 and dns-02, `ansible/dns-upstream/` for resolver-01).

### NixOS hosts

tailscale-exit-01 and resolver-02 run NixOS, configured in [nix-config](https://git.greyrock.io/greyrock-labs/nix-config/src/branch/main/docs/servers/README.md)
(`nixos/hosts/<host>/`) and deployed by comin, which pulls nix-config's `main`. Neither
doco-cd nor Ansible manages them; they authorize the same two keys for `todd` as the playbooks above.
resolver-02's OpenBao Agent logs in with its AppRole; its policy `host-resolver-02` is generated from
`scripts/openbao/nixos_hosts.yaml` ([scripts/openbao/README.md](../scripts/openbao/README.md)).

### Talos (`kubernetes/talos/`)

Templates are rendered with `minijinja-cli` and `scripts/openbao/inject.py`, which reads
`kv/admin/talos` from OpenBao with the owner's login, and applied by hand with the `just talos`
recipes (`apply-node`, `upgrade-node`, `upgrade-k8s`, …), each of which asks for
confirmation. Versions are pinned in `kubernetes/talos/version.yaml` and updated by Renovate.
Rendered output contains real credentials: never paste or commit it.

### Network gear

Routers, switches and access points are configured on the devices over SSH, then recorded in
NetBox in the same task. NetBox also drives two automatic syncs: DHCP reservations to Kea, and
DNS names to Technitium.

## Dependency updates

- **Renovate** runs in the cluster (`kubernetes/apps/renovate/renovate-operator/`) every hour
  against Forgejo. Repository settings are in `.renovaterc.json5`, which extends the shared
  `greyrock-labs/renovate-config` presets and the local presets in `.renovate/`.
- **Renovate automerges** every update once Kritika scores it 5 and the required checks pass
  (the shared preset turns automerge on; branch protection on `main` requires `Kritika / Review`
  and CI). High-risk updates always wait for the owner (`.renovate/autoMerge.json5`): Talos and
  Kubernetes, Cilium, Flux, CloudNativePG, miroir, kopiur, doco-cd and fluxer.
- Renovate PRs left open (Kritika below 5, or high-risk) are worked through with the owner,
  following the
  [renovate-review skill](../.agents/skills/renovate-review/SKILL.md).

## Housekeeping

- **Workaround check** (`.forgejo/workflows/workaround-check.yaml`, Mondays): finds comments that
  say "remove once" or "drop once" followed by an upstream issue or PR link, and opens a Forgejo
  issue when that upstream fix lands. Mark every temporary workaround that way.
