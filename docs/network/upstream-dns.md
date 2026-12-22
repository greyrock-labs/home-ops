# Upstream DNS (resolver-01, resolver-02)

Home Technitium (dns-01 10.1.20.23, dns-02 10.1.20.25) resolves nothing on the internet
itself. Every name it does not hold or have cached goes to two RackNerd VPSs over WireGuard,
both at once, and the first answer wins; Quad9 and Cloudflare are used only when both fail. The VPS resolvers recurse from the root with DNSSEC
validation and QNAME minimization, without EDNS Client Subnet, query logs or blocking.
Filtering stays at home.

```
client ─► dns-01 / dns-02 Technitium (cache, blocking, internal zones)
            │  root forwarder zone: 10.254.53.2, 10.254.53.6 (UDP, together, serve stale)
            │  only if both fail: Quad9 (DoQ), Cloudflare (DoT)
            ▼
office-gw wg-resolver-01 :51831 10.254.53.1/30 ◄══ WireGuard ══ resolver-01  10.254.53.2  (New York)
office-gw wg-resolver-02 :51832 10.254.53.5/30 ◄══ WireGuard ══ resolver-02 10.254.53.6  (Chicago)
                                                       Technitium, recursive
```

| Host    | Public IP      | Tunnel IP   | Router side            |
| ------- | -------------- | ----------- | ---------------------- |
| resolver-01  | 192.210.150.84 | 10.254.53.2 | `wg-resolver-01` 10.254.53.1 |
| resolver-02 | 64.188.8.13    | 10.254.53.6 | `wg-resolver-02` 10.254.53.5 |

Both are 2 GB / 2 vCPU, each in a different data center. resolver-01 runs Fedora IoT with the setup
below (`ansible/dns-upstream/`, `docker/resolver-01/`); resolver-02 runs NixOS with the same services
(Caddy in place of Traefik), configured in [nix-config](https://git.greyrock.io/greyrock-labs/nix-config/src/branch/main/docs/servers/README.md) (`nixos/hosts/resolver-02/`,
`nixos/modules/resolver.nix`) and deployed by comin.
`resolver-01.vps.greyrock.io` and `resolver-02.vps.greyrock.io` are DNS-only A records in the
`dns-upstream` DNSEndpoint (`kubernetes/apps/network/external-dns/cloudflare/`). The VPSs
resolve their own names through Quad9, not home DNS.

## Home Technitium

Set once on dns-01 (`/api/settings/set`); the cluster copies it to dns-02:

- `forwarders=10.254.53.2,10.254.53.6`, `forwarderProtocol=Udp`
- `concurrentForwarding=true`, `forwarderConcurrency=2`: both get every query
- `serveStale=true` (3 days): cached names keep answering when both tunnels are down

Every name outside home's own zones goes through a Conditional Forwarder zone for the root
(`.`, in the cluster catalog, so dns-02 holds it too). Its FWD records, all with DNSSEC
validation:

| Priority | Forwarder | Protocol |
| -------- | --------- | -------- |
| 0 | `10.254.53.2` (resolver-01), `10.254.53.6` (resolver-02) | UDP, asked together |
| 1 | `dns.quad9.net (9.9.9.9):853` | QUIC (DoQ) |
| 1 | `cloudflare-dns.com (1.1.1.1):853` | TLS (DoT) |

Technitium asks priority 0 first and moves to priority 1 only when that group gives no usable
answer: a timeout, or any code other than NOERROR, NXDOMAIN or YXDOMAIN (so a name the
resolvers SERVFAIL also goes to Quad9 and Cloudflare). With both tunnels down the backups
answer once the resolvers time out (`forwarderTimeout` 2000 ms × 3 retries), so the first
lookup of an uncached name gets SERVFAIL after the 2 s client timeout and its retry answers.
Checked 2026-12-07: with the resolvers up, the router saw no traffic from dns-01 to port 853.

The global forwarders above still apply to the `greyrock.io` Forwarder zone (`this-server`),
which has no backups.

Rollback: delete the `.` zone on dns-01; the global forwarders take over again.

## Tunnels

