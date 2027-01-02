# How things operate

How a change moves from a branch to running infrastructure, what checks it on the way, and what
happens around it. What is expected of the person or agent making the change is policy, and
lives in [AGENTS.md](../AGENTS.md) under "How work is expected to happen".

## The life of a change

1. **Branch and commit.** Work happens on a branch of
   [greyrock-labs/home-ops](https://github.com/greyrock-labs/home-ops) on GitHub. Commit subjects follow
   Conventional Commits with a scope, for example `feat(kea): …`, `fix(container): …`, `docs(network): …`.
2. **Validate locally.** Use the mise-managed tools. For Kubernetes changes, render the impact
   with `flate`:

   ```sh
   flate test all --path ./kubernetes/flux/cluster
   flate diff all --path ./kubernetes/flux/cluster --base origin/main
   ```

   `flate` reads the working tree, so commit every new file before trusting a clean render.
3. **Open a pull request** against `main`. These run on it:
   - **CI** (`.github/workflows/ci.yaml`) lints the workflows and every YAML file, compares the OpenBao host
     policies and nix-config's DNS names with this repository, runs the offline Python tests (the `test_*.py`
     files), and labels the pull request. When
     `kubernetes/` changed, it also renders everything Flux applies (`flate test`) and checks that each
     image the change adds exists in its registry. Its last job, `Build Success`, is the required check
     that stands for all of them.
   - **Docs check** (`.github/workflows/docs-check.yaml`, required as `Docs updated`) fails a change to
     `kubernetes/` or the `just` recipes that touches no Markdown, unless a commit or the
     description has `Docs: none - <reason>`. It runs again when the description is edited, and
     Renovate branches are exempt. The same script (`.github/scripts/docs_check.py`) blocks
     `git push` and PR creation in Claude Code sessions through `.claude/settings.json`.
   - **kritika** (`kubernetes/apps/kritika-system/kritika/`) posts an AI code review. `.kritika.yaml` loads the
     `reviewing-pull-requests` skill into every review and gives its runners `flate` (pinned
     there, bumped by Renovate); it also picks up the other skills in
     `.agents/skills/`. It reads these from the commit where a PR branched off `main`, so a
     change to them reaches an open PR once it is rebased. It reviews
     `docs/` like everything else, also in a PR that changes nothing else, because it catches
     errors there. It skips a PR from a fork, and a release PR, where its check passes and the comment
     `@greyrock-kritika review` asks for a review anyway. It scores
     every other PR from 0 to 5. `Kritika / Review` passes
     whatever the score and fails only when the review itself does. Renovate's PRs also need an
     approval ([Dependency updates](#dependency-updates)); on any other PR the score and findings are advice. Findings are
     answered in one ordinary PR comment, because every reply in a thread
     starts another model run. Only threads that are fixed or do not apply are resolved: resolving one
     dismisses its finding, and the next score leaves it out. A review that failed is re-run with the comment
     `@greyrock-kritika review`.
4. **Merge.** Squash merge, branch deleted. Merging is deploying: there is no separate release
   step. The ruleset `Main` requires `Kritika / Review`, `Build Success` and `Docs updated`, and
   refuses direct pushes. Each check counts only from its own app: `Kritika / Review` from the GitHub
   App `greyrock-kritika`, the other two from GitHub Actions. Admins can still merge a pull request past a failing check; only the owner
   does. The ruleset `Renovate approval` holds Renovate's PRs until they are approved (see
   [Dependency updates](#dependency-updates)). Workflows of outside contributors' pull requests wait for approval.
5. **Deploy.** Depends on what changed; see below.
6. **Watch.** Flux reports failures to Alertmanager (`kubernetes/components/flux-alerts/`), and
   from there to Pushover.

## How each part is deployed

### Kubernetes (`kubernetes/`)

The `FluxInstance` (`kubernetes/apps/flux-system/flux-instance/`) syncs from
`github.com/greyrock-labs/home-ops`. A GitHub webhook calls the Flux `Receiver`, which refreshes the `flux-system` GitRepository; every Kustomization then
reconciles on the new revision. The 1-hour interval on the GitRepository and Kustomizations is
only a fallback for a missed webhook.

The entry point is `kubernetes/flux/cluster/ks.yaml` (`cluster-apps`). It applies
`kubernetes/apps/` and patches every HelmRelease with shared install and upgrade defaults: CRDs
created and replaced. A failed install or upgrade is retried every 5 minutes until it succeeds and is never
rolled back (`DefaultToRetryOnFailure` on helm-controller, set in the `FluxInstance`), so a bad upgrade
stays in place until a fix or a revert is merged. If the upgrade already migrated the app's database, a revert
also needs the database [restored](backups/README.md) from before the migration.

After a merge, check the Flux object's conditions once its last applied revision equals the
merge commit. A Kustomization or HelmRelease that stays failed after its cause is cleared (for
example after a node reboot) is suspended and resumed. Changes made with `kubectl` to
Flux-managed objects are reverted at the next reconcile.

### NixOS hosts

nas, tailscale-exit-01, dns-01, dns-02, resolver-01, resolver-02, public-edge and fluxer run NixOS, configured in [nix-config](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/README.md)
(`nixos/hosts/<host>/`) and deployed by comin, which pulls nix-config's `main`. They authorize two keys for `todd`, both in nix-config: yours
(`nixos/keys/todd.pub`) and Claude Code's (`nixos/keys/tank.pub`). There is no separate account, so on the hosts Claude Code's actions appear as `todd`.
The hosts have their secrets from sops files in nix-config, but dns-01 and dns-02: their OpenBao Agents log in with their AppRoles; their policies `host-<host>` are generated from
`scripts/openbao/nixos_hosts.yaml` ([scripts/openbao/README.md](../scripts/openbao/README.md)).

### Talos (`kubernetes/talos/`)

Templates are rendered with `minijinja-cli` and `op inject`, which reads the item
`talos-machine-secrets` in the 1Password vault `Infrastructure` with the owner's login, and applied
by hand with the `just talos` recipes (`apply-node`, `upgrade-node`, `upgrade-k8s`, …), each of which asks for
confirmation. Versions are pinned in `kubernetes/talos/version.yaml` and updated by Renovate.
Rendered output contains real credentials: never paste or commit it.

### Network gear

Routers, switches and access points are configured on the devices over SSH, then recorded in
NetBox in the same task. NetBox also drives two automatic syncs: DHCP reservations to Kea, and
DNS names to Technitium.

## Dependency updates

- **Renovate** is the hosted Mend Renovate app, installed on selected repositories. Repository
  settings are in `.renovaterc.json5`, which extends the shared
  [greyrock-labs/renovate-config](https://github.com/greyrock-labs/renovate-config) presets and the
  local presets in `.renovate/`.
- **Renovate automerges** every update once it has one approval and the required checks pass (the
  shared preset turns automerge on for all of them). Kritika approves an update that scores 5 and
  that it rates at most medium risk. Any other one waits until the owner approves it, and then merges by itself.
  The ruleset `Renovate approval` requires the approval on `main` and drops it when a push
  changes the PR's diff. GitHub counts an approval from any account with write access; agents never
  approve one. The ruleset exempts `doonga`
  and `greyrock-agent-smith`, whose merges need no approval but still need the checks in `Main`.
  The same ruleset is in esphome-config, unleashed-voucher-manager and renovate-config.
  Kritika never approves a change to `.kritika.yaml` or `.agents/skills/`, so the `flate` bump
  there waits too. Talos and Kubernetes, Cilium, Flux, CloudNativePG, miroir, kopiur and Silo always
  wait for the owner: `confidence.floors` in `.kritika.yaml` rates a change to their paths at least high risk.
- Kubernetes patch and minor releases get separate PRs (`.renovate/groups.json5`).
- GitHub Actions from outside the `actions` organization wait until a release is 3 days old
  (`.renovate/githubActions.json5`).
- Renovate PRs left open (not approved by Kritika) are worked through with the owner,
  following the
  [reviewing-pull-requests skill](../.agents/skills/reviewing-pull-requests/SKILL.md).

## Housekeeping

- **Workaround check** (`.github/workflows/workaround-check.yaml`, Mondays): finds comments that
  say "remove once" or "drop once" followed by an upstream issue or PR link, and opens an
  issue when that upstream fix lands. Mark every temporary workaround that way.
