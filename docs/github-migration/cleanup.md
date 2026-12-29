# Cleanup after the move to GitHub

What the [move from Forgejo to GitHub](plan.md) leaves behind. The owner said on 2026-12-28 that the move is settled. **Each
item is deleted, revoked or soft-deleted only with the owner's go**, after saying exactly what goes. The push mirrors' deploy
keys were the exception: they went with the mirror, in step M4.

Add a leftover here in the same pull request that creates it. Before removing anything, check again that nothing reads
it. Tick a box when it is gone and everything that used it is healthy.

## Before anything is removed

- [x] The owner has said the move is settled.
  - On 2026-12-28. Each removal still gets the owner's go, one item at a time.
- [x] The owner has decided what happens to Hermes.
  - It goes as a whole.
- [x] The owner has decided what happens to Forgejo's last backup.
  - No backup, on 2026-12-28: its pull request and issue history goes with it. Every branch's last commit and every release is on GitHub.

## Keep

These look like leftovers and are not.

- `ssh_private_key` in `kv/workstation/forgejo-tank`: the agent's login key on every host. Don't delete the path.
- `kv/cluster/nix-config-webhook`, `kv/cluster/pocket-id-provision-webhook` and Flux's GitHub webhook token: all serve GitHub.
- The VPS firewall rules to `envoy-internal`: niks3 still needs them.
- The labels and taint on `k8s-02`: ARC, Kritika's runners and other CI work use them.

## Cluster, in this repository

- [x] `dev/forgejo`: the release, its PostgreSQL cluster, Valkey, volume, routes (including Git over SSH on port 22 of
  `envoy-internal`), network policies and Pocket ID client.
  - #19. Its 29 snapshots were deleted before the merge, and its folder in the `cnpg` bucket and in that bucket's R2 copy after it. Nothing
    of it is left in `dev` except its two Pocket ID groups, and everything else is healthy.
- [x] `forgejo-runner`: the namespace, the runner's cache volume and the 120Gi `forgejo-runner-nix-docker` claim.
  - #18. Both volumes and the namespace are gone, and everything else is healthy.
- [x] `renovate`: the Renovate operator, its job and its webhook.
  - #13. The namespace and the operator's five CRDs were deleted by hand. Everything else is healthy.
- [x] `flux-system/konflate`: the release, its route and its MCP endpoint.
  - #14. Nothing of it is left in the cluster, and everything else is healthy.
- [x] Kritika: the `forgejo` connection, its secret and the egress rule to `envoy-internal`.
  - #15. Kritika restarted with its one connection, GitHub, and reviewed the next pull request there, #16.
- [x] niks3: the `forgejo` OIDC provider.
  - #17. After its restart it loads only the GitHub provider, and the cache answers.
- [x] Hermes as a whole: `ai/hermes` with its volume and backups, its Pocket ID client, its Agent Gateway client, the network rules that name it
  (Agent Gateway, SearXNG), its OpenBao role and its docs.
  - #12. Its 30 snapshots were deleted before the merge. Nothing named Hermes is left in the cluster, and everything else is healthy.
    The eight MCP routes that only its key could open went too. Qwen4, left without a client, was removed from Agent Gateway on 2026-12-29.
- [x] The old `forgejo-pocket-id-provision` ExternalSecret (`auth/pocket-id-operator/instance/`), unused since stage 7.
  - #11. Flux still reads the repository, and every user and group is there.
- [x] `fjo` in `.mise.toml`.
  - #19.
- [x] Monitoring, dashboards and alerts that name any of these.
  - Nothing in `kubernetes/apps/observability` or `docs/monitoring` does.
- [x] The DNS name `git.greyrock.io`.
  - external-dns removed the internal record. The owner deleted the one at Cloudflare, from when Forgejo was public: it had no ownership
    record, so external-dns left it. The name no longer resolves.

## OpenBao

Revoke each credential where it was issued, then soft-delete the path. Credentials that Forgejo issued go with Forgejo (the owner's
decision), so their paths don't wait for that.

- [x] `kv/cluster/forgejo`
  - Soft-deleted on 2026-12-28.
- [x] `kv/cluster/cloudflare-email`: Forgejo's mail token, and nothing else reads it. Fluxer has its own.
  - Soft-deleted on 2026-12-28, after the owner revoked the Cloudflare token `home-ops-forgejo`.
- [x] `kv/cluster/forgejo-kritika`
  - Soft-deleted on 2026-12-28, after that review.
- [x] `kv/cluster/forgejo-konflate` and `kv/cluster/konflate`
  - Soft-deleted on 2026-12-28.
- [x] `kv/cluster/forgejo-hermes`, and with Hermes `kv/cluster/hermes`, `kv/cluster/github-hermes` and `kv/cluster-push/agent-gateway-hermes`
  - Soft-deleted on 2026-12-28. The owner revoked the GitHub token; the Forgejo one goes with Forgejo.
- [x] `kv/cluster/forgejo-renovate`, `kv/cluster/github-renovate` and `kv/cluster/renovate`
  - Soft-deleted on 2026-12-28, after the owner deleted the GitHub token `renovate-bot`.
- [x] `kv/cluster/forgejo-kubernetes-runner`
  - Soft-deleted on 2026-12-28. Its registration goes with Forgejo.
