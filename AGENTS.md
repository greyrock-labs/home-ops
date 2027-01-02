# Repository instructions

Canonical, agent-independent repository policy. `CLAUDE.md` and `.claude/skills` are symlinks to it and to `.agents/skills/`; `.claude/rules/` links the instructions Claude Code loads by file path. Shared policy lives here, task workflows in `.agents/skills/`, conditional guidance in `.agents/instructions/`; do not duplicate policy elsewhere. Personal preferences, credentials, permissions and MCP config belong in user-level config, not this repo.

## Project conventions

- GitOps: Flux reconciles `kubernetes/` soon after merge, so consider rendered resources and deployment impact, not only the source diff. Apps live in `kubernetes/apps/<namespace>/<app>/`; follow neighboring apps. There is no shared-base or multi-cluster overlay layout.
- `metadata.namespace` is intentionally omitted on app HelmReleases and Flux Kustomizations: the namespace kustomization sets the Kustomization's namespace and each app's Kustomization sets `spec.targetNamespace`. Do not add or flag namespaces without checking that chain.
- Prefer `@sha256:` image digests (Renovate maintains them). A hand-made bump uses the plain version tag: no digest, no draft waiting for one, leave other digests alone. Helm chart sources use `OCIRepository.spec.ref.tag` or a version selector, never digests.
- Workloads normally use a HelmRelease with `spec.chartRef` to a per-app `OCIRepository` (see the add-app skill). Existing raw manifests and operator-managed resources are not violations.
- Editing YAML: read `.agents/instructions/sorting.instructions.md`, avoid unrelated sorting churn, never reorder config embedded in string fields.
- Dependency reviews need upstream evidence (release notes, changelogs, source diffs, image metadata), not only Renovate's description. Report missing evidence as unverified; never invent tool results or compatibility claims.
- Docs state a version only when it is part of the fact ("fails before 1.1.0"), never to record what is deployed or reviewed. Keep component docs beside their configuration; do not copy another home-ops repository's paths, architecture or commands without checking this tree.
- Every change updates the docs it makes stale (`docs/`, READMEs, this file, skills) in the same PR. A change to `kubernetes/` or `just` recipes with no Markdown is blocked unless a commit message or the PR description has `Docs: none - <reason>`. `.github/scripts/docs_check.py` enforces this as a Claude Code hook on push and PR creation (`.claude/settings.json`) and as the required check `Docs updated` (Renovate branches exempt). Nothing checks that the docs are still true: read what describes the change before pushing.

## Secrets and operational safety

- Never commit plaintext credentials, resolved secrets, kubeconfigs or Talos client config. App secrets live in the 1Password vault `Kubernetes` and come from External Secrets (ClusterSecretStore `onepassword`; `docs/platform.md`, "Secrets"), never inline Helm values. Talos's are in the vault `Infrastructure`, and its templates use `op://Infrastructure/talos-machine-secrets/<key>` references, resolved by `op inject` with the owner's login. The NixOS hosts have theirs from sops files in nix-config (`secrets/<host>/`), but dns-01 and dns-02, which read OpenBao on the NAS (`scripts/openbao/README.md`). OpenBao's break-glass material, the owner's own logins and what the workstations read (vault `Infrastructure`) are in 1Password vaults only the owner opens.
- Local template rendering can resolve real credentials: keep resolved output out of logs, responses and commits. Never run commands that dump config, environment or objects wholesale; query only needed fields. Agents read secrets through their own logins (`.agents/instructions/onepassword.instructions.md` and `openbao.instructions.md`), never the owner's without his go.
- Persistent-volume changes, CloudNativePG bootstrap/recovery and object-store settings, backup policies, resource renames, and Flux `prune`/`suspend` changes risk data loss or availability: inspect consumers and rendered changes first. For CloudNativePG (`kubernetes/components/cnpg/`) read the cluster config and `just k8s seed-cnpg` first; never replace recovery with `initdb`.
- Repository edits do not authorize live changes. Do not apply, reconcile, upgrade, delete, reset or seed infrastructure unless explicitly requested (one exception: stuck Flux objects, below).

### Credentials: one consumer each, recorded, removed when unused

These are the owner's hard rules, in every repository.

- **Never reused.** A token, API key, password or other credential has exactly one app, host or purpose. Never give a second consumer an existing credential or copy a value to another path, unless the owner says so for that case; an earlier yes never carries over. A new consumer gets its own credential and its own item or path. Before wiring an ExternalSecret, environment reference or `kv:` reference, grep for it, then find out which of its keys each reader uses (`dataFrom.extract` reads them all, and a rewrite or template can rename them); if anyone uses that key and it is not one of the cases below, stop and tell the owner. Check a stored value by hash, never by printing it.
  - Not reuse: the two ends of one credential, meaning the app that issues or checks a key and the client that presents it (the OnlyOffice JWT secret, AgentGateway client keys, CrowdSec bouncer keys, heartbeat tokens). Several clients share a key only when the app can issue just one (Sonarr's and Radarr's API keys). Nor are separate credentials under different keys of one item (`cert-updater`).
  - Accepted by the owner: one Pushover user key for every sender, one Pushover app token for every Gatus (Alertmanager has its own), and the Technitium login that dns-01 and dns-02 share because they are one cluster. Add to this list only when the owner says so.
