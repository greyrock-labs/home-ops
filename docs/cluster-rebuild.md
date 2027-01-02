# Rebuild the cluster from scratch

Wipes all three Talos nodes and lets Flux, kopiur and CloudNativePG put everything back. It needs the NAS intact: its
OpenBao, RustFS and registry answer outside the cluster. If the NAS is gone too, start with
[Restoring from B2](backups/restore-from-b2.md).

Status: **done once, on 2026-12-31**, for the rebuild that added Secure Boot and disk encryption and renamed the control-plane
node `kerfuffle` to `k8s-01`; what applied only to that is marked *(this rebuild)*. From the first stopped app to all volumes and
databases restored took 72 minutes, 23 of them the last backup. 25 of the 26 volumes with a policy and all 9 databases came back from
the backup by themselves; the last, `unleashed-backup`, waits for its CronJob to run. What needed a hand then is fixed in the recipes since, and **not yet proven by another rebuild**: CoreDNS had to be
installed while Cilium's release waited for it, the workers were applied by hand, and failed Kustomizations had to be suspended
and resumed.

The volume restore was tested on the running cluster on 2026-12-31 with atuin. Its Flux Kustomization, volume and all its
Snapshot objects were deleted, so that only the Kopia repository was left, as on a new cluster. After Flux recreated the app,
its Restore found the newest snapshot by itself (`resolution: Snapshot`), and the files had the same checksums; the app was up
27 seconds after the reconcile. The other 25 apps' Restores still read `NoSnapshotContinue`, because those apps were new when
their volumes were made.

"Owner" steps are the owner's. "Agent" steps can be an agent's, once the owner says go. Until the pull request is merged, run
`just` from the branch's checkout; the merge is part of the procedure.

## What is lost

Prometheus, VictoriaLogs, Gatus and kguardian history, caches, and Scrypted's recordings. App volumes with a kopiur policy, the
databases and everything on the NAS come back. Grafana's dashboards all come from Git.

