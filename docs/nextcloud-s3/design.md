# Nextcloud on S3 and PostgreSQL: design

Approved by the owner on 2026-12-24. Steps and status are in [plan.md](plan.md).

## Why

Nextcloud use is about to grow a lot, to the low hundreds of GB. Files and a SQLite database share one
100Gi volume today. Moving now is cheap: about 8.6 GB of live files, no shares, one active user.

## Goals

- File contents in a Garage bucket on `nas`, metadata in a CloudNativePG cluster.
- Every live file back in place with identical content.
- An encrypted nightly offsite copy that can be restored together with the database, proven by a drill.

## Non-goals

- Keeping versions, trash or sign-ins.
- Public access, new Nextcloud apps, or more replicas.

## What would make this a failure

- A sync client that sees the empty server and deletes its local files.
- A database restored without the objects it refers to.
- Losing the only copy of a file during the switch.

## Approaches

| Approach | For | Against |
| --- | --- | --- |
| **Fresh install on S3 (chosen)** | Documented setup, clean database | Versions, trash and sign-ins are lost |
| Convert in place | Keeps history | `occ db:convert-type` covers the database; no documented way was found to move files into S3 |
| Files on the NAS over NFS | Browsable files, simple backups | Not S3; depends on the NAS just the same |

## Design

- **Objects:** Garage bucket `nextcloud`, used by Nextcloud alone, path-style, region `us-east-1`.
  Objects are named `urn:oid:<fileid>`; names and folders exist only in the database.
- **Database:** `components/cnpg/pg18`, as Miniflux uses, with nightly base backups and continuous WAL.
- **Database password:** Nextcloud saves it in `config.php` at install, but a recovered CNPG cluster gets a
  new one. A `db.config.php` reads it from the environment, so a recovery does not lock Nextcloud out.
- **Volume:** the existing PVC stays, for the code and `config.php` (which holds the instance's secret and
  salt), and kopiur keeps backing it up. It is emptied, not replaced: a new PVC would be filled from the
  old install's snapshot.
- **Offsite:** `offsite-sync` copies the bucket to R2 after the `cnpg` bucket, through rclone `crypt`
  because the objects are personal files. Deleted objects move to `deleted/<date>/` for 30 days. The bucket
  is therefore never older than the database copy, and objects deleted since then can still be found.
- **Availability:** while the NAS or Garage is down, files cannot be opened.

## Credentials

Each has one consumer.

| Name at the issuer | Issuer | OpenBao path (`kv/`) | Used by |
| --- | --- | --- | --- |
| `nextcloud` | Garage on `nas` | `cluster/garage-s3-nextcloud` | Nextcloud, read and write |
| `offsite-sync-nextcloud` | Garage on `nas` | `cluster/garage-s3-offsite-sync-nextcloud` | `offsite-sync`, read-only |
| `home-ops-nextcloud-backups` | Cloudflare R2 | `cluster/cloudflare-r2-nextcloud` | `offsite-sync`, that bucket only |
| none (random values) | generated | `cluster/rclone-crypt-nextcloud` | `offsite-sync`, encryption |

The R2 copy cannot be read without `rclone-crypt-nextcloud`. It is covered by OpenBao's own offsite backup.
