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

Both are 2 GB / 2 vCPU, each in a different data center. resolver-01 runs NixOS from
`greyrock-labs/nix-config` ([Upstream DNS](https://git.greyrock.io/greyrock-labs/nix-config/src/branch/main/docs/upstream-dns.md),
[resolver-01](https://git.greyrock.io/greyrock-labs/nix-config/src/branch/main/hosts/resolver-01/README.md)); resolver-02 runs Debian 13 with the setup
below until its own reinstall. `resolver-01.vps.greyrock.io`
and `resolver-02.vps.greyrock.io` are DNS-only A records in the `dns-upstream` DNSEndpoint
(`kubernetes/apps/network/external-dns/cloudflare/`). resolver-02 resolves its own names
through its provider (8.8.8.8), not home DNS; resolver-01 through its own Technitium, with
`internal.greyrock.io` forwarded to dns-01 and dns-02 over the tunnel.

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
and 51832 from 64.188.8.13 on `WAN`, nothing else. The VPSs open no port. Keys are in 1Password `Infrastructure/<Host> - Wireguard - MikroTik` (resolver-01's private key also in
`NixOS/WireGuard - resolver-01`, for opnix).

On the router (see [router-baseline.md](router-baseline.md#firewall)), new connections from
the tunnels are dropped (`upstream dns: drop new from wg-resolver-01/wg-resolver-02`). Above that,
one rule lets resolver-02 reach dns-01's Technitium API (10.1.20.33 tcp/443, dns-01's Caddy, for dexd),
one lets resolver-01 reach attic on `builder` (10.1.20.27 tcp/8080), `ntp` lets resolver-01 reach
time1-time4, and
`dns to dns servers` lets them query dns-01 and dns-02 on 53 (for Gatus). Replies to home's
queries pass as established.

On resolver-02 (`ansible/dns-upstream/`; resolver-01 has the same in its NixOS configuration,
with `builder` and time1-time4 in `AllowedIPs` instead of dns-01's Caddy, and its Caddy on
`10.254.53.129`, routed by office-gw over `wg-resolver-01`):

- `wg-home` (`/etc/wireguard/wg-home.conf`), dialling `home-wan.greyrock.io`, MTU 1420. `AllowedIPs` are
  the router side, dns-01, dns-02, kerfuffle (10.1.20.10, the blackbox probe source),
  dns-01's Caddy (10.1.20.33, the Technitium API for dexd) and Internal (10.1.10.0/24, for the
  consoles).
- ufw: public 22/tcp only. On `wg-home`: 53 udp/tcp from dns-01, dns-02 and
  kerfuffle; 443/tcp from Internal.
- Docker starts after `wg-quick@wg-home` (a drop-in), so the stacks can bind the tunnel address.
- CrowdSec agent and firewall bouncer report to the cluster LAPI; countries are geo-blocked
  as on fluxer.

## Stacks (`docker/resolver-02`)

doco-cd polls hourly, like the other hosts.

| Stack           | Purpose |
| --------------- | ------- |
| `01-crowdsec`   | Agent only (sshd from the journal, iptables) |
| `02-technitium` | Host network. DNS on the tunnel IP only, console on 127.0.0.1:5380. Recursion only for dns-01, dns-02 and kerfuffle |
| `03-traefik`    | Host network, tunnel IP:443 only, `*.greyrock.io` via Cloudflare DNS-01. Routes `<host>.greyrock.io` (Technitium) and `status-<host>.greyrock.io` (Gatus) |
| `04-gatus`      | Watches home DNS over the tunnel; see [alerting.md](../monitoring/alerting.md#resolver-01-and-resolver-02-gatus) |
| `05-dexd`       | Creates this host's `greyrock.io` service records (home Technitium only) from the Traefik labels |

Technitium's environment applies on first start only. The settings it has no variable for
(listen address, console address, recursion ACL, DNSSEC, QNAME minimization, ECS, logging,
blocking, DoH/DoT/DoQ off, a 100,000-entry cache) are applied through its API by the Ansible
`technitium` tag; run it again after rebuilding a VPS. Admin password:
`Docker/Technitium - resolver-02`.

The consoles and Gatus pages are reachable from Internal only, through the tunnel:
`https://resolver-01.greyrock.io`, `https://status-resolver-01.greyrock.io`,
and the same for resolver-02. Nothing answers on the public IPs except SSH and WireGuard.

resolver-02 rebuilds from the repo: the Ansible playbook, then doco-cd.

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
cluster, Gatus on resolver-01 and resolver-02, and open-resolver checks from public-edge.
