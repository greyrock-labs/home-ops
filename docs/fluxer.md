# Fluxer

Fluxer for `fluxer.cadshosting.com` runs on `fluxer`, a RackNerd VPS (Dallas, `192.3.55.67`), independent of home:
public traffic goes straight to the VPS. The host runs NixOS, configured in
[nix-config](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/README.md)
(`nixos/hosts/fluxer/`, `nixos/modules/fluxer/`, `wg-home.nix`, `crowdsec.nix`, `geo-block.nix`) and deployed by comin.
Its reinstall is that repository's runbook ("Install (step 30)").

- **Fluxer** is the all-in-one image `ghcr.io/fluxerapp/fluxer` in podman (`podman-fluxer.service`) on the host's
  network, with its database, uploads and keys in `/var/lib/fluxer` (owner 65532). nix-config pins the image and holds
  its updates back for the owner.
- **Caddy** (`services.caddy`) ends TLS and proxies to Fluxer on `127.0.0.1:8080`. It also serves `/terms`, `/privacy`
  and `/guidelines` from nix-config `nixos/modules/fluxer/site/`. Voice goes straight to the host on 7881/tcp and
  7882/udp.
- **Email** goes through SMTP2GO as `noreply@cadshosting.com`, with its own SMTP user `cadshosting-fluxer` (issued and
  revoked in SMTP2GO, Sending > SMTP Users; password in nix-config `secrets/fluxer/smtp2go.yaml`, `password`).
- **The tunnel** `wg-home` (`10.254.46.2/32`) to office-gw carries only Prometheus's scrapes (node-exporter on 9100,
  comin on 4243) and comin's downloads from niks3, the Nix binary cache, on envoy-internal.
  Its private key is OpenBao `kv/ansible/fluxer/wireguard-mikrotik`; nix-config's install places it on the host.
