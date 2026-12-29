# unleashed-backup

A daily CronJob (02:30) that saves the Ruckus Unleashed controller's own backup file, the one the
web interface's backup page downloads and can restore. Unimus does not back up Unleashed well.

## What it does

1. Logs in to `unleashed.internal.greyrock.io` once (repeated failures lock the account) and
   downloads `/admin/_savebackup.jsp`.
2. Decrypts the file in memory and checks that it holds `etc/airespider/system.xml`. A web page, a
   truncated file or an unknown format fails the job and is not kept.
3. Stores the file exactly as downloaded as `unleashed-<date>.bak` on the volume `unleashed-backup`.
4. Prunes, only after a good backup.

It runs before `wifi-cert-updater-ruckus` (03:00), which can reboot the controller.

## Retention

The newest 30 daily files, plus the oldest file of each of the newest 12 months
(`KEEP_DAILY`, `KEEP_MONTHLY`): at most 42 files. kopiur snapshots the volume to the NAS every
hour and mirrors it to B2 nightly, encrypted ([backups](../../../../docs/backups/README.md)), so every kept
file is also there.

The files hold the Wi-Fi passphrases and are only weakly protected by Ruckus's format (anyone can
decrypt them), so treat a copy like a password.

## Restoring

Open the `unleashed-backup` snapshot in Kopia at `https://kopiur.greyrock.io`, download the wanted
`.bak`, and restore it on the backup page of the Unleashed web interface. The controller reboots.

## Secret

| Name at the issuer | Issuer | Stored at (OpenBao) | Used by |
| --- | --- | --- | --- |
| `unleashed_backup` | Unleashed, administrator account | `kv/cluster/unleashed-backup#username`, `#password` | this CronJob only |

Unleashed allows no dash in the name. The account needs an administrator role: with the wrong role the
controller refuses the login itself, exactly as it does for a wrong password.

## Alerts

- `KubeJobFailed` (warning, 15m): a run failed. `kubectl -n network logs job/<job>` says why.
- `UnleashedBackupMissing` (`app/prometheusrule.yaml`, warning, 30m): no successful run in 26 hours.

## Checking it

`python3 test_unleashed_backup.py` tests the script offline against a fake controller. A real run:

```sh
kubectl -n network create job --from=cronjob/unleashed-backup unleashed-backup-manual
```