One thing exists only in the cluster and matters: cert-manager's ACME account key (Secret `cert-manager/gts`). Google binds an
external account binding (EAB) key to one ACME account, once, so **every rebuild needs a new EAB key** or no certificate is
issued ([Certificates](platform.md#certificates)). An unused key expires after 7 days: rebuild within that time.

The B2 mirrors need no pause. The [warning about them](backups/restore-from-b2.md) is about an empty or half-restored bucket on
the NAS, and this procedure leaves the buckets alone. Never empty `kopiur` or `cnpg` on the NAS while the cluster is down.

## 1. Before the day

1. Owner: make the EAB key and store it under a new property with today's date, so the running cluster keeps its own. The last line printed is
   the property and the key ID, neither of them secret. In fish:

   ```fish
   set -l f hmac_(date +%Y%m%d); set -l j (gcloud publicca external-account-keys create --project grey-rock-labs --format=json 2>/dev/null | string collect); and begin; op item get google-trust-services-eab --vault Kubernetes --format json; echo $j; end | jq -es --arg f $f '(.[1].b64MacKey // error("no key")) as $k | .[0] | if any(.fields[]; .label == $f) then error("field exists") else .fields += [{label: $f, type: "CONCEALED", value: $k}] end' | op item edit google-trust-services-eab --vault Kubernetes --format json - >/dev/null; and echo $f (echo $j | jq -r .keyId); set -e j
   ```

2. Agent: put the key ID in `issuers/gts.yaml` and the property in cert-manager's `externalsecret.yaml`, open the pull request
   and get it green. **Do not merge it.**
3. Owner *(this rebuild)*: make the recovery passphrase of k8s-01's disks. Nothing is printed:

   ```fish
   begin; op item get talos-machine-secrets --vault Infrastructure --format json; openssl rand -hex 32 | jq -R .; end | jq -es '.[1] as $v | .[0] | if [.fields[] | select(.label == "K8S_01_DISK_RECOVERY_PASSPHRASE")] | length != 1 then error("not one such field") elif ($v // "" | length) != 64 then error("no passphrase made") else .fields |= map(if .label == "K8S_01_DISK_RECOVERY_PASSPHRASE" then .value = $v else . end) end' | op item edit talos-machine-secrets --vault Infrastructure --format json - >/dev/null
   ```

4. Agent: merge whatever is open in nix-config. Its CI runner and Kritika run in this cluster.
5. Owner: download the ISOs, one for k8s-01 and k8s-02 and one for k8s-03:

   ```fish
   just talos download-image v1.15.0
   just talos download-image v1.15.0 k8s-03
   ```

## 2. Prove Secure Boot, before anything is wiped

Owner, per node, k8s-03 first. Shut it down (`just talos shutdown-node <node>`), then:

1. In the firmware: TPM on (on k8s-01 `AMD CPU fTPM` under CPU Configuration; it was set to
   `LPC TPM`, a module it does not have), Secure Boot in setup mode, so with its keys cleared.
2. Attach the node's Secure Boot ISO through the BMC or KVM and boot it. In its boot menu press Esc and choose
   `Enroll Secure Boot keys: auto`. The menu has that entry only in setup mode: if it is missing, the firmware still holds a
   platform key. Never pick `Reset system disk` here. The entry enrolls Sidero's and Microsoft's keys and reboots. PXE cannot replace this: it never
   shows that menu, and once the keys are in, the firmware refuses the unsigned iPXE that dns-01 serves.
3. Turn Secure Boot on if the firmware has not, and boot the ISO again. The proof is that it starts at all, then stops with
   `Talos is already installed to disk but booted from another media`. The ISO never touches an installed Talos. That can pass
   too fast to read on a screen; the check below shows the same.
4. Detach the ISO and boot the old installation. On k8s-03 it booted with Secure Boot left on; if a node's does not, turn
   Secure Boot off until the wipe. `tpm0` must be listed (here for k8s-01). `SECUREBOOT` is `true` if Secure Boot was left on,
   and `false` is expected if it had to be turned off for the old installation; the check before the install is in step 5:

   ```fish
   talosctl -e 10.1.20.10 -n 10.1.20.10 get securitystate
   talosctl -e 10.1.20.10 -n 10.1.20.10 ls /sys/class/tpm
   ```

Way back: Secure Boot off. Nothing on disk changed.

**Done on 2026-12-31 on all three nodes.** Each boots its old installation with Secure Boot left on: `SECUREBOOT` is `true` and
`tpm0` is listed. After k8s-01's restart everything was healthy again in about 5 minutes, except that Kustomization
`cert-manager-webhook-desec` stayed failed with 21 others waiting for it; suspending and resuming it fixed all of them.

If the ISO does not start with Secure Boot on, or k8s-01 lists no `tpm0`, stop here: the encrypted configuration cannot install.

## 3. Trial on k8s-03

k8s-03 holds nothing to keep and its name stays, so it can go first, days earlier, into the running cluster. That tests the
installer, the TPM and the encryption with only Scrypted's object detection down. Wipe and install it as in
[steps 5](#5-wipe) and [7](#7-the-workers), then:

```fish
talosctl -e 10.1.20.33 -n 10.1.20.33 get securitystate
talosctl -e 10.1.20.33 -n 10.1.20.33 get volumestatus
talosctl -e 10.1.20.33 -n 10.1.20.33 reboot
```

`SECUREBOOT` is `true`, STATE and EPHEMERAL are `ready` on `luks2`, and it comes back from the reboot by itself.

**Done on 2026-12-31.** Wiped with the command of step 5, installed from the branch. `get volumestatus -o yaml` shows
`encryptionProvider: luks2`, slot 0 `tpm`, PCR 7 and signed PCR 11 on both volumes, and `encryptionLockedToState` and
`encryptionAllowDiscards` on EPHEMERAL. After a reboot it answered again in 59 seconds, with both volumes opened from slot 0 and
nobody at the console; the node was Ready and the Scrypted worker ran. At each boot the log first says STATE `failed` with
`volume is encrypted, but no encryption config provided`, and opens it right after: harmless. Way back: turn
Secure Boot off, wipe it again and install it from `main`.

## 4. Stop and back up

1. Agent *(this rebuild)*: rename in NetBox (`k8s-01.internal.greyrock.io`, `kvm-k8s-01.internal.greyrock.io`, and the
   descriptions of the router's BGP source address and of both switch ports), then restart `dns-sync` on dns-01. This comes before the
   backup, because NetBox runs in the cluster and is restored from it. Also rename the BGP connections on office-gw and crs309
   and the port names on the ICX switches, as in `docs/network/tools/`, and store the BMC's password under
   `op://Kubernetes/cert-updater/k8s-01-password`.
2. Agent or owner: `just k8s-bootstrap stop-apps`. It stops Flux, the CronJobs and every app that writes data, and waits for
   running Jobs and for the apps' pods to end; it fails if a Job takes longer than 10 minutes. The databases, their operator,
   kopiur, CrowdSec, the gateways and monitoring keep running.
3. Once it ends with `Every app that writes data has stopped`: `just k8s-bootstrap last-backup`. It snapshots every app volume and backs up every database,
   waits for all of it, then asks Kopia itself whether the repository on the NAS holds each of these snapshots. It must end with
   `All snapshots and database backups are complete, and every snapshot is in the repository`.
4. Check that the database backups are on the NAS. Every line must show the time of the last step:

   ```fish
   kubectl get objectstores.barmancloud.cnpg.io -A -o json | jq -r '.items[] | .metadata.name as $n | .status.serverRecoveryWindow // {} | to_entries[] | "\($n) \(.key) \(.value.lastSuccessfulBackupTime)"'
   ```

A failed snapshot or backup means stop: nothing may be wiped. The hourly schedules keep running meanwhile, and retention keeps one
snapshot per hour, so a newer one can replace the one from this run; `last-backup` accepts it. Volumes can be smaller than an hour
before: SQLite merges its `-wal` file when an app stops (Plex: 560 MB).

<a id="way-back-before-the-wipe"></a>**Way back, until k8s-01 is wiped:**

1. `just k8s-bootstrap start-apps`. It resumes only the CronJobs that `stop-apps` suspended.
2. *(this rebuild)* Once NetBox is up, put the old names back in it, restart `dns-sync` on dns-01, and rename the BGP connections
   and switch ports back. Until then the BMC certificate job cannot reach the BMC. Both must answer:

   ```fish
   dig +short kerfuffle.internal.greyrock.io kvm-kerfuffle.internal.greyrock.io
   ```

## 5. Wipe

Owner. Attach the Secure Boot ISO to each node and turn Secure Boot on for its next boot. Look at the disks right before
wiping, because `sda` and `sdb` can swap:

```fish
talosctl -e 10.1.20.10 -n 10.1.20.10 get disks
talosctl -e 10.1.20.31 -n 10.1.20.31 get disks
```

On k8s-01, `sda` and `sdb` must be the two 24 TB drives (serials `ZYDHJWC9` and `ZYDJ1E1P`); on k8s-02, `sda` the 800 GB Intel
SSD. These disks have to be named: Talos finds an old volume by its partition label and then refuses it
(`block dev type mismatch`) instead of encrypting it. `just talos reset-node` leaves them alone, so it is not enough.

Workers first, while k8s-01 is still up:

```fish
talosctl -e 10.1.20.33 -n 10.1.20.33 reset --graceful=false --wipe-mode all --reboot --wait=false
talosctl -e 10.1.20.31 -n 10.1.20.31 reset --graceful=false --wipe-mode all --user-disks-to-wipe /dev/sda --reboot --wait=false
```

**The next command is the point of no return.** Up to here, the [way back](#way-back-before-the-wipe) and
reinstalling the workers from `main` bring the old cluster back. After it, only the backups do:

```fish
talosctl -e 10.1.20.10 -n 10.1.20.10 reset --graceful=false --wipe-mode all --user-disks-to-wipe /dev/sda,/dev/sdb --reboot --wait=false
```

Each node boots the ISO into maintenance mode. With an empty disk the firmware may first try the network and report a Secure Boot
violation: choose the ISO or stick in its one-time boot menu. One stick serves k8s-01 and k8s-02 in turn, since Talos runs from
memory once it is in maintenance mode. Check `SECUREBOOT true` on each before going on; if it is false, turn Secure Boot
on in the firmware and boot the ISO again:

```fish
for ip in 10.1.20.10 10.1.20.31 10.1.20.33; talosctl -n $ip get securitystate --insecure; end
```

If a reset fails halfway, boot the ISO and wipe from maintenance mode (`talosctl -n <ip> wipe disk <disk> --insecure`), or
choose `Reset system disk` in its boot menu when it stops because Talos is still installed.

## 6. Merge and bootstrap k8s-01

1. Agent: merge the pull request. Not earlier: on the running cluster it would move Scrypted's volumes and the miroir pool to a
   node that does not exist. If GitHub refuses the merge, `just k8s-bootstrap cluster` must wait: Flux syncs `main`.
2. Owner: detach the ISO or stick from every node. Talos runs from memory in maintenance mode, and a node that boots the ISO again
   after the install stops there while the next command waits for it.
3. Owner, from the main checkout, with all three nodes in maintenance mode and `op` signed in: Talos's secrets and Connect's
   credentials come from 1Password:

   ```fish
   git pull
   just k8s-bootstrap cluster
   ```

   It installs all nodes, k8s-01 first, and writes the Talos client configuration. A worker that is not in maintenance mode is
   reported and skipped ([step 7](#7-the-workers)). Do not run it again on a cluster that came up: use the stage that failed.

If a node does boot the ISO again, it stops with `Talos is already installed to disk but booted from another media`: detach it and
restart the node. The waiting command then goes on.

k8s-01 took 5 minutes from its configuration to a running API server, most of it downloading the installer and encrypting the two
24 TB drives. Until then STATE reads `failed` (`no disks matched selector for volume`), which is normal.

BIND's primary gets its zone `greyrock.io` back without help: kopiur fills its volume from the latest snapshot, and before BIND starts
an init container takes a newer copy if a server in `bind/primary/resources/copies` has one. If it refuses to start:
[Zone `greyrock.io` lost](runbooks.md#zone-greyrockio-lost).

Before Flux starts, the `dns`
stage writes the DNS records of the NixOS hosts' services. external-dns still owns those records in Technitium from the old
cluster and deletes what it owns and does not find: without that stage `bao.greyrock.io` and `s3.greyrock.io` disappear until
`nix-config-dns` applies, which can take an hour, and nothing restores meanwhile.

| What goes wrong | Way on |
| --- | --- |
| `apply-node` cannot resolve `k8s-01` | The NetBox rename has not reached DNS: restart `dns-sync` on dns-01 |
| Rendering stops with an error of `op` | Sign in to 1Password again and rerun; every stage can be repeated |
| A volume stays `failed` with `TPM` in the error | Secure Boot or the TPM is off: fix it in the firmware, wipe the node, apply again |
| A volume stays `failed` with `block dev type mismatch` | That disk was not wiped: `talosctl -n <node> wipe disk <disk>`, then reboot |
| `bao.greyrock.io` or `s3.greyrock.io` does not resolve | `just k8s-bootstrap dns` |
| Certificates stay not Ready, `externalAccountRequired` or `unauthorized` in the `gts` ClusterIssuer | The EAB key was used or has expired: make a new one (step 1) and change the key ID |
| MiroirNode `k8s-01` reports no pool | `talosctl -n k8s-01 ls /dev/mapper` must list `luks2-r-miroir` (miroir on LUKS works: checked on 2026-12-31) |

## 7. The workers

The bootstrap installs them. Only if it reported one as not configured, or for the trial in step 3:

```fish
just talos apply-node k8s-02 --insecure
just talos apply-node k8s-03 --insecure
```

Wipe every node, also one that was installed recently: a worker that keeps its data partition still has the old Cilium
configuration and reports Ready before the new cluster has a network.

## 8. Check that everything is back

```fish
kubectl get nodes
for n in k8s-01 k8s-02 k8s-03; talosctl -n $n get securitystate; talosctl -n $n get volumestatus; end
kubectl get miroirnodes
kubectl get kustomizations.kustomize.toolkit.fluxcd.io,helmreleases.helm.toolkit.fluxcd.io -A | grep -v True
kubectl get certificates -A
kubectl get restores.kopiur.home-operations.com -A
kubectl get restores.kopiur.home-operations.com -A -o json | jq -r '.items[] | select(.status.resolved.resolution != "Snapshot") | "\(.metadata.namespace)/\(.metadata.name) \(.status.resolved.resolution)"'
kubectl get clusters.postgresql.cnpg.io -A
```

Certificates take about 25 minutes, and until then the apps have no HTTPS: `greyrock.io` and `cadshosting.com` need two DNS-01
challenges each, one after the other under the same name. cert-manager checks again by itself: do not delete anything, which
starts over. `unleashed-backup` stays `Pending` until its CronJob first runs.

The second `restores` command must print nothing once all are `Completed`. `NoSnapshot` means the volume started empty; `null`
means it is still waiting. Every database is `Cluster in healthy state`. An
unreachable repository does not give empty volumes; those restores wait and retry. If an app is empty although it has
snapshots, [restore its volume](runbooks.md#restore-one-apps-volume) before it takes new ones.

Owner: give OpenBao the new secret of its Pocket ID client. The Pocket ID operator makes a new secret for every client on the new
cluster and retires the old one, and nothing passes OpenBao's on. Until this is done, every new Pocket ID login to OpenBao fails
with `invalid_client`, while logins from before the rebuild keep working until they expire. Wait until
`kubectl -n auth get pocketidoidcclient openbao` is Ready and Pocket ID has its certificate, because OpenBao checks the discovery
URL before it saves the secret: `curl -fsS https://auth.greyrock.io/.well-known/openid-configuration` must succeed. Then, with
`op` signed in (`eval (op signin)` where the 1Password app does not do it):

```fish
op read "op://OpenBao/NAS OpenBao - userpass/password" | tr -d '\n' | mise x -- bao login -no-print -address=https://bao.greyrock.io -method=userpass username=todd password=- >/dev/null
and mise x -- scripts/openbao/nas-owner-login.sh setup
```

Then log in at `https://bao.greyrock.io` through Pocket ID in a private window: a browser that is still logged in does not test the
new secret. RustFS and zot on the NAS get theirs from sops files in nix-config: replace both
([Secrets](platform.md#secrets)), or their logins fail the same way. *(this rebuild: done for OpenBao on 2026-12-31; Pocket ID refused its
logins before it and accepted the next.)*

Then open Pocket ID, NetBox, Nextcloud, Paperless and Miniflux and look for a change made just before step 4. Scrypted needs
its two NVR volumes `Bound` and starts recording from nothing.
`kubectl -n selfhosted get jobs` must show the last `nextcloud-cron` as `Complete`; if not:
[Nextcloud's cron job fails after a restore](runbooks.md#nextclouds-cron-job-fails-after-a-restore).

`UnleashedBackupMissing`, `OpenBaoKvPurgeMissing` and `OffsiteSyncMissing` fire about 30 minutes after the rebuild, because their CronJobs
have not run on the new cluster yet. Each clears after its first successful run, all within a day.

Agent, afterwards: remove the EAB key that the new one replaces from `op://Kubernetes/google-trust-services-eab`. *(this rebuild: done on
2026-12-31 in OpenBao, `hmac` and `cert-updater`'s `kerfuffle-password` removed after the `gts` ClusterIssuer was Ready and the BMC job
had updated both BMCs.)*

## A node's TPM no longer unlocks its disks

Before a planned firmware update, read [the runbook](runbooks.md#before-a-bios-update-on-a-talos-node). After a firmware update, cleared Secure Boot keys, a cleared TPM or a new board, the TPM may refuse. This follows from reading
Talos 1.15's source; it has not been tried. First put the firmware settings back: Secure Boot on, same keys. If that is not it:

- **k8s-02, k8s-03:** wipe and install again (steps 5 and 7). They hold nothing to keep.
- **k8s-01:** wipe it and restore from the backups, this page from step 5. That is the supported way.

The recovery passphrase in slot 1 opens EPHEMERAL, the miroir pool and the NVR drives without the TPM, but STATE has only the TPM,
because Talos keeps its key options in plaintext, and Talos reads no configuration without STATE. So it helps only if STATE alone
is wiped, and the normal ways do more: the ISO stops at an installed Talos, its `Reset system disk` erases everything on the
system disk, and the installed image's `Reset to maintenance mode` also erases EPHEMERAL, which holds etcd. **Experimental, never
tried:** an ISO from a Secure Boot schematic with `customization.extraKernelArgs: [talos.experimental.wipe=system:STATE]`. By
the source it wipes STATE and reboots by itself, and would wipe again if it booted again: boot it once only, through the
firmware's one-time boot menu with the installed disk next in the boot order, or detach it as the node reboots. The node should
then boot from disk into maintenance mode, where the configuration is applied again. Try it only when what is on the disks is newer than the backups and worth the time.
