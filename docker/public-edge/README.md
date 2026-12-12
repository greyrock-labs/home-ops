# public-edge

RackNerd VPS that is the public edge for `*.greyrock.io` and `*.cadshosting.com`. Public names
resolve here; traffic is passed through a WireGuard tunnel to `office-gw` and on to
`envoy-external` in the cluster. The full path, ports and failure modes are in
[Public edge](../../docs/network/public-edge.md).

## Stacks

Deployed by doco-cd from this directory (see [How things operate](../../docs/operations.md#docker-hosts-dockerhost)).

| Stack                 | What it does                                                                                                                                         |
| --------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| `01-crowdsec`         | CrowdSec agent. Reads sshd and the firewall from the host journal, and sends alerts to the cluster's CrowdSec local API, which holds every decision. |
| `02-crowdsec-bouncer` | CrowdSec firewall bouncer. Drops addresses the cluster's LAPI bans, in iptables on the host.                                                         |
| `03-caddy-l4`         | Layer-4 Caddy: passes public HTTPS and HTTP through to the tunnel, and answers a few names itself.                                                   |
| `04-gatus`            | Gatus checks of home from outside, with Pushover alerts. See [Alerting](../../docs/monitoring/alerting.md#public-edge-gatus).                        |
| `05-exporters`        | node-exporter on the tunnel address, scraped by Prometheus over the tunnel.                                                                          |

## Host configuration

public-edge runs Fedora IoT. `ansible/public-edge/playbook.yaml` configures everything outside
the stacks, by tag: users, network, packages (layered packages and automatic updates), the
firewall, SSH, Docker, doco-cd, the `public-edge` WireGuard tunnel and route, and `geo-block`
(country blocklists). The reinstall, the checks and the design are in
[its README](../../ansible/public-edge/README.md).

```sh
ansible-playbook -i public-edge.vps.greyrock.io, ansible/public-edge/playbook.yaml
```

Add `--tags <tag>` to apply one part, for example `--tags public-edge`.
