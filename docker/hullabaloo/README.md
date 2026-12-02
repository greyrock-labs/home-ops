# hullabaloo

RackNerd VPS (Dallas, Ubuntu 24.04, 192.3.55.67) that runs Fluxer for `chat.bonksquad.com`.
It is independent of home: nothing here goes through the public-edge tunnel.

| Stack         | Purpose                                                                                       |
| ------------- | --------------------------------------------------------------------------------------------- |
| `01-crowdsec` | Agent only; sshd (journald) and Caddy access logs to the cluster LAPI as machine `hullabaloo` |
| `02-caddy`    | TLS for `chat.bonksquad.com` → `fluxer:8080` and `hullabaloo-doco-cd.greyrock.io` → `doco-cd` |
| `03-fluxer`   | Fluxer in proxy mode; voice on 7881/tcp and 7882/udp straight to the host                     |

Networks, created by Ansible:

- `edge`: Caddy and doco-cd.
- `fluxer` (`192.168.250.0/29`): Caddy and Fluxer only. `FLUXER_EDGE_TRUSTED_PROXIES` is this
  subnet, so nothing else can spoof a visitor address.

Fluxer keeps its database, uploads and keys in the `fluxer-data` volume. Email goes through Cloudflare Email Sending as
`noreply@bonksquad.com`, with its own token (`Docker/Cloudflare - Email - Fluxer`).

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
is described in `docs/network/public-edge.md`. Uptime is checked by the cluster Gatus
(`chat.bonksquad.com`, group `external`), which alerts through `GatusEndpointDown`.

## Backups

Fluxer's own backups are unencrypted and land in its volume, so both are off
(`FLUXER_BACKUP_SCHEDULE=off`, `FLUXER_BACKUP_ON_UPGRADE=false`). Instead the
`fluxer-backup` systemd timer (Ansible tag `backup`) runs at 09:00 UTC and streams
`fluxerd backup --out -` through `age` to the R2 bucket `bonk-squad-fluxer`, so no
unencrypted copy is written on the box. Each object is a full backup (database, uploads,
search index, keys). R2 deletes objects after 30 days.

After each upload the job pushes `success=true` to the cluster Gatus external endpoint
`fluxer backup` (group `external`), and `success=false` if any step fails. A failure, or no
push for 25 hours, fires `GatusEndpointDown`. The token is `Kubernetes/Gatus - Fluxer Backup
Heartbeat` (`token`), read by Gatus through `gatus-secret` and by Ansible for the box.

| 1Password (`Docker` vault)         | Holds                                                                             |
| ---------------------------------- | --------------------------------------------------------------------------------- |
| `Cloudflare - R2 - Fluxer Backups` | R2 endpoint and token (Object Read & Write on the bucket, limited to 192.3.55.67) |
| `Fluxer Backups - age`             | age private key (`password`) and `public_key`; only the public key is on the box  |

Run a backup by hand, for example before merging a Fluxer upgrade:

```sh
sudo systemctl start fluxer-backup.service
journalctl -u fluxer-backup.service -n 5
```

Restore (not yet tested; the backup must come from the same Fluxer release or an earlier
one). Decrypt it, then stream it into the stopped container's volume:

```sh
sudo docker stop fluxer
age -d -i <private key file> fluxer-<timestamp>.tar.zst.age | sudo docker run --rm -i -v fluxer-data:/var/lib/fluxer "$(sudo docker inspect -f '{{.Config.Image}}' fluxer)" restore -
sudo docker start fluxer
```

## First Fluxer setup

```sh
sudo docker exec fluxer fluxerd setup-token
```

Then open `https://chat.bonksquad.com`. The sign-in choice (username or email) made there can't
be changed later.
