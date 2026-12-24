# Nextcloud on S3 and PostgreSQL Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the SQLite, local-disk Nextcloud with a fresh one on Garage S3 and CloudNativePG, with every live file back and a proven offsite copy.

**Architecture:** Prove Nextcloud against Garage with a throwaway pod, save the old install twice, then empty the existing volume and let the chart install fresh. `offsite-sync` gains an encrypted copy of the bucket.

**Tech Stack:** Nextcloud chart, Garage, CloudNativePG, External Secrets with OpenBao, rclone, Flux.

**Spec:** [design.md](design.md)

## Global Constraints

- S3 is `s3.greyrock.io`, port 443, region `us-east-1`, path-style only.
- One credential per consumer; no value is printed or passed on a command line.
- Garage work is done as `todd` with `sudo garage` on `nas.internal.greyrock.io`, using the agent's own key.
- Cloudflare work uses the owner's signed-in `cf` CLI, only for the bucket and token named here; deletes need `--force`. The owner runs `bao kv metadata put`, which agents are refused.
- Task 4 empties a volume: it needs a separate go from the owner.
- Never run `flux reconcile`. The one suspend and resume is in Task 4.
- Tick each step when verified, with a result line under it.

## Review Focus

1. A desktop client signs in to the empty server: local files must survive (Task 4, step 1; Task 5, step 5).
2. A multi-GB upload through Nextcloud arrives intact in Garage (Task 1, step 4).
3. The database is recreated with a new password: Nextcloud still connects (Task 1, step 5).
4. File names with spaces, accents or a leading dot survive the re-upload (Task 5, step 4).
5. A file deleted after the last database backup is still recoverable (Task 6, step 5).

## Task 1: Buckets, keys and a throwaway test

**Produces:** bucket `nextcloud`; `kv/cluster/garage-s3-nextcloud` and `kv/cluster/garage-s3-offsite-sync-nextcloud`, each with `access_key_id` and `secret_access_key`.

- [x] **Step 1:** Create buckets `nextcloud` and `nextcloud-test`, and keys `nextcloud` (read and write on `nextcloud`), `offsite-sync-nextcloud` (read on `nextcloud`) and `nextcloud-test` (read and write on `nextcloud-test`). `sudo garage bucket info <bucket>` shows only those grants.
  2026-12-24: created; `garage bucket info` shows read and write for `nextcloud`, read for `offsite-sync-nextcloud`, and the test key only on its own bucket.
- [x] **Step 2:** Store the first two keys at the paths above, from stdin. The four stored values all differ by hash. The test key goes only into a temporary Kubernetes Secret.
  2026-12-24: both paths are at version 1; the stored values match the issued ones and all four differ, by hash.
- [x] **Step 3:** By hand, run a pod `nextcloud-s3-test` in `selfhosted`: the deployed Nextcloud version's `-apache` image, a `postgres:18` sidecar, emptyDir storage, and the `OBJECTSTORE_S3_*` and `POSTGRES_*` variables. The Nextcloud database role must not be a superuser, like CNPG's. Mount the `db.config.php` from Task 2. `occ status` shows `installed: true`.
  2026-12-24: installed 35.0.4, `dbtype` `pgsql`, bucket `nextcloud-test`.
- [x] **Step 4:** Through a port-forward, upload with rclone's WebDAV backend (`vendor = nextcloud`): a 5 GiB random file, a 0-byte file, and `ä ö/.hidden file.txt`. Download them: SHA-256 matches for all three. `garage bucket info nextcloud-test` shows the bytes. Delete the 5 GiB file and empty the trash: the bytes go down.
  2026-12-24: all three SHA-256 values match. 5 GiB: 622 s up, 27 s down. Deleting it took the bucket from 5.8 GB to 0.47 GB, the rest being other test files. rclone ran inside the pod.
- [x] **Step 5:** Change the role's password in the sidecar and `POSTGRES_PASSWORD` in the Nextcloud container, keeping `config.php`. `occ status` still works.
  2026-12-24: by passing the new password to `occ` through the environment, not by restarting the container. It connects with `db.config.php` and fails without it. The image's Postgres trusts localhost, so set `scram-sha-256` in `pg_hba.conf` first or the test proves nothing.