- [x] `kv/cluster/forgejo-pocket-id-provision-flux`: unused since stage 7. Its deploy key is on Forgejo's `pocket-id-provision`.
  - Soft-deleted on 2026-12-28. The owner lets the deploy key go with Forgejo.
- [x] `kv/shared/forgejo-nix-config-package-hashes` and `kv/shared/forgejo-nix-config-dns-records`: unused since stage 6. The
  commit App replaced them.
  - Soft-deleted on 2026-12-28, every version.
- [x] `kv/workstation/forgejo-tank`: only `password`, `token` and `signing_private_key`. See [Keep](#keep).
  - Version 3 holds only `ssh_private_key`, and versions 1 and 2 are soft-deleted. `claude-tank-setup`, run from nothing, still gave the same
    host key, and `dns-01` accepts it.

## Accounts and tokens

- [x] The deploy key each Forgejo push mirror used on GitHub. The owner deletes it in step M4, so here only check that
  no repository has one left.
  - The owner listed them on 2026-12-28: the only deploy key in the six repositories is Flux's, on `pocket-id-provision`.
- [x] The token the voucher manager's releases used for GHCR (`GHCR_TOKEN`), issued by the owner's GitHub account. Unused since
  stage 4.
  - The owner deleted `greyrock-home-ops-unleashed-voucher-deploy` on 2026-12-28. Releases sign in with GitHub's automatic token.
- [x] The release bot's token (`RELEASE_BOT_TOKEN`), unused since stage 4, and the Claude Desktop update token
  (`CLAUDE_DESKTOP_UPDATE_TOKEN`), which no workflow in `nix-config` reads since its #227.
  - Both were Forgejo tokens, kept in Forgejo's Actions secrets, and went with it. No workflow on GitHub reads either name.
- [x] The Pocket ID groups `forgejo-admins`, `forgejo-users` and `hermes-admins`, in `pocket-id-provision`.
  - Removed on 2026-12-28 with the owner's approval. Every other user, group and sign-in client is healthy.

The Forgejo accounts themselves (`tank`, `agent-smith`, `keymaker`, and the Renovate, Kritika and konflate bots), the
Actions secrets and the build cache images go with Forgejo.

## Other repositories

- [x] `nix-config`: the `git.greyrock.io` host mapping for the VPSs (`nixos/modules/wg-home.nix`), unused since comin follows GitHub
  (stage 5), and remaining links.
  - `nix-config` #10. The name is gone from `/etc/hosts` on all four VPSs, no service failed there, and each reaches niks3.
- [x] All: a last search for `forgejo`, `git.greyrock.io`, `fjo`, `konflate` and `tank`. Records of past work can keep them.
  - Done on 2026-12-28. What is left is records of past work, the name of `kv/workstation/forgejo-tank`, and `tank` as the agent's SSH
    key and the NAS pool.

## Workstations

On every machine:

- [x] The Forgejo half of `claude-tank-setup` and `ssh-identity-guard.sh` (sources in `nix-config`). Keep the part that
  fetches the host login key.
  - `nix-config` #10, deployed on `todds-workstation` and `todds-desktop`. GitHub and SSH to the hosts work with it.
- [x] Saved `fjo` and `tea` logins, and the tools.
  - Removed from `todds-workstation` and `todds-desktop`, keyring entries included.
- [x] Any checkout that still points at `git.greyrock.io`.
  - None on either desktop.
- [x] The Forgejo sections of the global Claude settings.
  - Rewritten for GitHub alone, the same file on both desktops.
- [x] The private memory exports from step M3 (those of `nix-config`, `unleashed-voucher-manager` and `home-ops` are on the workstation), once the imported ones are confirmed.
  - Deleted on 2026-12-28. The local checkout of `home-ops` still has all 137 memories.
- [x] Claude's memories stored under the Forgejo addresses.
  - Nothing deleted: the local checkouts kept their folders after the move and still use them.

## Last

- [x] Check that kopiur's copy in R2 (bucket `home-ops-kopiur-backups`) no longer has the snapshots of Forgejo and Hermes. They were deleted
  on 2026-12-28, and `RepositoryReplication/r2` copies at 05:00 Eastern.
  - Checked on 2026-12-29, after that morning's copy: the R2 repository, opened read-only, lists 747 snapshots of 26 apps and none of either.
- [ ] Delete this file, [the plan](plan.md) and `configure.sh`, and their entry in [the documentation index](../README.md). Only once the last
  open check in stage 4 is done. In the same change, drop the exception for the move from [AGENTS.md](../../AGENTS.md) ("Never stale"), and
  ask the owner where the plan's section "Later" goes. Every credential in the plan is recorded elsewhere too.

## Added during the move

- [x] The Forgejo deploy key `homeassistant` on `esphome-config`, and its private key on Home Assistant. The ESPHome
  checkout there reads the public GitHub repository without a key since stage 3.
  - The owner deleted the key pair on 2026-12-28. The checkout still reads `main` from GitHub.
- [x] Auto mode's description of the repositories in the owner's Claude settings (`autoMode` in
  `~/.claude/settings.json`), which calls Forgejo the only push remote.
  - The owner applied the GitHub text on both desktops.
