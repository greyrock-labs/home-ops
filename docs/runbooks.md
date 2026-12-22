# Runbooks

Procedures for the operations that don't happen through a normal pull request. Every one of
them changes live infrastructure: run them only when that operation has been asked for, and see
[AGENTS.md](../AGENTS.md) for what needs approval.

Recipes are listed with `just --list` (and `just --list k8s`, `just --list talos`,
`just --list k8s-bootstrap`). Recipes that change things ask for confirmation.

## Rebuild everything from the offsite copy

When `nas`, its S3 data or the cluster are gone:
[Restoring from the Cloudflare R2 offsite copy](backups/restore-from-r2.md). It covers rebuilding
TrueNAS S3, copying R2 back, bootstrapping the cluster and resuming the
mirrors, in that order. Read its warning about the mirrors before starting.

## Rebuild the cluster (NAS intact)

Rendering the Talos configuration reads `kv/admin/talos` from the NAS OpenBao, so first make
sure it is up and unsealed and log in with userpass, since Pocket ID runs in the cluster
([Owner logins](../scripts/openbao/README.md#owner-logins)).

```sh
just k8s-bootstrap cluster
```

What it does is described in [Kubernetes platform](platform.md#bootstrap). App volumes and
databases restore themselves as Flux recreates each app (see
[Storage and backups](backups/README.md)). Then check for anything that came up empty:

```sh
kubectl get restores.kopiur.home-operations.com -A
kubectl get clusters.postgresql.cnpg.io -A
```

## Upgrade Talos

Renovate updates `talos_version` in `kubernetes/talos/version.yaml`. After that merges, upgrade
the node:

```sh
just talos upgrade-node kerfuffle
```

The node power-cycles into the new image (10-minute timeout). With a single control-plane node,
the whole cluster is down until it is back. Upgrade the workers the same way
(`just talos upgrade-node k8s-02`, `just talos upgrade-node k8s-03`); while k8s-02 reboots, CI jobs
and Renovate wait, and while k8s-03 does, Scrypted has no object detection. Afterwards, a Kustomization or HelmRelease that stays failed
although its cause is gone is suspended and resumed (see below).

If `upgrade-node` exits with an error while waiting for the node to become Ready, the node can
come back on the new version but still cordoned (`kubectl get node` shows `SchedulingDisabled`),
and every pod stays Pending. Check the version with `talosctl -n kerfuffle version`, then run
`kubectl uncordon kerfuffle`. Kustomizations that failed meanwhile are then suspended and resumed
as below.

## Rebuild the CI worker (k8s-02)

`k8s-02` holds nothing that is not disposable: image layers, job scratch volumes and a miroir pool
used only for CI job volumes. Its config is `kubernetes/talos/nodes/workers/k8s-02.yaml.j2`. From
Talos maintenance mode:

```sh
just talos apply-node k8s-02 --insecure
```

A config change applied to the running node does not resize `EPHEMERAL` (changing its `maxSize`
left it at the full disk). To re-create it at the configured size, and let Talos carve the
`r-miroir` partition for the `MiroirNode` pool out of the rest of the SATA SSD, wipe only that
volume:

```sh
talosctl -n k8s-02 reset --system-labels-to-wipe EPHEMERAL --graceful=false --reboot
```

The `MiroirNode` for `k8s-02` expects the `r-miroir` partition, so apply it only after the
partition exists. Check with `talosctl -n k8s-02 get volumestatus`.

## Rebuild Scrypted's detection worker (k8s-03)

`k8s-03` holds nothing to keep: the Scrypted worker's volume is scratch, and plugins and their
settings live on the server. Its config is `kubernetes/talos/nodes/workers/k8s-03.yaml.j2` and its
image `kubernetes/talos/nodes/workers/k8s-03.schematic.yaml` (Intel microcode, GPU firmware and
the NPU driver). Boot it from that image (`just talos download-image <talos version> k8s-03`)
with Secure Boot off, then from maintenance mode:

```sh
just talos apply-node k8s-03 --insecure
```

While it is down, cameras log `no worker found for cluster labels`; recording continues on
`kerfuffle`. Check it with the Scrypted README's checks.

## Upgrade Kubernetes

Before merging a `k8s_version` change, check the target version against the support matrix
of the installed Talos release. Then:

```sh
just talos upgrade-k8s v1.x.y
```

## Unstick a Flux object

A Kustomization or HelmRelease that stays failed after its cause has been fixed (typically after
a node reboot) is suspended and resumed. This is the one Flux operation agents do without
asking:

```sh
flux suspend kustomization <name> -n <namespace>
flux resume kustomization <name> -n <namespace>
```

Use `helmrelease` in place of `kustomization` for a HelmRelease. Don't use `flux reconcile`
or the `just k8s sync-*` recipes to push a merge through: merging already triggers Flux.

## Take a manual snapshot of an app volume

Before a risky change to an app's data:

```sh
just k8s snapshot-kopiur <namespace> <app>
```

## Restore one app's volume

The usual case needs nothing: put the app back in the repository with the same name and
namespace (so the same `APP` and kopiur policy) and merge. Its new PVC is filled from the
latest snapshot before the app starts.

The steps below are for when the app is still running and its data is wrong (a bad upgrade,
deleted files) and an earlier snapshot should replace it. Snapshots are hourly for the last 24 hours and daily
for 7 days. This uses the `kubectl kopiur` plugin (installed with krew on the workstation).

1. Pick the snapshot:

   ```sh
   kubectl kopiur snapshots list -n <namespace>
   ```

2. Stop the app and keep Flux from starting it again:

   ```sh
   flux suspend helmrelease <app> -n <namespace>
   kubectl -n <namespace> scale deployment/<app> --replicas 0
   ```

   (Some apps are a `statefulset`.)
3. Restore into the existing volume, choosing the snapshot by name (`--from-snapshot`), by
   count back from the latest (`--offset 1` is the one before the latest) or by time
   (`--as-of 2026-12-08T10:00:00Z`). `--enable-file-deletion` makes the volume an exact copy
   of the snapshot by deleting files the snapshot doesn't have; leave it out to only add and
   overwrite.

   ```sh
   kubectl kopiur restore -n <namespace> --from-policy <app> --to-pvc <claim> --offset 1 --enable-file-deletion
   ```

   The claim is the app's PVC, named after the app unless its `ks.yaml` sets `KOPIUR_CLAIM`.
   Follow it with `kubectl -n <namespace> get restores.kopiur.home-operations.com -w` until
   its phase is `Completed`; `kubectl kopiur logs` streams the mover's log.
4. Start the app again; resuming the HelmRelease puts the replicas back:

   ```sh
   flux resume helmrelease <app> -n <namespace>
   ```

   Apps on NFS that use the zeroscaler component keep their autoscaler disabled after a
   manual scale to zero: after resuming, also run
   `kubectl -n <namespace> scale deployment/<app> --replicas 1`.
5. Delete the Restore the command created. Leave the Restore named after the app alone: it
   belongs to Flux and fills the volume when the PVC is recreated.

To restore the latest snapshot instead, it is simpler to let the app recreate its volume:
with the app scaled down as above, delete the PVC and resume. Flux recreates the PVC (at the
app's Kustomization's next reconcile) and the populator fills it from the latest snapshot.

## Add a database

For a new app with a CloudNativePG cluster, seed its backup prefix once, from a working tree
where the app is committed but not yet pushed:

```sh
just k8s seed-cnpg <namespace> <app>
```

Never use this, or `initdb`, to recover an existing database: existing clusters recover from
their backups on their own.

## Rebuild a Docker host

1. Reinstall the operating system: TrueNAS SCALE on `nas`, and Fedora IoT on `public-edge`
   ([its reinstall](../ansible/public-edge/README.md#reinstall)), `fluxer`
   ([its reinstall](../ansible/fluxer/README.md#reinstall)),
   `resolver-01` and `resolver-02` ([their reinstall](../ansible/dns-upstream/README.md#reinstall)),
   and `dns-01` and `dns-02` ([their reinstall](../docker/dns-01/README.md#reinstall)).
2. Run the host's playbook: `ansible/<host>/playbook.yaml`, `ansible/dns/playbook.yaml` (with its
   `inventory.yaml`) for dns-01 and dns-02, or `ansible/dns-upstream/playbook.yaml` for resolver-01 and resolver-02. Host-specific first steps are in each host's README ([nas](../docker/nas/README.md),
   [public-edge](../docker/public-edge/README.md),
   [fluxer](../docker/fluxer/README.md),
   [resolver-01](../docker/resolver-01/README.md),
   [resolver-02](../docker/resolver-02/README.md), [dns-01 and dns-02](../docker/dns-01/README.md)).
3. doco-cd, installed by the playbook, deploys the host's stacks from `main` within the hour.

`tailscale-exit-01` is not a Docker host: it runs NixOS, and its reinstall is in
[nix-config](https://git.greyrock.io/greyrock-labs/nix-config/src/branch/main/docs/servers/README.md).

## Upgrade doco-cd

doco-cd updates itself. After a doco-cd bump merges, each host's doco-cd deploys its own stack at
the next poll and replaces itself with a short restart; a version that never turns
healthy is rolled back and that commit is not retried. No playbook run is needed. Check the result
with `docker inspect doco-cd --format '{{.Config.Image}} {{.State.Health.Status}}'` on the host.

The playbooks' `doco-cd` tag only bootstraps a new host. On a host that has doco-cd, changing
`.doco-cd/docker-compose.app.yaml` in the repository is enough.

## A new name doesn't resolve inside the cluster

Service names in `greyrock.io` (for example a new `<host>-<app>.greyrock.io` created by dexd)
exist only in home Technitium. If a pod looks the name up before it exists, CoreDNS caches the
NXDOMAIN: its `cache` plugin keeps negative answers up to 30 minutes, and the `greyrock.io`
SOA minimum (Cloudflare's, 1800 s) allows that long. Either wait, or, once approved, restart CoreDNS:

```sh
kubectl -n kube-system rollout restart deployment coredns
```

## Add a host to CrowdSec

A new VPS that should report to, and be protected by, the cluster's CrowdSec: follow
[Adding a host](network/public-edge.md#adding-a-host).
