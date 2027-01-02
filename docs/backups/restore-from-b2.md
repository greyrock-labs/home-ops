# Restoring from the Backblaze B2 offsite copy

Use this when the NAS (`nas`) and its S3 data are gone, with or without the
cluster. If only the cluster is lost and S3 on `nas` is intact, skip to
[Bootstrap the cluster](#3-bootstrap-the-cluster).

## What is where

Everything that matters is backed up to S3 on `nas` (`https://s3.greyrock.io`) and mirrored
nightly to B2. The buckets are in [RustFS](../nas/README.md#rustfs).

| Bucket on `nas` | B2 bucket                 | Contents                                                      | Mirrored by                                             |
| -------------- | ------------------------- | ------------------------------------------------------------- | ------------------------------------------------------- |
| `kopiur`       | `home-ops-kopiur-backups` | Kopia repository with every app PVC (`ClusterRepository/nas`) | `RepositoryReplication/b2`, 05:00 America/New_York      |
| `cnpg`         | `home-ops-cnpg-backups`   | CloudNativePG base backups + WAL, one prefix per cluster      | `CronJob/offsite-sync` (rclone), 04:00 America/New_York |
| `nextcloud`    | `home-ops-nextcloud-backups` | Nextcloud's file contents, encrypted; names are in its database | The same job, after `cnpg`                              |

The mirrors live in `system`: `kubernetes/apps/system/kopiur/repository/` and
`kubernetes/apps/system/offsite-sync/`. The B2 copy can lag the NAS by up to a
day.

Not backed up anywhere: the regenerable cache volumes (`plex-cache`, `radarr-cache`,
`sabnzbd-cache`), `silo-meilisearch` and `motte`, which rebuild themselves.

### Secrets you need (1Password, vault `Kubernetes`)

| Item                            | Keys                                             | Used for                        |
| ------------------------------- | ------------------------------------------------ | ------------------------------- |
| `backblaze-b2-kopiur`   | `access_key_id`, `secret_access_key`, `endpoint`, `region` | Reading `home-ops-kopiur-backups` |
| `backblaze-b2-cnpg`     | the same                                         | Reading `home-ops-cnpg-backups` |
| `backblaze-b2-nextcloud` | the same                                        | Reading `home-ops-nextcloud-backups` |
| `kopiur`                | `repository_password`                            | Decrypting the Kopia repository |
| `rustfs-s3-kopiur`      | `access_key_id`, `secret_access_key`             | S3 keys for the `kopiur` bucket |
| `rustfs-s3-cnpg`        | `access_key_id`, `secret_access_key`             | S3 keys for the `cnpg` bucket   |
| `rustfs-s3-offsite-sync-cnpg` | `access_key_id`, `secret_access_key`       | `offsite-sync`, reading `cnpg`  |
| `rclone-crypt-nextcloud` | `password`, `password2`                         | Decrypting it                   |
| `rustfs-s3-nextcloud`   | `access_key_id`, `secret_access_key`             | S3 keys for the `nextcloud` bucket |
| `rustfs-s3-offsite-sync-nextcloud` | `access_key_id`, `secret_access_key`  | `offsite-sync`, reading `nextcloud` |
| `rustfs-s3-silo`        | `access_key_id`, `secret_access_key`             | S3 keys for `silo-assets` and `silo-private` |

They are read with your `op`, or by an agent with its service account
([.agents/instructions/onepassword.instructions.md](../../.agents/instructions/onepassword.instructions.md)).
The NAS OpenBao itself restores without OpenBao: its B2 key and age key are read from
1Password (step 1).

Each B2 key is limited to its own bucket ([keys](README.md#lifecycle-rules-and-keys)). Downloads are free up to three times the
average amount stored in the month, enough for a full restore, and cost $0.01/GB after that.

## ⚠️ Read before starting: don't let the mirrors run against empty buckets

`offsite-sync` runs `rclone sync` **from** the NAS **to** B2, so it deletes from B2 what the NAS no longer has. It skips a
bucket that is empty or holds less than half the objects of its copy ([the guard](README.md#offsite-copy-backblaze-b2)), but
a half-restored bucket can pass that check. Then a run deletes up to half of the copy, at most 2000 objects, before it fails: from `cnpg`, B2 hides
them and deletes them for good 7 days later (`--s3-versions` lists them); from `nextcloud`, they move from `current/` to
`deleted/` and stay for 30 days. The Kopia replication can't open an empty source repository, but don't rely on it.

So: **put the data back on the NAS before the cluster comes up**. If the
cluster is already running, suspend both mirrors first:

```sh
flux -n system suspend kustomization offsite-sync
flux -n system suspend kustomization kopiur-repository
kubectl -n system patch cronjob offsite-sync --type merge -p '{"spec":{"suspend":true}}'
kubectl -n system patch repositoryreplication b2 --type merge -p '{"spec":{"suspend":true}}'
kubectl -n system get jobs
```

Suspending does not stop a run that has already started. If the last command lists an unfinished job of `offsite-sync` or of
the replication `b2`, delete it before going on. This returns once its pod is gone too:

```sh
kubectl -n system delete job <name> --cascade=foreground
```

Resume them only after step 2 is verified, as [step 4](#4-resume-the-mirrors-and-verify) describes.

## 1. Rebuild S3 on the NAS

1. Install NixOS on `nas` again ([nix-config](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/nas.md)), with its pools and datasets.
   Its key has to be at `/var/lib/sops-nix/key.txt` (1Password, vault Infrastructure, `sops - nas age key`): every service there has its secrets from sops files.
2. Bring back the NAS OpenBao (below), for dns-01 and dns-02, which still read it.
3. RustFS needs its four formatted SSDs (nix-config, above). Any
   two of the four disks hold everything. If its data was lost it starts empty: from a checkout of nix-config on the
   workstation (bash, with the owner's `op`), give every consumer its bucket, user, policy and a new key. A consumer whose place still holds a key keeps it
   and gets no user, so on an empty RustFS first remove the old keys, at the places the script lists: archive the items in
   1Password. Go on only if that ends with "old keys gone"; it can be run again. Only on an empty RustFS: on a running one the consumers lose their access:

   ```sh
   (
     set -euo pipefail
     list=$(scripts/rustfs-setup.sh consumers)
     if [ -z "$list" ] || awk '{print $3}' <<<"$list" | grep -qvE '^op://(Kubernetes|Infrastructure)/'; then echo "nix-config is too old: pull it"; exit 1; fi
     for vault in Kubernetes Infrastructure; do
       items=$(op item list --vault "$vault" --format json | jq -er '.[].title')
       while read -r _ _ path _; do
         [[ $path == "op://$vault/"* ]] || continue
         if grep -qxF "${path##*/}" <<<"$items"; then op item delete "${path##*/}" --vault "$vault" --archive </dev/null; fi
       done <<<"$list"
     done
     echo "old keys gone"
   )
   ```

   Then:

   ```sh
   root() { SOPS_AGE_KEY="$(op document get "sops - owner age key")" nix shell nixpkgs#sops -c sops decrypt --extract "[\"$1\"]" secrets/nas/rustfs.yaml; }
   export RC_HOST_root="https://$(root access_key):$(root secret_key)@rustfs.greyrock.io"
   nix shell nixpkgs#rustfs-cli nixpkgs#jq nixpkgs#openssl nixpkgs#curl -c scripts/rustfs-setup.sh create
   ```

   After step 2, run it once more with `protect` instead of `create`: it turns on versioning with its 7-day rule and gives the group `rustfs-admins` its policy.
   The buckets of Silo, `niks3-cache`, `kritika-cache` and `restic-*` have no copy and start empty. Each desktop needs its new key in
   `/etc/restic/home.env` and a first backup ([nix-config](https://github.com/greyrock-labs/nix-config/blob/main/docs/backup.md#setting-up-a-machine), steps 4 and 5).

### OpenBao

Only dns-01 and dns-02 read secrets from the NAS OpenBao; the other hosts and the copies from B2 below do not need it. If it was lost with the NAS,
restore it from its snapshots in B2 first; that needs the unlocker on dns-01. Fetch the newest snapshot
from the workstation with the bucket's keys in 1Password and decrypt it straight into a
root-only file on the rebuilt NAS (bash, the owner's `op`, nothing is printed). The bucket's key is also in
nix-config's `secrets/nas/backblaze-b2-openbao-backups.yaml`, for the NAS: change it in both.

```sh
item='op://OpenBao/Backblaze - B2 - OpenBao Backups'
export RCLONE_CONFIG_B2_TYPE=s3 RCLONE_CONFIG_B2_PROVIDER=Other RCLONE_CONFIG_B2_NO_CHECK_BUCKET=true
export RCLONE_CONFIG_B2_ACCESS_KEY_ID="$(op read "$item/access_key_id")"
export RCLONE_CONFIG_B2_SECRET_ACCESS_KEY="$(op read "$item/secret_access_key")"
export RCLONE_CONFIG_B2_ENDPOINT="$(op read "$item/endpoint")" RCLONE_CONFIG_B2_REGION="$(op read "$item/region")"
object=$(mise x rclone -- rclone lsf b2:home-ops-openbao-backups | sort | tail -n 1)
mise x rclone -- rclone cat "b2:home-ops-openbao-backups/$object" |
  mise x age@1.4.0 -- age -d -i <(op read 'op://OpenBao/OpenBao Backups - age/password') |
  ssh nas.internal.greyrock.io 'sudo sh -c "umask 077; cat > /run/openbao-restore.snap"'
```

Then restore it into the new, empty OpenBao as the
[restore drill](../../scripts/openbao/README.md#restore-drill) describes for a real recovery
(skip the drill's own download).

## 2. Copy B2 back to the NAS

Run from the repository on the workstation in bash or zsh, not fish (rclone via mise; secrets come from 1Password with your `op`; nothing is printed):

```sh
b() { op read "op://Kubernetes/$1/$2"; }
export RCLONE_CONFIG_B2_TYPE=s3 RCLONE_CONFIG_B2_PROVIDER=Other RCLONE_CONFIG_B2_NO_CHECK_BUCKET=true
export RCLONE_CONFIG_T_TYPE=s3 RCLONE_CONFIG_T_PROVIDER=Other RCLONE_CONFIG_T_ENDPOINT=https://s3.greyrock.io RCLONE_CONFIG_T_FORCE_PATH_STYLE=true

for bucket in kopiur cnpg; do
  export RCLONE_CONFIG_B2_ACCESS_KEY_ID="$(b backblaze-b2-$bucket access_key_id)" RCLONE_CONFIG_B2_SECRET_ACCESS_KEY="$(b backblaze-b2-$bucket secret_access_key)"
  export RCLONE_CONFIG_B2_ENDPOINT="$(b backblaze-b2-$bucket endpoint)" RCLONE_CONFIG_B2_REGION="$(b backblaze-b2-$bucket region)"
  export RCLONE_CONFIG_T_ACCESS_KEY_ID="$(b rustfs-s3-$bucket access_key_id)" RCLONE_CONFIG_T_SECRET_ACCESS_KEY="$(b rustfs-s3-$bucket secret_access_key)"
  mise x rclone -- rclone copy "b2:home-ops-$bucket-backups" "t:$bucket" --fast-list --transfers 8 --progress
  mise x rclone -- rclone size "b2:home-ops-$bucket-backups" --fast-list
  mise x rclone -- rclone size "t:$bucket" --fast-list
done
```

`copy` never deletes, so re-running it after an interruption is safe. Expect
about 40 GB in total (Kopiur is most of it).

The two sizes printed after each copy must match.

### Nextcloud's files

Tested on 2026-12-24: the database was recovered from the offsite copy (then on R2) into a temporary cluster, every file it listed was in the copy, and all 332 user files came back identical.

Tested on 2026-12-29 from B2: the Nextcloud and NetBox databases recovered on the workstation with matching row counts, 20 random Nextcloud files and the Radarr, Paperless and Pocket ID volumes came back identical, every Kopia snapshot verified, and the Technitium, OpenBao and Fluxer backups decrypted.

In the same shell, copy the files back through `crypt`. `deleted/` then fills in objects that the restored database still lists but a later run removed;
copy the days since the last database backup, or all of them. Extra objects do no harm.

```sh
export RCLONE_CONFIG_N_TYPE=s3 RCLONE_CONFIG_N_PROVIDER=Other RCLONE_CONFIG_N_NO_CHECK_BUCKET=true
export RCLONE_CONFIG_N_ACCESS_KEY_ID="$(b backblaze-b2-nextcloud access_key_id)" RCLONE_CONFIG_N_SECRET_ACCESS_KEY="$(b backblaze-b2-nextcloud secret_access_key)" RCLONE_CONFIG_N_ENDPOINT="$(b backblaze-b2-nextcloud endpoint)" RCLONE_CONFIG_N_REGION="$(b backblaze-b2-nextcloud region)"
export RCLONE_CONFIG_C_TYPE=crypt RCLONE_CONFIG_C_REMOTE=n:home-ops-nextcloud-backups
export RCLONE_CONFIG_C_PASSWORD="$(b rclone-crypt-nextcloud password | tr -d '\n' | mise x rclone -- rclone obscure -)" RCLONE_CONFIG_C_PASSWORD2="$(b rclone-crypt-nextcloud password2 | tr -d '\n' | mise x rclone -- rclone obscure -)"
export RCLONE_CONFIG_NT_TYPE=s3 RCLONE_CONFIG_NT_PROVIDER=Other RCLONE_CONFIG_NT_ENDPOINT=https://s3.greyrock.io RCLONE_CONFIG_NT_FORCE_PATH_STYLE=true
export RCLONE_CONFIG_NT_ACCESS_KEY_ID="$(b rustfs-s3-nextcloud access_key_id)" RCLONE_CONFIG_NT_SECRET_ACCESS_KEY="$(b rustfs-s3-nextcloud secret_access_key)"
mise x rclone -- rclone copy c:current nt:nextcloud --fast-list --transfers 8 --progress
mise x rclone -- rclone lsf --dirs-only c:deleted | sort -r | while read -r d; do mise x rclone -- rclone copy "c:deleted/$d" nt:nextcloud --ignore-existing </dev/null; done
```

## 3. Bootstrap the cluster

Rendering the Talos configuration reads the item `talos-machine-secrets` from 1Password with the owner's login.

Before the bootstrap, from [Rebuild the cluster from scratch](../cluster-rebuild.md): make a new EAB key for cert-manager and
merge its key ID ([step 1](../cluster-rebuild.md#1-before-the-day)), and have all three nodes with wiped disks in maintenance mode
on the Secure Boot ISO ([step 5](../cluster-rebuild.md#5-wipe)). Then:

```sh
just k8s-bootstrap cluster
```

Flux then brings the apps up, and the data restores itself as each one is
created:

- **App volumes (Kopiur):** every app using `components/kopiur/backup` creates
  its PVC with `dataSourceRef: Restore/<app>`, which populates it from the
  newest snapshot of `SnapshotPolicy/<app>`. `onMissingSnapshot: Continue`
  means **an app whose snapshot can't be found starts with an empty volume**.
  That's another reason step 2 has to finish first.
- **Postgres (CNPG):** every cluster from `components/cnpg/pg18` has a permanent
  `bootstrap.recovery` stanza. A newly created cluster restores the latest base
  backup and replays WAL from its `<app>-postgres-pg18` prefix in `cnpg`, then
  carries on archiving to the same prefix. Don't use `initdb` or
  `just k8s seed-cnpg` here: those are for clusters that have no backups yet.

RustFS and zot on the NAS still have the old secrets of their Pocket ID clients. Once both clients are Ready, copy the new ones
([platform, "Secrets"](../platform.md#secrets)), merge that in nix-config, and log in to both once the NAS has it.

Watch for apps that came up empty:

```sh
kubectl get restores.kopiur.home-operations.com -A
kubectl get clusters.postgresql.cnpg.io -A
```

## 4. Resume the mirrors and verify

1. If you suspended the mirrors above, resume them. Undo both patches yourself: `flux resume` does not restore the CronJob,
   because Helm owns it and its HelmRelease does not correct drift.

   ```sh
   kubectl -n system patch cronjob offsite-sync --type merge -p '{"spec":{"suspend":false}}'
   kubectl -n system patch repositoryreplication b2 --type merge -p '{"spec":{"suspend":false}}'
   flux -n system resume kustomization offsite-sync
   flux -n system resume kustomization kopiur-repository
   ```

   Neither may answer `true`:

   ```sh
   kubectl -n system get cronjob offsite-sync -o jsonpath='{.spec.suspend}{"\n"}'
   kubectl -n system get repositoryreplication b2 -o jsonpath='{.spec.suspend}{"\n"}'
   ```

2. Trigger a replication run instead of waiting for 05:00, and check it:

   ```sh
   kubectl -n system annotate repositoryreplication b2 kopiur.home-operations.com/run-requested="$(date -u +%Y-%m-%dT%H:%M:%SZ)" --overwrite
   kubectl -n system get repositoryreplication b2 -o jsonpath='{.status.manualRun}{"\n"}'
   ```

   The first run after a copy uploads the whole Kopia repository again: `kopia repository sync-to` copies every
   blob that is newer at the source, and a copy gives each one a new time. It deletes nothing for that reason.

3. Optionally, prove the B2 Kopia copy opens independently of the cluster:

   ```sh
   b() { op read "op://Kubernetes/$1/$2"; }
   D=$(mktemp -d); export KOPIA_CONFIG_PATH=$D/b2.config KOPIA_CACHE_DIRECTORY=$D/cache KOPIA_LOG_DIR=$D/logs
   export KOPIA_PASSWORD="$(b kopiur repository_password)"
   mise x kopia@latest -- kopia repository connect s3 --readonly --bucket home-ops-kopiur-backups --region "$(b backblaze-b2-kopiur region)" \
     --endpoint "$(b backblaze-b2-kopiur endpoint | sed 's#https://##')" \
     --access-key "$(b backblaze-b2-kopiur access_key_id)" \
     --secret-access-key "$(b backblaze-b2-kopiur secret_access_key)"
   mise x kopia@latest -- kopia snapshot list --all
   rm -rf "$D"
   ```

## If the NAS can't be rebuilt for a while

You can run the cluster directly against B2, but it touches several manifests
and new backups then land only in B2:

- `kubernetes/apps/system/kopiur/repository/clusterrepository.yaml`: set the
  backend to the endpoint, region and bucket of `RepositoryReplication/b2`,
  and `secretRef: kopiur-b2-secret`.
- `kubernetes/components/cnpg/base/`: set `CNPG_ENDPOINT` and `CNPG_BUCKET`
  (per app in `ks.yaml` or as component defaults), and point the objectstore
  ExternalSecret at the item `backblaze-b2-cnpg` (same field names).
- Suspend `offsite-sync` and `RepositoryReplication/b2`, because source and
  destination would be the same.

Once the NAS is back, copy B2 to it (step 2) and revert those changes.
