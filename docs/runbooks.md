# Runbooks

Procedures for the operations that don't happen through a normal pull request. Every one of
them changes live infrastructure: run them only when that operation has been asked for, and see
[AGENTS.md](../AGENTS.md) for what needs approval.

Recipes are listed with `just --list` (and `just --list k8s`, `just --list talos`,
`just --list k8s-bootstrap`). Recipes that change things ask for confirmation.

## Rebuild everything from the offsite copy

When `nas`, its S3 data or the cluster are gone:
[Restoring from the Backblaze B2 offsite copy](backups/restore-from-b2.md). It covers rebuilding
S3 on `nas` (RustFS), copying B2 back, bootstrapping the cluster and resuming the
mirrors, in that order. Read its warning about the mirrors before starting.

## Rebuild the cluster (NAS intact)

[Rebuild the cluster from scratch](cluster-rebuild.md): backup, wipe, `just k8s-bootstrap cluster`, the workers, and the checks
that everything restored. The ISO does nothing to a node that still has Talos on its disk, and cert-manager needs a new EAB key
every time. What the bootstrap does is described in [Kubernetes platform](platform.md#bootstrap).

## Upgrade Talos

Renovate updates `talos_version` in `kubernetes/talos/version.yaml`. After that merges, upgrade
the node:

```sh
just talos upgrade-node k8s-01
```

The recipe renders the node's config to find its image, which reads `kv/admin/talos` with the
owner's OpenBao login. If that read fails (`HTTP 403: permission denied`), it stops before touching
the node: log in again and rerun it. `apply-node` stops the same way.

The node power-cycles into the new image (10-minute timeout). With a single control-plane node,
the whole cluster is down until it is back. Upgrade the workers the same way
(`just talos upgrade-node k8s-02`, `just talos upgrade-node k8s-03`); while k8s-02 reboots, CI jobs
wait, and while k8s-03 does, Scrypted has no object detection. Afterwards, a Kustomization or HelmRelease that stays failed
although its cause is gone is suspended and resumed (see below).

If it stops with `error draining node`, the new version is installed but the node has not rebooted
and is still cordoned. The error names the pod that could not be evicted, usually because of a
PodDisruptionBudget (`kubectl get pdb -A`). Reboot the node whose upgrade failed without the drain,
then uncordon it and remove the mark Talos left. With the mark still there, a later Talos upgrade
would uncordon a node that was cordoned by hand:

```sh
talosctl -n <node> reboot -m powercycle
kubectl uncordon <node>
kubectl annotate node <node> talos.dev/client-cordoned-
```

If `upgrade-node` exits with an error while waiting for the node to become Ready, the node can
come back on the new version but still cordoned (`kubectl get node` shows `SchedulingDisabled`),
and every pod stays Pending. Check the version with `talosctl -n <node> version`, then uncordon it
and remove the mark with the last two commands above. Kustomizations that failed meanwhile are then
suspended and resumed as below.

## Before a BIOS update on a Talos node

**Stop: a BIOS update, a cleared TPM or CMOS, or changed Secure Boot keys can leave the node unable to unlock its disks.** The
disks are encrypted, and the key is sealed in the node's TPM (on k8s-01 the CPU's fTPM). There is no copy of the TPM's key.