- **Checks:** `gatus-cadshosting` (<https://status.cadshosting.com>) watches `/_health`, `/api/v1/_health` and the
  backup heartbeat, and alerts through Pushover itself; see
  [alerting](monitoring/alerting.md#gatus-cadshosting-fluxer). CrowdSec is described in
  [Public edge](network/public-edge.md#fluxer).

## Backups

Fluxer makes its own backups into `/var/lib/fluxer/backups`: daily at 09:00 UTC (`FLUXER_BACKUP_SCHEDULE=daily`,
`FLUXER_BACKUP_HOUR=9`), before each upgrade (`FLUXER_BACKUP_ON_UPGRADE=true`; database, passwords and keys only) and on
demand. Fluxer stops for a few seconds while it copies volumes, so `/_health` can blip during a backup.

Those archives are unencrypted, so the `fluxer-backup-sweep` path unit watches the folder. Fluxer writes
`<name>.tar.zst.partial` and renames it when it is complete; the sweep then encrypts it with `age`, uploads it to the B2
bucket `bonk-squad-fluxer` as `<name>.tar.zst.age`, and deletes the local file. It ignores `.partial` files and dot
files (restore staging). An hourly timer retries anything the watcher missed. B2 keeps them for
[30 days](backups/README.md#lifecycle-rules-and-keys).

After each upload the sweep pushes `success=true` to the cadshosting Gatus external endpoint `fluxer backup` (group
`external`), and `success=false` if any step fails. A failure, or no push for 25 hours, sends a Pushover alert.

| Stored at                                 | Holds                                                                                   |
| ----------------------------------------- | --------------------------------------------------------------------------------------- |
| nix-config `secrets/fluxer/backblaze-b2-backups.yaml` | B2 endpoint, region and key (only this bucket, without `deleteFiles`)                   |
| nix-config `secrets/fluxer/gatus-fluxer-backup-heartbeat.yaml` | the heartbeat's `token`, read by the sweep; Gatus (`gatus-cadshosting-secret`) has it from `op://Kubernetes/gatus-fluxer-backup-heartbeat`   |
| OpenBao `kv/workstation/fluxer-backups-age` | the age private key (`password`); only the public key is on the host                    |

On the host the first two are `/run/secrets/rendered/fluxer-backup-rclone` and
`/run/secrets/rendered/fluxer-backup-heartbeat`.

Run a backup by hand, on the host:

```sh
sudo podman exec fluxer fluxerd backup
journalctl -u fluxer-backup-sweep -n 5
```

### Restore

A backup must come from the same Fluxer release or an earlier one. The private key stays on the workstation: the
archive is pulled through the host, decrypted locally, and streamed back. The key comes from OpenBao, so run these with
your OpenBao login (or an agent's, `BAO_TOKEN` set). rclone is not on the host's `PATH`; `RCLONE` finds the sweep's:

```fish
set RCLONE 'sudo $(grep -oE "/nix/store/[^:\"]+-rclone-[^:\"]+/bin" $(systemctl show -p ExecStart --value fluxer-backup-sweep | grep -oE "/nix/store/[^ ;]+/bin/fluxer-backup-sweep" | head -1) | head -1)/rclone --config /run/secrets/rendered/fluxer-backup-rclone'
ssh fluxer.vps.greyrock.io "$RCLONE lsl b2:bonk-squad-fluxer/"
```

Check a backup without changing anything:

```fish
set OBJECT <object>
ssh fluxer.vps.greyrock.io "$RCLONE cat b2:bonk-squad-fluxer/$OBJECT" | mise exec age -- age -d -i (env BAO_ADDR=https://bao.greyrock.io:443 mise x -- bao kv get -mount=kv -field=password workstation/fluxer-backups-age | psub) | ssh fluxer.vps.greyrock.io 'sudo podman exec -i fluxer fluxerd restore --check -'
```

Restore it. This replaces everything in `/var/lib/fluxer`, so Fluxer is stopped first. Stopping it removes the container,
so its image is read before:

```fish
set IMAGE (ssh fluxer.vps.greyrock.io 'sudo podman inspect -f "{{.ImageName}}" fluxer')
ssh fluxer.vps.greyrock.io 'sudo systemctl stop podman-fluxer'
ssh fluxer.vps.greyrock.io "$RCLONE cat b2:bonk-squad-fluxer/$OBJECT" | mise exec age -- age -d -i (env BAO_ADDR=https://bao.greyrock.io:443 mise x -- bao kv get -mount=kv -field=password workstation/fluxer-backups-age | psub) | ssh fluxer.vps.greyrock.io "sudo podman run --rm -i -v /var/lib/fluxer:/var/lib/fluxer -e FLUXER_DOMAIN=fluxer.cadshosting.com -e FLUXER_INSTALL_METHOD=compose $IMAGE restore -"
ssh fluxer.vps.greyrock.io 'sudo systemctl start podman-fluxer'
```

The restore stages the decrypted archive in the `backups` folder under a dot name, which the sweep skips; delete it
afterwards so no unencrypted copy stays on the host:

```sh
sudo find /var/lib/fluxer/backups -type f -delete
```

## Certificate

Caddy's certificate for `fluxer.cadshosting.com` comes from Google Trust Services with an EAB key in
nix-config `secrets/fluxer/google-trust-services-eab.yaml` (`kid`, `hmac`), and the ACME account's e-mail in
`public-edge-acme.yaml` beside it (`username`). A key binds to the first ACME account registered with it, and the account
lives in Caddy's data directory (`/var/lib/caddy/.local/share/caddy`), so a reinstall that does not carry that directory
over needs a new key first. In fish, in a nix-config checkout, and by pull request:

```fish
set -l f secrets/fluxer/google-trust-services-eab.yaml; set -l j (gcloud publicca external-account-keys create --project grey-rock-labs --format=json 2>/dev/null | jq -e 'if .keyId and .b64MacKey then {kid: .keyId, hmac: .b64MacKey} else error("no key") end' | string collect); and string length -q -- $j; and echo $j | nix shell nixpkgs#sops -c sops encrypt --filename-override $f --output $f /dev/stdin; set -e j
```

The command writes the file only when `gcloud` succeeded and both values are present. gcloud also prints the new
key on stderr; `2>/dev/null` keeps it off the terminal.

## First Fluxer setup

Only for an empty `/var/lib/fluxer`, on the host:

```sh
sudo podman exec fluxer fluxerd setup-token
```

Then open `https://fluxer.cadshosting.com`. The sign-in choice (username or email) made there can't be changed later.
