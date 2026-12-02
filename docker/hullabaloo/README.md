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

Fluxer keeps its database, uploads, keys and its own daily backups in the `fluxer-data` volume.
Those backups stay on the box. Email goes through Cloudflare Email Sending as
`noreply@bonksquad.com`, with its own token (`Docker/Cloudflare - Email - Fluxer`).

## Bootstrap

The image ships root only. The first run creates `todd`, then disables root and password
logins:

```sh
cd ansible/hullabaloo
OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES mise exec -- ansible-playbook -i hullabaloo.greyrock.io, playbook.yaml -e bootstrap_user=root
```

Later runs connect as `todd`. CrowdSec registration (bouncer key and machine) is described in
`docs/network/public-edge.md`.

## First Fluxer setup

```sh
docker exec fluxer fluxerd setup-token
```

Then open `https://chat.bonksquad.com`. The sign-in choice (username or email) made there can't
be changed later.