- [x] **Step 5b:** Fix slow writes. Garage took new data at about 7 MB/s, because `data_fsync` waits for the disks once per 1 MiB block.
  2026-12-24: nix-config #209 set `block_size` to 10 MiB, live at 13:01:59. With new random data, 64 MiB straight to Garage: 8.4 to 9.9 s before, 0.7 to 1.1 s after.
  Through Nextcloud: 5 GiB in 622 s before (8.6 MB/s), 1 GiB in 43 s after (25 MB/s), checksum equal; 50 files of 100 KB in 14 s.
  Never time the same file twice: Garage stores repeated blocks once.
- [x] **Step 5c:** Find what limits uploads through Nextcloud now.
  2026-12-24, 512 MiB of new data in 64 MiB pieces: 20 s without Valkey, 11.1 to 11.7 s (about 46 MB/s) with it and a `Destination` header, as the official clients send.
  Without either, Nextcloud stores the pieces and then writes the whole file again (8.5 s, against 0.3 s). The live app has Valkey, so keep it.
  rclone sends no such header, so Task 5 uploads files above its chunk size the slow way. Of 1.0 to 1.6 s per piece, sending it to Garage is 0.6 to 1.0 s.
- [x] **Step 5d:** Find what limits Garage.
  2026-12-24: waiting for the disks to confirm each block. Per 10 MiB block, 233 ms in the real data folder against 86 ms in an empty Garage on the same pool:
  fsync of the file 152 against 56 ms, of its folder 76 against 32 ms, the rest mostly file lookups. Caddy, the network and the index add little. `tank` itself writes 998 MiB/s.
  An empty Garage on the SSD pool `drone` takes 64 MiB in 0.25 s, against 0.37 to 0.48 s on `tank`. Not found: why fsync is slower in the real folder.
- [x] **Step 6:** Delete the pod, its Secret, bucket `nextcloud-test` and key `nextcloud-test`. If step 4 or 5 failed, stop here: nothing live has changed.
  2026-12-24: all deleted; bucket `nextcloud` is empty and its two keys remain.

- [x] **Step 5e:** Garage's data moved to the SSD pool `drone` on 2026-12-24 (nix-config #210), done and measured by another session: on the real Garage, 64 MiB went from 0.94 to 0.26 s and
  50 files of 100 KB from 4.12 to 0.26 s. The owner decided against a further test before the move; Task 5 shows the speed through Nextcloud.

## Task 2: The application change

**Files:**
- Modify: `kubernetes/apps/selfhosted/nextcloud/ks.yaml`, and `helmrelease.yaml`, `externalsecret.yaml`, `ciliumnetworkpolicy.yaml` in its `app/`
- Modify: `docs/apps.md`, `docs/nas/README.md` (buckets and key table), `docs/backups/README.md`

**Consumes:** `kv/cluster/garage-s3-nextcloud`. **Produces:** cluster `nextcloud-postgres`, Secret `nextcloud-postgres-app` (from CNPG), Secret `nextcloud-s3`.

- [x] **Step 1:** `ks.yaml`: add `components/cnpg/pg18`, the `cloudnative-pg-barman-plugin` dependency and the `Cluster` health check, all as in `miniflux/ks.yaml`. Leave `KOPIUR_CAPACITY` at `100Gi`; a volume cannot shrink.
- [x] **Step 2:** `externalsecret.yaml`: a second ExternalSecret `nextcloud-s3`, keys `access-key` and `secret-key`.
- [x] **Step 3:** (Also the reloader annotation, so that a new password restarts the app.) `helmrelease.yaml`:

  ```yaml
  internalDatabase:
    enabled: false
  externalDatabase:
    enabled: true
    type: postgresql
    host: nextcloud-postgres-rw
    database: nextcloud
    existingSecret:
      enabled: true
      secretName: nextcloud-postgres-app
      usernameKey: username
      passwordKey: password
  nextcloud:
    objectStore:
      s3:
        enabled: true
        host: s3.greyrock.io
        bucket: nextcloud
        region: us-east-1
        usePathStyle: true
        existingSecret: nextcloud-s3
        secretKeys:
          accessKey: access-key
          secretKey: secret-key
    configs:
      db.config.php: |-
        <?php
        $CONFIG = array (
          // CNPG makes a new password when it recovers the cluster; config.php keeps the old one.
          'dbuser' => getenv('POSTGRES_USER'),
          'dbpassword' => getenv('POSTGRES_PASSWORD'),
        ); ?>
  ```

