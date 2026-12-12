# Design: Renovate automerges on Kritika's score; renovate-steward retired

This design is deleted with its plan when the work is done.

## Intent

Renovate PRs merge without the owner when Kritika judges them safe, and wait for the owner otherwise.
renovate-steward (the hourly Hermes cron job that tiers, merges and comments on Renovate PRs)
goes away, so Renovate merges depend on Renovate, Kritika and Forgejo alone, with no
Hermes-only code on a PVC.

## Goals

- Every Renovate PR in dexd-technitium, esphome-config, home-ops, renovate-config and
  unleashed-voucher-manager merges by itself once its CI passes and Kritika scores it at the
  threshold, unless it touches a high-risk component.
- High-risk updates never merge by themselves, whatever the score. In home-ops: Talos,
  Kubernetes, Flux, Cilium, CloudNativePG, doco-cd (the steward's tier 3), storage and backup
  (miroir, kopiur, PVC changes) and fluxer (`docker/fluxer/**`).
- A PR that doesn't pass waits for the owner; Kritika's review is the explanation.
- Nothing merges before Kritika has scored it and its CI has finished.

## Non-goals

- dotfiles: its Renovate PRs wait for the owner; its settings are not touched.
- Migrations on PR branches (the steward never did them).
- Changing how non-Renovate PRs are reviewed or merged.

## Anti-goals

- Any PR merging with Kritika's status missing, pending or failed, or with CI pending, unless the
  owner overrides it.
- A high-risk update merging because the score was high.
- An agent overriding the gate.

## Approaches

- **A. Kritika gate + required checks + Forgejo automerge (chosen).** Kritika scores and gates
  Renovate PRs; branch protection on each repo's `main` requires `Kritika / Review` and the CI
  jobs; Renovate sets platform automerge, so Forgejo merges once every required check is green.
  A missing required status blocks the merge, which closes the gap of an unscored PR.
- **B. Renovate merges on its own runs, no branch protection.** Renovate merges when every
  status present is green; it cannot require Kritika's, so a PR can merge before Kritika scores
  it. Rejected for that gap.
- **C. Kritika approval + required approvals.** Rejected: every non-Renovate PR would need an
  approval too.

## Design

### Kritika (admin config, `kubernetes/apps/dev/kritika/app/helmrelease.yaml`)

- `confidence.model`: the review model (`chatgpt/~luna-latest`), so scoring runs on the same
  subscription. *My call; any configured provider works.*
- `confidence.threshold: 5` (the default): any finding above P2, or a scorer's own concern,
  fails. *My call; 4 would let a scorer's concern through.*
- `confidence.gate: true`: every PR, the owner's and agents' included, fails `Kritika / Review`
  below the threshold (the owner's decision, 2026-12-12; first drafted for Renovate's PRs only).
  Scoring is off by default and has to be turned on here.
- No `approve`: Forgejo needs no approval to merge, and the status is the gate. *My call.*
- Kritika's gate fails on the score only; `floors` raise the risk rating, which affects
  approvals, not the gate. The high-risk list is therefore enforced in Renovate (below), not in
  `.kritika.yaml`.

### Renovate

- Shared preset (`greyrock-labs/renovate-config`, `default.json`): `automerge: true`,
  `automergeType: "pr"`, `platformAutomerge: true`, `automergeStrategy: "squash"`,
  `ignoreTests: false`. Forgejo deletes the branch on merge (repository setting).
- home-ops `.renovate/autoMerge.json5` becomes the high-risk list: `automerge: false` for the
  packages and files listed under Goals. Its current rules are superseded; the two
  `automergeType: "branch"` rules (Grafana dashboards, Renovate presets) would push straight to
  a protected `main`, so they go.
- Other repos have no high-risk list unless the owner names one.

### Forgejo branch protection (each repo's `main`, not dotfiles)

- Required status checks: `Kritika / Review` plus the CI jobs that run on every PR to `main`.
  Today's contexts on Renovate PRs:
  - home-ops: Lint (actionlint, yamllint), Labeler. Not `Docs check`, which is skipped on
    Renovate branches.
  - esphome-config: Lint (actionlint).
  - unleashed-voucher-manager and dexd-technitium: Lint (actionlint, oxfmt), Test (test, image).
  - renovate-config: none besides Kritika.
- dexd-technitium's latest Renovate PR has no `Kritika / Review` status: find out why before
  requiring it there.
- Pushing straight to `main` is off (`enable_push: false`, no whitelist): every change goes
  through a PR and the gate (the owner's decision, 2026-12-12). A `todd` whitelist would let agents
  bypass the gate too.
- `apply_to_admins: false`: a repository admin can still merge past a failing check (force merge),
  so a wrong finding never hard-blocks the owner. Agents act as `todd`, an admin, so `AGENTS.md`
  forbids them to force-merge unless the owner says so for that PR.

### renovate-steward retirement (after the above is verified)

- Hermes: delete cron job `3b0601c27467` and the profile `/opt/data/profiles/renovate-steward/`.
- Repository: delete `kubernetes/apps/ai/hermes/renovate-steward-design.md` and the README's
  section; update `AGENTS.md` (Renovate section, merge rules that mention the steward),
  `docs/operations.md`, `docs/overview.md`, `docs/apps.md`, and the plan's Later item.
- The `tier-N` labels on the repos and the steward's comments stay as history. *My call.*

## Left to the builder

- The exact Renovate package names and file patterns for the high-risk list.
- Whether Forgejo counts a `skipped` status as passing a required check (if it does, Docs check
  can be required too).
- Whether `agent-smith`'s token is used by anything besides the steward before touching it.
- The order: Kritika scoring first (watch scores on open PRs), then branch protection, then
  automerge, then the steward's removal.

## Risks

- With required checks, a broken runner or Kritika outage blocks every merge, the owner's
  included, until it is fixed or the protection is relaxed.
- Kritika's score replaces the steward's hard rules for everything outside the high-risk list;
  majors outside that list can merge on a 5.