Each VPS starts its tunnel, as public-edge does: its endpoint is `home-wan.greyrock.io` (the
router's MikroTik cloud name, so it follows a WAN address change) on 51831 (resolver-01) or
51832 (resolver-02), with a 25 s keepalive. The router's peers have no endpoint, and the input
rules `wireguard upstream dns: resolver-01/resolver-02` accept UDP 51831 from 192.210.150.84
and 51832 from 64.188.8.13 on `WAN`, nothing else. The VPSs open no port. Keys are in OpenBao `kv/ansible/<host>/wireguard-mikrotik`, which the playbook reads.

On the router (see [router-baseline.md](router-baseline.md#firewall)), new connections from
the tunnels are dropped (`upstream dns: drop new from wg-resolver-01/wg-resolver-02`). Above that,
one rule lets resolver-01 reach dns-01's Technitium API (10.1.20.23 tcp/443; it was for dexd, which no
longer runs there; resolver-02's was removed with its move to NixOS), each may reach the NAS OpenBao (10.1.25.21
tcp/443, for the OpenBao Agent: doco-cd's on Fedora, the host's own on NixOS) and
envoy-internal (10.1.25.42 tcp/443, for the Nix binary cache `niks3.greyrock.io`, which the
NixOS hosts that replace these route; the Fedora hosts do not),
and `dns to dns servers` lets them query dns-01 and dns-02 on 53 (Gatus's public-name checks).
Replies to home's queries, and to Prometheus's scrapes and Alertmanager's heartbeat pushes, pass
as established.

On each VPS (`ansible/dns-upstream/`):

- `wg-home` (`/etc/wireguard/wg-home.conf`), dialling `home-wan.greyrock.io`, MTU 1420. `AllowedIPs` are
  the router side, dns-01, dns-02, kerfuffle (10.1.20.10, the blackbox probe source and
  Prometheus), the NAS OpenBao (10.1.25.21, `wg_openbao_address`; doco-cd resolves
  `bao.greyrock.io` to it through `extra_hosts`, since the record is only in the internal zone)
  and Internal (10.1.10.0/24, for the consoles).
- firewalld: public SSH (22/tcp) only. In the `wg-home` zone: 53 udp/tcp from dns-01, dns-02
  and kerfuffle; 443/tcp from Internal and from kerfuffle (Alertmanager's Watchdog heartbeat to
  Gatus); 9100/tcp (node-exporter) from kerfuffle.
- Docker starts after `wg-quick@wg-home` (a drop-in), so the stacks can bind the tunnel address.
- CrowdSec agent and firewall bouncer containers report to the cluster LAPI; countries are
  geo-blocked as on public-edge.

resolver-01's stacks are listed in [its README](../../docker/resolver-01/README.md). Technitium's environment applies on first
start only; the settings it has no variable for are applied through its API by the Ansible
`technitium` tag. Admin passwords: OpenBao
`kv/hosts/<host>/technitium`, which the tag reads. resolver-01 reboots into its staged OS update on Sundays at about 03:00; resolver-02, on NixOS, never
reboots by itself (comin switches without a reboot), so home never loses both at once.
The reinstall is in [ansible/dns-upstream/README.md](../../ansible/dns-upstream/README.md).

The console and Gatus names (`resolver-01.greyrock.io`, `status-resolver-01.greyrock.io` and the same for
resolver-02) point at each tunnel address in dns-01's Technitium, from the `resolvers` DNSEndpoint
(`kubernetes/apps/network/external-dns/technitium/`, label `dns-scope: internal`, so not in Cloudflare). The consoles
and Gatus pages are reachable from Internal only, through the tunnel:
`https://resolver-01.greyrock.io`, `https://status-resolver-01.greyrock.io`,
and the same for resolver-02. Nothing answers on the public IPs except SSH and WireGuard.

## Checks

```sh
# home → upstream
dig @10.1.20.23 example.org            # resolves
dig @10.1.20.23 dnssec-failed.org      # SERVFAIL (validation)
# each VPS from kerfuffle's address or dns-01
dig @10.254.53.2 cloudflare.com +dnssec   # ad flag
# from outside (public-edge): no answer on 53/udp, 53/tcp, 853/tcp
dig @192.210.150.84 example.org
```

Monitoring is in [alerting.md](../monitoring/alerting.md): blackbox probes and rules in the
cluster, the Watchdog heartbeat and public-name checks in Gatus on resolver-01 and resolver-02,
and open-resolver checks from public-edge.