- [x] **Step 4:** `ciliumnetworkpolicy.yaml`: egress to endpoints labelled `k8s:cnpg.io/cluster: nextcloud-postgres`, TCP 5432. S3 is already reachable.
- [x] **Step 5:** (2026-12-24: 336 passed, 2 skipped; both have the variables; the PVC is not in the diff.) Run `flate test all` and `flate diff all` as in `AGENTS.md`. The Deployment and the CronJob both have the `OBJECTSTORE_S3_*` and `POSTGRES_*` variables, and the PVC is unchanged.
- [x] **Step 6:** Commit as tank and open the PR as a draft. **Do not merge before Task 4.** If a Nextcloud update merges first, rebase.

## Task 3: Save the old install (dropped)

Dropped by the owner on 2026-12-24: the new install starts empty and nothing from the old one is kept. The files are on the workstation and the desktop.

- [x] **Step 1:** Stop the sync clients on `todds-workstation` and `todds-desktop`.
  2026-12-24: both stopped. All 332 server files match both machines by SHA-256. The clients start again at the next login, so check both are still stopped before Task 4.

## Task 4: Switch (needs the owner's go)

- [ ] **Step 1:** The owner removes the Nextcloud account from every desktop client (three connections are known: two from CachyOS, one from NixOS), keeping the local files. Ask, and wait for the answer.
- [x] **Step 2:** From the PR's worktree, run `FLATE_PATH=$PWD/kubernetes/flux/cluster just --yes k8s seed-cnpg selfhosted nextcloud`. The shell sets `FLATE_PATH` to the main checkout, which has no database for Nextcloud yet. It finishes, and the `nextcloud-postgres-pg18` prefix exists in the `cnpg` bucket.
- [x] **Step 3:** State the exact change and get the go: everything on PVC `selfhosted/nextcloud` is deleted. Rollback is a revert of the PR and kopiur's last snapshot of the old install, which is kept for 7 days.
- [x] **Step 4:** Suspend the Kustomization, HelmRelease and CronJob; scale the Deployment to 0. Empty the volume from a temporary pod that mounts the PVC, then delete that pod. Clear Valkey (`FLUSHALL`), since it holds the old instance's cache and locks.
- [x] **Step 5:** Merge the PR on green CI, then resume the Kustomization and HelmRelease. Confirm the CronJob is no longer suspended.
- [x] **Step 6:** The HelmRelease and cluster are Ready. `occ status` shows `installed: true`; `occ config:system:get dbtype` shows `pgsql`; `objectstore arguments bucket` shows `nextcloud`. A CNPG base backup has completed.

2026-12-24: done, with the owner's go. Offline from 14:04 to 14:07. Step 1 is open: every client has to drop its old account before it connects again.

## Task 5: Put the files back

- [x] **Step 1:** The owner signs in at `https://files.greyrock.io` through Pocket ID. `occ user:list` shows `todd`, not a second account.
- [x] **Step 2:** Make an app password for `todd` with `occ user:auth-tokens:add`, kept on tmpfs.
- [x] **Step 3:** The workstation is the source. `rclone copy` its `Documents` and `Downloads` to `https://files.greyrock.io/remote.php/dav/files/todd`, leaving out `.sync_*.db*`, `.nextcloudsync.log*` and `.~lock.*`.
- [x] **Step 4:** `rclone check --download` reports 0 differences and 0 missing. Modification times match on a sample of 10 files.
- [ ] **Step 5:** Delete the app password. The owner reconnects one client to its existing local folder; no local file is deleted and no conflict files appear. Then the others.

