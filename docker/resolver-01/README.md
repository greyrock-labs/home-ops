# resolver-01

RackNerd VPS (New York) that is an upstream DNS resolver for home Technitium, reached over the
WireGuard tunnel `wg-home`. See [Upstream DNS](../../docs/network/upstream-dns.md).

## Stacks

Deployed by doco-cd from this directory (see [How things operate](../../docs/operations.md#docker-hosts-dockerhost)).

| Stack                 | What it does                                                                                                                               |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| `01-crowdsec`         | CrowdSec agent. Reads sshd from the host journal, runs `custom/gafam-asn`, and sends alerts to the cluster's CrowdSec local API.            |
| `02-technitium`       | Technitium, host network. DNS on the tunnel address only, console on 127.0.0.1:5380. Recursion only for dns-01, dns-02 and kerfuffle.     |
| `03-traefik`          | Traefik, host network, tunnel address 443 only, `*.greyrock.io` from Google Trust Services. Serves `resolver-01.greyrock.io` and `status-resolver-01.greyrock.io`. |
| `04-gatus`            | Gatus: Alertmanager's Watchdog heartbeat over the tunnel, and whether dns-01 and dns-02 resolve outside names, with Pushover alerts. See [Alerting](../../docs/monitoring/alerting.md#resolver-01-and-resolver-02-gatus). |
| `05-dexd`             | Creates this host's `greyrock.io` service records in dns-01's Technitium from Traefik's labels.                                           |
| `06-crowdsec-bouncer` | CrowdSec firewall bouncer. Drops addresses the cluster's LAPI bans, in iptables on the host.                                               |
| `07-exporters`        | node-exporter on the tunnel address, scraped by Prometheus over the tunnel.                                                               |

## Host configuration

resolver-01 runs Fedora IoT. `ansible/dns-upstream/playbook.yaml` configures everything outside
the stacks, by tag: users, network, packages (layered packages and automatic updates), the
firewall, SSH, the `wg-home` tunnel, Docker, doco-cd, Technitium's settings and `geo-block`
(country blocklists). The reinstall, the checks and the design are in
[its README](../../ansible/dns-upstream/README.md).

```sh
ansible-playbook -i ansible/dns-upstream/inventory.yaml ansible/dns-upstream/playbook.yaml --limit resolver-01
```

Add `--tags <tag>` to apply one part, for example `--tags technitium`.