- **Always recorded.** The PR that wires up a new credential records its name at the issuer (the exact label), the issuer (where it is revoked), where it is stored (1Password item and field, or OpenBao path and key), and what uses it. The same goes into the item's notes or the path's custom metadata (`issuer`, `name`, `used_by`, prefixed with the key when it holds several credentials; how is in the two files under `.agents/instructions/`). Take the label from the command or link the owner was given; ask for it only if the owner made the credential another way. Never record the value, a hash or a prefix.
- **Never stale.** When a change leaves a secret without a reader, the same task revokes it where it was issued, archives the item or soft-deletes the path (or, while other keys in it still have readers, removes only that key), checks that everything that used it is healthy and notes the cleanup.

### Identity: agents never act as the owner

- Every commit, push, PR, comment, review, merge, label and workflow run by an agent uses the agent's own GitHub account, `greyrock-agent-smith`. Never the owner's account, git identity, `gh` login, SSH keys or 1Password agent, not even for a read.
- Commits have no `Co-Authored-By: Claude` line. GitHub would show the agent as two authors.
- Local Claude Code sessions use the wrappers in `$XDG_RUNTIME_DIR/bao-claude-code/`: `tgit` for git, `tgh` for `gh`, `tssh` and `tscp` for the hosts. `~/.local/bin/claude-tank-setup` creates them; a hook blocks plain `gh`, `git` writes, and `ssh` without the agent's key. Plain `git fetch`, `ls-remote` and `clone` pass when the session's start has put `gh-bin` first on PATH, because `git` is then `tgit`; otherwise name `tgit`. Never change a repository's or the global git config: the owner uses the same checkouts.
- SSH to a host uses only the agent's own key (`tank_key` there), with the owner's connections and agent bypassed; `tssh` and `tscp` do both. Without a key for a device, stop and tell the owner; the network gear is the one exception, where the hook allows the owner's login.
- Cloud sessions have no wrappers. Before the first write there, `gh api user` must answer `greyrock-agent-smith`; if it answers anything else, stop.
- If the agent's account fails, fix that or tell the owner; never fall back to the owner's. Work that ran as the owner by mistake is reported, not repeated. The owner can make an exception, per action and only when asked first.

## How work is expected to happen

### Scope and approval

- Do what was asked and stop. A stated purpose is context, not extra tasks. A question ("can you X?") gets an answer, not the action.
- Before a risky live change (data loss, outage, irreversible), state the exact change (setting, old → new value, host or resource) and wait for a go. One confirmed change at a time; a question about a pending change cancels earlier approval. Cheap, reviewable changes (a PR, a scaled-down limit) do not wait: make them and report.
- A named cause and fix, or a problem plus "fix it" ("reduce the count"), authorizes the whole fix including values: take them from a reference the owner names or from measurements, state the choice in one line afterwards, never ask which number to use. Do not re-diagnose or argue about wording.
- Never end a turn with an offer, menu or "do you want X or Y" for work that can be done now. Ask only when the very next step is impossible without the answer; use placeholders or check things yourself for later steps.
- When asked why something is slow or broken, measure it (Prometheus, logs, kubectl) in the same turn. "I haven't measured that" is never a final answer.
- Accept what the owner says is set or observed; disagree briefly, with evidence, when it matters.

### Facts and verification

- Never state what you have not checked: verify against the repository, the live system or NetBox before stating or asking.
- Before calling a scheduled job broken, compare the change time with its last and next run.
- Report what was verified and how. Omit caveats and follow-ups nobody would act on; check leftovers yourself.

### Changes and pull requests

- All changes reach `main` through a GitHub PR; squash merge, branch deleted. A merge deploys immediately.
- `gh pr` does not work in cloud sessions. Use the API there:
  - open: `gh api repos/greyrock-labs/home-ops/pulls -f title=... -f head=<branch> -f base=main -F body=@<file>`
  - merge: `gh api -X PUT repos/greyrock-labs/home-ops/pulls/<n>/merge -f merge_method=squash`