2026-12-24: 332 files (8.6 GB) uploaded in 217 s. All match by a full download, with their dates. The app password is deleted; Step 5's reconnecting is open.
Uploads were held back by Envoy's HTTP/2 window of 64 KiB (#1953): 512 MiB in 64 MiB pieces, 4 at once, went from 46 to 99 MiB/s.
The desktop client uses HTTP/1.1, so #1953 does not change it: 2 GiB took 36 s. `todds-workstation` is reconnected with all 332 files intact; `todds-desktop` is open.

## Task 6: Offsite copy

**Files:**
- Modify: `kubernetes/apps/system/offsite-sync/app/helmrelease.yaml`
- Modify: `docs/backups/README.md`, `docs/backups/restore-from-r2.md`

**Consumes:** `kv/cluster/garage-s3-offsite-sync-nextcloud`, `kv/cluster/cloudflare-r2-nextcloud`.

- [x] **Step 1a:** Check that `cf` can do this.
  2026-12-24: a throwaway bucket and a token limited to it could write and read there and were refused on `home-ops-cnpg-backups`. Both deleted. The S3 access key is the token's `id`; the secret is the SHA-256 of its `value`.
- [ ] **Step 1b:** With `cf`, create R2 bucket `home-ops-nextcloud-backups` and an account token of the same name with `Workers R2 Storage Bucket Item Write` on that bucket only. Store `access_key_id`, `secret_access_key` and `endpoint` at `kv/cluster/cloudflare-r2-nextcloud`.
- [ ] **Step 2:** Generate two random values into `kv/cluster/rclone-crypt-nextcloud`, keys `password` and `password2`. Give the owner the `bao kv metadata put` commands for all four new paths.
- [ ] **Step 3:** Add remotes `garagenextcloud`, `r2nextcloud` and `nccrypt` (`crypt` over `r2nextcloud:home-ops-nextcloud-backups`; its passwords go through `rclone obscure -` at run time). After the `cnpg` sync, with its own `|| rc=1`:

  ```sh
  rclone sync garagenextcloud:nextcloud nccrypt:current $flags --backup-dir "nccrypt:deleted/$(date +%F)" || rc=1
  # By folder name: moved objects keep their old modification time, so --min-age would delete them at once.
  cutoff=$(date -d "@$(($(date +%s) - 2592000))" +%F)
  for d in $(rclone lsf --dirs-only nccrypt:deleted 2>/dev/null); do
    if expr "${d%/}" \< "$cutoff" >/dev/null; then rclone purge "nccrypt:deleted/${d%/}" || rc=1; fi
  done
  ```

- [ ] **Step 4:** Test the script in the pinned rclone image with local directories as remotes: a removed file lands in `deleted/<today>`, a folder dated 31 days ago is purged, and one dated 29 days ago stays.
- [ ] **Step 5:** Open the PR; merge on green CI. Run the job once from the CronJob: it succeeds, and `rclone cryptcheck` finds no differences. Delete a test file in Nextcloud, empty the trash, run again: its object is under `deleted/`.
- [ ] **Step 6:** In `restore-from-r2.md`, add the two new R2 paths, the bucket's restore through `crypt`, and this order: database, then `current/`, then missing objects from `deleted/`. Add the new sync to the warning about empty buckets.

## Task 7: Restore drill and cleanup

- [ ] **Step 1:** With a temporary Garage bucket and key, both named `nextcloud-drill`, copy the `nextcloud-postgres-pg18` prefix back from R2. Recover a temporary cluster `nextcloud-postgres-drill` from it, with no WAL archiving.
- [ ] **Step 2:** Every `fileid` of a file in the drill database's `oc_filecache` has an object in `nccrypt:current` or `nccrypt:deleted`. Ten random user files, decrypted from R2, match the workstation's by SHA-256.
- [ ] **Step 3:** Remove the drill's cluster, its volume, Secret, bucket and key.
- [ ] **Step 4:** Move anything still useful from this folder into `docs/apps.md`, and delete `docs/nextcloud-s3/`.