- **k8s-02, k8s-03:** go ahead. If the node does not come back, wipe and install only that node, as in
  [Rebuild the CI worker](#rebuild-the-ci-worker-k8s-02) or
  [Rebuild Scrypted's detection worker](#rebuild-scrypteds-detection-worker-k8s-03); it holds nothing to keep. Do not follow the
  wipe in the cluster rebuild: it also erases k8s-01.
- **k8s-01:** it holds all app data, and if it does not come back, the way out is to rebuild from the backups. So right before
  the update run `just k8s-bootstrap stop-apps` and `just k8s-bootstrap last-backup`, and go on only if the backup ends without
  an error. Scrypted's recordings are in no backup: export any that must survive before `stop-apps`. If the node boots normally afterwards, run `just k8s-bootstrap start-apps`.

After the update, before anything else: TPM on (k8s-01: `AMD CPU fTPM`, not `LPC TPM`), Secure Boot on, keys not reset to the
factory's. If the node still does not unlock:
[A node's TPM no longer unlocks its disks](cluster-rebuild.md#a-nodes-tpm-no-longer-unlocks-its-disks).

The recovery passphrase in OpenBao (`kv/admin/talos#K8S_01_DISK_RECOVERY_PASSPHRASE`) is not enough to boot k8s-01: it opens the
data volumes, not STATE.

## Rebuild the CI worker (k8s-02)

`k8s-02` holds nothing that is not disposable: image layers, job scratch volumes and a miroir pool
used only for CI job volumes. Its config is `kubernetes/talos/nodes/workers/k8s-02.yaml.j2`. Wipe both of its disks with the
first command, if Talos still answers (`get disks` must show the 800 GB Intel SSD as `sda`), and boot it from the Secure Boot ISO
(`just talos download-image <talos version>`). If Talos does not answer, boot the ISO's `Reset system disk` entry once, boot the
ISO again, and wipe the SSD with `talosctl -n 10.1.20.31 wipe disk sda --insecure`. Then, from maintenance mode, the second:

```sh
talosctl -e 10.1.20.31 -n 10.1.20.31 reset --graceful=false --wipe-mode all --user-disks-to-wipe /dev/sda --reboot --wait=false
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
the NPU driver). Wipe it with the first command, or with the image's `Reset system disk` entry if Talos does not answer. Boot it
from that image (`just talos download-image <talos version> k8s-03`) with Secure Boot on
([keys](cluster-rebuild.md#2-prove-secure-boot-before-anything-is-wiped)), then from maintenance mode run the second:

```sh
talosctl -e 10.1.20.33 -n 10.1.20.33 reset --graceful=false --wipe-mode all --reboot --wait=false
just talos apply-node k8s-03 --insecure
```

While it is down, cameras log `no worker found for cluster labels`; recording continues on
`k8s-01`. Check it with the Scrypted README's checks.

## Upgrade Kubernetes

Before merging a `k8s_version` change, check the target version against the support matrix
of the installed Talos release. Then:

```sh
just talos upgrade-k8s v1.x.y
```

The API is down while `kube-apiserver` is replaced, normally for under a minute. If the output keeps
repeating `kube-apiserver: waiting, config version mismatch` and `kubectl` gets connection refused,
see whether the new container exists, and what kubelet says about the pod:

```sh
talosctl -n k8s-01 containers -k | grep kube-apiserver
talosctl -n k8s-01 logs kubelet | grep 'Error syncing pod' | grep kube-apiserver-k8s-01
```

Only if there is no container and the error lists `mounted volumes=[...]` and ends in
`context deadline exceeded`, kubelet is still holding the old pod's volumes. Leave the upgrade
running and restart kubelet from another terminal. Running containers are not affected, and the
upgrade continues by itself. Any other error needs its own fix:

```sh
talosctl -n k8s-01 service kubelet restart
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

2. Stop everything that mounts the claim; `kubectl -n <namespace> describe pvc <claim>` lists the pods under `Used By`. Keep Flux
   from starting it again:

   ```sh
   flux suspend helmrelease <app> -n <namespace>
   ```

   First a CronJob, if there is one, such as `nextcloud-cron`. Suspend it while the app still runs, since its pods may need the
   app's, and wait until it has no active Job. Delete a Job that hangs.

   ```sh
   kubectl -n <namespace> patch cronjob/<cronjob> -p '{"spec":{"suspend":true}}'
   kubectl -n <namespace> get cronjob <cronjob>
   ```

   Then the app, and any other Deployment or StatefulSet on the claim, such as `deployment/netbox-worker` beside `netbox`. Note
   how many replicas each had.

   ```sh
   kubectl -n <namespace> scale deployment/<app> --replicas 0
   ```

   Go on once every pod still listed under `Used By` is `Completed` or `Error`. To delete the PVC, delete those pods first, or it
   stays `Terminating`.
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
4. Start the app again. Resuming alone leaves it at zero: Helm sees no change, so it does not touch the replicas.

   ```sh
   flux resume helmrelease <app> -n <namespace>
   kubectl -n <namespace> scale deployment/<app> --replicas 1
   ```

   Undo the rest of step 2 by hand as well: the second command for each other workload, with the replicas it had, and the patch
   with `"suspend":false` for a CronJob that was not suspended before.
5. Delete the Restore the command created. Leave the Restore named after the app alone: it
   belongs to Flux and fills the volume when the PVC is recreated.

To restore the latest snapshot instead, it is simpler to let the app recreate its volume:
with the app scaled down as above, delete the PVC, then start the app as in step 4. Flux recreates the PVC (at the
app's Kustomization's next reconcile) and the populator fills it from the latest snapshot.

## Nextcloud's cron job fails after a restore

Every `nextcloud-cron` pod ends in `Error`, while Nextcloud itself works. Its files belong to root, and `cron.php` only runs as
the owner of `config/config.php`. Check the owner, which must be `82`:

```sh
kubectl -n selfhosted exec deploy/nextcloud -c nextcloud -- stat -c '%u:%g' /var/www/html/config/config.php
```

A restore gives all files to the user it runs as. It ran as root until 2026-12-31, so every rebuild caused this. It now runs as
uid 82 (`KOPIUR_MOVER_UID` in `kubernetes/apps/selfhosted/nextcloud/ks.yaml`), and a test restore of a snapshot with root-owned files
gave them all to 82. If it happens anyway, once approved, give the files back; Nextcloud can stay up:

```sh
kubectl apply -f - <<EOF
apiVersion: batch/v1
kind: Job
metadata: {name: nextcloud-fix-owner, namespace: selfhosted}
spec:
  backoffLimit: 0
  template:
    spec:
      restartPolicy: Never
      affinity:
        podAffinity:
          requiredDuringSchedulingIgnoredDuringExecution:
            - labelSelector: {matchLabels: {app.kubernetes.io/instance: nextcloud, app.kubernetes.io/component: app}}
              topologyKey: kubernetes.io/hostname
      containers:
        - name: chown
          image: $(kubectl -n selfhosted get deploy nextcloud -o jsonpath='{.spec.template.spec.containers[?(@.name=="nextcloud")].image}')
          command: [sh, -c, "find /v -xdev -user 0 ! -name lost+found -exec chown -h 82:82 {} +"]
          securityContext: {runAsUser: 0}
          volumeMounts: [{name: v, mountPath: /v}]
      volumes: [{name: v, persistentVolumeClaim: {claimName: nextcloud}}]
EOF
kubectl -n selfhosted wait job/nextcloud-fix-owner --for=condition=Complete --timeout=5m
kubectl -n selfhosted delete job nextcloud-fix-owner
```

The next run, within 5 minutes, must end `Complete`. The last 5 failed runs stay until they are deleted:

```sh
kubectl -n selfhosted get jobs -o json \
  | jq -r '.items[] | select(.metadata.name | startswith("nextcloud-cron-")) | select(any(.status.conditions[]?; .type == "Failed" and .status == "True")) | .metadata.name' \
  | xargs -r kubectl -n selfhosted delete job
```

## Add a database

For a new app with a CloudNativePG cluster, seed its backup prefix once, from a working tree
where the app is committed but not yet pushed:

```sh
just k8s seed-cnpg <namespace> <app>
```

Never use this, or `initdb`, to recover an existing database: existing clusters recover from
their backups on their own.

## Rebuild a NixOS host

`nas`, `tailscale-exit-01`, `dns-01`, `dns-02`, `resolver-01`, `resolver-02`, `public-edge` and `fluxer` run NixOS. Their
reinstall is in [nix-config](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/README.md); what the cluster needs from the NAS is in
[nas](nas/README.md).

## A new name doesn't resolve inside the cluster

Service names in `greyrock.io` (for example a new one in external-dns' `technitium` instance)
exist only in home Technitium. If a pod looks the name up before it exists, CoreDNS caches the
NXDOMAIN for as long as the `greyrock.io` SOA record allows, which at deSEC is 5 minutes (its TTL,
300 s). CoreDNS runs `serve_stale`, so the first lookup after that can still get the old NXDOMAIN while it asks again;
the next one is right. Either wait, or, once approved, restart CoreDNS:

```sh
kubectl -n kube-system rollout restart deployment coredns
```

## Zone `greyrock.io` lost

For [BIND in the cluster](network/dns-dhcp.md#bind-in-the-cluster). The primary takes the newest of its volume and the copies it can
reach on the secondaries each time it starts, so a lost volume or a lost secondary needs nothing. The init container `zone` logs what it
found:

```sh
kubectl -n network logs deployment/bind-primary -c zone
```

With `no usable zone on the volume and no copy: refusing to start empty` there is neither. An empty zone would be harmful: its
serial starts at 1, which every other server takes for an old copy. In this order:

1. An older snapshot. [Restore the volume](#restore-one-apps-volume) of `bind-primary` in `network`. A secondary that
   was unreachable then may hold a newer zone, and ignores the primary until its serial has caught up. Once it is back, compare
   the serials (`dig @127.0.0.1 +short greyrock.io SOA` in each pod); if it is ahead, restart the primary, which takes its copy.
2. No usable snapshot. Everything in the zone comes from external-dns, so it can be written anew. Set `FIRST_INSTALL: "yes"` in the
   env of the init container `zone` (`kubernetes/apps/network/bind/primary/helmrelease.yaml`) through a pull request. If the log
   says `damaged`, the volume still holds a zone BIND cannot read, and that one is never overwritten: move it aside first
   (below). Both external-dns instances fill the zone within a minute or so. Remove
   `FIRST_INSTALL` again in a second pull request.
3. After 2 the serial is lower than before. A secondary that kept the old zone ignores the primary: restart both
   (`kubectl -n network rollout restart statefulset/bind-secondary`), since they keep nothing. Do the same for any other server that
   holds a copy, by deleting its copy.

To move a damaged zone aside without losing it, run a pod on the volume while the primary is stopped, then start it again:

```sh
flux suspend helmrelease bind-primary -n network
kubectl -n network scale deployment/bind-primary --replicas 0
kubectl -n network wait --for=delete pod -l app.kubernetes.io/name=bind-primary --timeout=2m
kubectl -n network run bind-rescue --rm -i --restart=Never --image=docker.io/internetsystemsconsortium/bind9:9.20 --overrides='
{"spec": {"securityContext": {"runAsUser": 53, "runAsGroup": 53, "fsGroup": 53},
  "volumes": [{"name": "data", "persistentVolumeClaim": {"claimName": "bind-primary"}}],
  "containers": [{"name": "bind-rescue", "image": "docker.io/internetsystemsconsortium/bind9:9.20",
    "command": ["sh", "-c", "cd /v && mv zone zone.damaged && ls -la . zone.damaged"],
    "volumeMounts": [{"name": "data", "mountPath": "/v"}]}]}}'
flux resume helmrelease bind-primary -n network
kubectl -n network scale deployment/bind-primary --replicas 1
kubectl -n network rollout status deployment/bind-primary --timeout=2m
```

## Add a host to CrowdSec

A new VPS that should report to, and be protected by, the cluster's CrowdSec: follow
[Adding a host](network/public-edge.md#adding-a-host).