- When the owner approved the change, merge once CI passes and report it. Ask first only when the PR goes beyond what was approved, CI or review flags a problem, small improvements from the review are still open (below), it carries a data-loss or availability risk (above), or it is a dependency update the owner did not request. A review finding you verified as not applicable and answered is not a flagged problem.
- Kritika scores every PR except releases and those from forks, and reviews `docs/` like everything else; `Kritika / Review` passes whatever the score and fails only when the review itself does. It, `Build Success` and `Docs updated` are the required checks. Never force-merge past a failing or pending check (`gh pr merge --admin`, or the bypass box on the web page), even as admin: only the owner overrides, per PR. Re-run with the comment `@greyrock-kritika review` only when the review itself failed.
- One PR per goal; follow-ups the owner asks for go into it while it is open. Split only when one part has to be live first, or a risky change should be easy to undo. Finish, test and review the whole diff on a branch, docs included, before opening it: every push that Kritika reviews counts against a limited plan. Testing here means the quick local checks and whatever CI does not cover. Never hold a PR back for a long build or test that CI has to run anyway: open it and let CI do that; an extra review costs less than the wait. Amend your own unmerged branch and push it with `--force-with-lease`.
- A finding is real if leaving it would make behavior, security or a doc wrong. Check the whole diff for the same problem, fix all real ones in one push, and let the review run again before merging. Anything else is minor: include it if a push is happening anyway, otherwise ask the owner before merging whether to make it now or decline it; never leave it for a later PR. Decline a wrong one with the reason.
- If a problem comes back, or a fix causes a new one, stop pushing and work out why. Bring it to the owner if the cause is unclear or the approach would change. Also ask before pushing for a new, real problem that has nothing to do with the fix.
- Answer findings in one ordinary comment that does not mention the bot, never in a thread: every reply there starts a model run. Then resolve only the threads that are fixed or do not apply; resolving one dismisses its finding.
- `docs/` changes go in the PR of the change they belong to, whatever their size, including fixes found after it is open. Splitting them off saves no review.
- Before pushing, `git status` must be clean: local renders read the working tree and pass even when a new file was never committed.
- On a rename or replacement, fix every reference to the old name in the same change.
- Imports from other repositories are reproduced exactly (formatting, renames, removals); only repository-specific values (hostnames, IPs, domains, paths) change. Commit messages do not name the source.
- Tooling built for a task (generators, check scripts) is committed beside the docs it supports, never left in scratch space.

### Deployment and Flux

- Merge is deploy: a Flux webhook refreshes the source and every Kustomization reconciles. Never run `flux reconcile` or force a sync after a merge. Once the object's last applied revision matches the merge commit, read its conditions and events; report applied and verified, or the real failure, and fix it.
- Standing exception: a Kustomization or HelmRelease still failed after its cause is cleared (e.g. after a node reboot) is suspended and resumed right away, without asking. Any other reconcile, suspend or resume needs an explicit request.
- `kubectl` changes to Flux-managed objects are reverted on the next apply. To hold a change (e.g. stopping writers during a migration), scale the workload down, and Flux too if it must stick. After a cutover, verify every consumer, reading and writing.
- One-time cleanup (leftovers of an earlier version) is done manually, never as a task in a manifest or playbook, which describe only desired state.

### Renovate

- Renovate PRs automerge once the required checks pass and Kritika (score 5 and at most medium risk) or the owner approves them. Kritika never approves a change to the paths under `confidence.floors` in `.kritika.yaml`, so those always wait for the owner. The ruleset `Renovate approval` exempts the agent's account from the approval, not from the required checks in `Main`. Agents do not approve, merge, relabel or push to an open Renovate PR unless the owner says so for that PR. Open ones (not approved) are worked with the owner via the reviewing-pull-requests skill.

### Live systems and network

- With an exact change approved, agents may change network gear, NetBox, Home Assistant and the cluster (`kubectl`) directly; prefer purpose-built tools (MCP servers) over SSH or raw API calls.
- NetBox is the source of truth for network inventory: every change to a device, IP, VLAN, port, cable, DNS record or DHCP reservation is also made in NetBox in the same task. Reservations exist only in NetBox and sync to Kea; never commit Kea config or MAC addresses.

### Communicating with the owner

- A message asking the owner to run something gives the exact commands in a code block, no commentary. The owner's shell is fish. That includes OpenBao and 1Password steps (store a token, restore a field): exact `bao` or `op` commands that print no secret, or the exact app path where the CLI cannot.
- Do not go quiet during long work: report progress in short steps; never block for minutes without saying what you wait on.

## Validation

Use mise-managed tools and `just --list`. For Kubernetes manifest changes, inspect rendered impact when tools and network allow:

```sh
flate test all --path ./kubernetes/flux/cluster
flate diff all --path ./kubernetes/flux/cluster --base origin/main
```

These may fetch upstream sources and do not replace checking CRDs, secrets or runtime behavior omitted from the render. Docs-only changes need targeted reference and whitespace checks. Report which checks ran and any gaps; never claim an unavailable render or test passed. Talos/Kubernetes upgrades: read `kubernetes/talos/version.yaml` and cite the target Kubernetes version against the Talos release's published support matrix; an unchecked pairing is unverified.

## Task guidance

Read the matching file first: add a Kubernetes app `.agents/skills/add-app/SKILL.md`; Renovate update or PR review `.agents/skills/reviewing-pull-requests/SKILL.md`; reading or writing 1Password `.agents/instructions/onepassword.instructions.md`, OpenBao `.agents/instructions/openbao.instructions.md`. These grant no tool permissions and do not override policy; CI consumers must load them explicitly.
