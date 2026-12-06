# hullabaloo

RackNerd VPS (Dallas, Ubuntu 24.04, 192.3.55.67) that runs Fluxer for `fluxer.cadshosting.com`.
It is independent of home: nothing here goes through the public-edge tunnel.

| Stack         | Purpose                                                                                       |
| ------------- | --------------------------------------------------------------------------------------------- |
| `01-crowdsec` | Agent only; sshd (journald) and Caddy access logs to the cluster LAPI as machine `hullabaloo` |
| `02-caddy`    | TLS for `fluxer.cadshosting.com` → `fluxer:8080` (plus static `/terms`, `/privacy`, `/guidelines` from `site/`) and `hullabaloo-doco-cd.greyrock.io` → `doco-cd` |
| `03-fluxer`   | Fluxer in proxy mode; voice on 7881/tcp and 7882/udp straight to the host                     |

Networks, created by Ansible:

- `edge`: Caddy and doco-cd.
- `fluxer` (`192.168.250.0/29`): Caddy and Fluxer only. `FLUXER_EDGE_TRUSTED_PROXIES` is this
  subnet, so nothing else can spoof a visitor address.

Fluxer keeps its database, uploads and keys in the `fluxer-data` volume. Email goes through Cloudflare Email Sending as
`noreply@cadshosting.com`, with its own token (`Docker/Cloudflare - Email - Fluxer`).

## Bootstrap

The image ships root only. Before the first run, log in as root with the password and create
`todd` with passwordless sudo:

```sh
adduser --gecos "" todd
usermod -aG sudo todd
echo 'todd ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/todd
chmod 440 /etc/sudoers.d/todd
```

Then, from the Mac and the repo root:

```sh
ssh-copy-id todd@hullabaloo.greyrock.io
ansible-playbook -i hullabaloo.greyrock.io, ansible/hullabaloo/playbook.yaml
```

The playbook disables root and password logins. CrowdSec registration (bouncer key and machine)
is described in `docs/network/public-edge.md`. Uptime is checked by `gatus-cadshosting`
(https://status.cadshosting.com; `fluxer.cadshosting.com` for `/_health` and
`fluxer.cadshosting.com api` for `/api/v1/_health`, group `external`), which alerts through
Pushover itself; see `docs/monitoring/alerting.md`.

## Backups

Fluxer makes its own backups into the `backups` folder of `fluxer-data`: daily at 09:00 UTC
(`FLUXER_BACKUP_SCHEDULE=daily`, `FLUXER_BACKUP_HOUR=9`), before each upgrade
(`FLUXER_BACKUP_ON_UPGRADE=true`; database, passwords and keys only) and on demand. Fluxer
stops for a few seconds while it copies volumes, so `/_health` can blip during a backup.

Those archives are unencrypted, so the `fluxer-backup-sweep` path unit (Ansible tag `backup`)
watches the folder. Fluxer writes `<name>.tar.zst.partial` and renames it when it is
complete; the sweep then encrypts it with `age`, uploads it to the R2 bucket
`bonk-squad-fluxer` as `<name>.tar.zst.age`, and deletes the local file. It ignores
`.partial` files and dot files (restore staging). An hourly timer retries anything the
watcher missed. R2 deletes objects after 30 days.

After each upload the sweep pushes `success=true` to the cadshosting Gatus external endpoint
`fluxer backup` (group `external`), and `success=false` if any step fails. A failure, or no
push for 25 hours, sends a Pushover alert. The token is `Kubernetes/Gatus - Fluxer Backup
Heartbeat` (`token`), read by Gatus through `gatus-cadshosting-secret` and by Ansible for the box.

| 1Password (`Docker` vault)         | Holds                                                                             |
| ---------------------------------- | --------------------------------------------------------------------------------- |
| `Cloudflare - R2 - Fluxer Backups` | R2 endpoint and token (Object Read & Write on the bucket, limited to 192.3.55.67) |
| `Fluxer Backups - age`             | age private key (`password`) and `public_key`; only the public key is on the box  |

Run a backup by hand:

```sh
sudo docker exec fluxer fluxerd backup
journalctl -u fluxer-backup-sweep.service -n 5
```

### Restore

Tested on 2026-12-02 (check, then a full restore into a throwaway volume that started
healthy). A backup must come from the same Fluxer release or an earlier one. The private key
stays on the Mac: the archive is pulled through the box, decrypted locally, and streamed back.
Pick the object from `sudo rclone --config /etc/fluxer-backup/rclone.conf lsl r2:bonk-squad-fluxer/`.

Check a backup without changing anything:

```fish
ssh todd@hullabaloo.greyrock.io 'sudo rclone --config /etc/fluxer-backup/rclone.conf cat r2:bonk-squad-fluxer/<object>' | mise exec age@1.1.1 -- age -d -i (op read "op://Docker/Fluxer Backups - age/password" | psub) | ssh todd@hullabaloo.greyrock.io 'sudo docker exec -i fluxer fluxerd restore --check -'
```

Restore it. This replaces everything in `fluxer-data`, so stop Fluxer first
(`sudo docker stop fluxer`), then:

```fish
ssh todd@hullabaloo.greyrock.io 'sudo rclone --config /etc/fluxer-backup/rclone.conf cat r2:bonk-squad-fluxer/<object>' | mise exec age@1.1.1 -- age -d -i (op read "op://Docker/Fluxer Backups - age/password" | psub) | ssh todd@hullabaloo.greyrock.io 'sudo docker run --rm -i -v fluxer-data:/var/lib/fluxer -e FLUXER_DOMAIN=fluxer.cadshosting.com -e FLUXER_INSTALL_METHOD=compose $(sudo docker inspect -f "{{.Config.Image}}" fluxer) restore -'
```

Then `sudo docker start fluxer`. The restore stages the decrypted archive in the volume's
`backups` folder under a dot name, which the sweep skips; delete it afterwards so no
unencrypted copy stays on the box:

```sh
sudo find /var/lib/docker/volumes/fluxer-data/_data/backups -type f -delete
```

## First Fluxer setup

```sh
sudo docker exec fluxer fluxerd setup-token
```

Then open `https://fluxer.cadshosting.com`. The sign-in choice (username or email) made there can't
be changed later.
