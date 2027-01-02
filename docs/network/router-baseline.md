# Router baseline

`office-gw`, an RB5009UG+S+, is the only gateway. Every VLAN except 10 and 20 is routed here; `office-crs309` routes
those two in hardware (see [tools/l3/README.md](tools/l3/README.md)). Its management
endpoint is `office-gw.internal.greyrock.io` (10.1.99.1). See
[switch-baseline.md](switch-baseline.md) for the switch side and
[router-cert-updater-mikrotik](../router-cert-updater-mikrotik/design.md) for the `www-ssl`
certificate.

Configs are not stored here. This documents the _decisions_ and the conventions that the
running config cannot explain about itself.
[NetBox](https://netbox.greyrock.io) is the source of truth for addressing and inventory;
`netbox-inbound` keeps its interfaces, VLANs, serial and firmware in step with the router hourly.

## Interfaces and addressing

The trunk to `office-crs309` is `sfp-sfpplus1`, on a VLAN-filtering `bridge`; `ether2`-`ether8`
are VLAN 99 access ports for bench and recovery work. The VLANs each port carries are in
NetBox.

Interface addresses, VLANs and prefixes are in [NetBox](https://netbox.greyrock.io)
(device `office-gw`). `ether1` is the WAN (Spectrum DHCP) and `wg-public-edge` is the
WireGuard tunnel to public-edge; see [public-edge.md](public-edge.md). `wg-resolver-01`
(10.254.53.1/30) and `wg-resolver-02` (10.254.53.5/30) are the tunnels to the upstream DNS
resolvers; see [upstream-dns.md](upstream-dns.md). `wg-fluxer` (10.254.46.1/30, port 51833)
is the tunnel to fluxer, for Prometheus's scrapes of its exporters, its OpenBao Agent's logins to
the NAS's OpenBao and its connections to envoy-internal (niks3); see
[Fluxer](../fluxer.md). None of the four is in an interface list.

### VLAN 1

VLAN 1 is the untagged VLAN on the trunks (RSTP runs on it) and on the AP ports, where a new or
reset AP gets its first address. The router has 10.1.1.1/24 on `bridge` itself, and `relay-vlan1`
sends its DHCP to Kea. `bridge` is in no list but `LOCALSVC`.

It is for joining Unleashed only. `vlan 1: aps to unleashed` accepts new connections to the
`unleashed` address list (10.1.99.15, the master, and 10.1.99.16, reserved for a second one), and
`vlan 1: setup only, no forwarding` right below it drops every other new connection. Both sit below
the DNS and NTP accepts, so those work too. Connections from the LAN into VLAN 1 are not blocked, so a new
AP's own web page can be opened from there; guest, work and cameras cannot reach it.

### Routes

A static route sends 10.255.255.10/32, `office-crs309`'s management loopback, via 10.255.0.2.

### Interface lists

`LAN` holds `vlan4090-transit`, `vlan30-container`, `vlan50-iot` and `vlan99-mgmt`.
Traffic from VLANs 10 and 20 arrives on transit, so it keeps its `LAN` policy. `WAN` is `ether1`. `vlan60-cameras` is `RESTRICTED`, `vlan4000-guest` is
`GUEST` and `vlan4001-work` is `WORK`, all deliberately outside `LAN` - the v4 input chain
and both v6 chains end in a drop for anything not from `LAN`.

`LOCALSVC` covers cameras, guest, work and VLAN 1 so they can still reach the router's DHCP relays
despite being outside `LAN`. Cameras, guest and work come in through
`include=RESTRICTED,GUEST,WORK`, pulled in dynamically; VLAN 1 (`bridge`) is a direct member.

**`/interface list member print` does not show what a list gets from includes.** For `LOCALSVC` it
shows only `bridge`; check `/interface list print` for the `INCLUDE`
column before concluding anything is missing.

## IPv6

Spectrum delegates a /56 over DHCPv6-PD (`spectrum-pd`). The client requests both halves:

- `request=address,prefix` - `address` takes an IA_NA for the router itself on `ether1`,
  `prefix` takes the IA_PD.
- `prefix-hint=::/56` is required. Without the hint Spectrum hands back a /64.
- `use-peer-dns=no` keeps Spectrum's resolvers out of `/ip dns dynamic-servers`.
- `add-default-route=yes` is what installs `::/0`, because `accept-router-advertisements`
  is `yes-if-forwarding-disabled` and forwarding is on, so RAs on the WAN are ignored.

### Lease behaviour

The first lease comes back with roughly a one-hour lifetime. At T1 the client renews and
Spectrum answers that renewal with 7-day lifetimes, and it stays there. A ~1h lifetime on
a fresh delegation is the initial grant, not instability.

The prefix is keyed to the client DUID, not the interface. RouterOS uses a type 3
DUID-LL derived from `ether1`'s MAC, so it survives reboots and a config reset and the
same /56 comes back. Replacing the router hardware changes it and renumbers everything
downstream.

### Subnets

Public /64s come from `spectrum-pd` (`from-pool=spectrum-pd`); the subnet IDs match the ULA.
IDs `00`-`1f` are a /59 delegated to `office-crs309` by the `sync-office-pd` script
([sync-office-pd.rsc](sync-office-pd.rsc)), so VLAN 10 and 20 live on the switch; keep
other allocations out of that range. Transit is ULA `fdc0:ffee:215:fe::/64`, no RA prefix.

The ULA /64s (VLANs 10, 20 and 4000) are NetBox prefixes. Each VLAN's public /64 uses the
same subnet ID as its ULA (`a`, `14`, `ff`), and the gateway is `::1` in both.

VLANs 30, 50, 60, 99 and 4001 are IPv4-only. Router advertisements come from the default
`interface=all` ND entry with DNS advertisement off: clients take SLAAC and keep the IPv4
DNS servers DHCP gives them.

### Firewall

**The v4 and v6 filter chains have opposite shapes and this matters.** v4 forward is
default-accept with targeted drops (cameras get no new outbound connections beyond DNS to
the DNS servers and NTP, guest reaches only `WAN` beyond those and the two gateways). v6 forward is stock defconf: default-deny,
ending in `drop everything else not coming from LAN`.

The consequence is that anything outside the `LAN` list gets v4 connectivity for free and
no v6 connectivity at all. Guest has three explicit v6 rules above that final drop to
mirror its v4 policy - drop to `LAN`, drop to `RESTRICTED`, accept to `WAN`, in that
order. Cameras and work need no equivalent: they have no v6 address and no RA, so the
final drop covers them.

`guest: internet only`, below guest's other v4 rules, drops anything from `GUEST` not bound for
`WAN`. The drops above it go by interface list, so they miss VLAN 1 and the WireGuard tunnels.

Two accepts sit above guest's `LAN` drop: `guest: voucher portal`, TCP 443 to envoy-internal
(10.1.25.42), kept for the voucher manager, and `guest: public names`, TCP 80 (it only redirects) and 443 to envoy-external
(10.1.25.41), which is the address of the public names at home. Neither has a connection-state
match, because the drop below them has none either and would otherwise catch the rest of the
connection. Unleashed has its own list of addresses guests may reach, and both are on it too.

Work (VLAN 4001) is internet-only: `work: internet only` drops anything from `WORK` not
bound for `WAN`, and `guest: no work` keeps guest out of it. It exists so a work laptop
can join Wi-Fi before anyone signs in.

The upstream DNS tunnels get the same treatment as the public edge: `upstream dns: drop
new from wg-resolver-01` / `wg-resolver-02` sit right below `accept established,related, untracked`,
so home's queries out and their replies pass, and nothing the VPSs start gets in. Exceptions
sit above them: `dns to dns servers` (any source, so the VPSs' Gatus can query dns-01 and
dns-02), and `upstream dns: resolver-01 to niks3 on envoy-internal` and `upstream dns:
resolver-02 to niks3 on envoy-internal` (TCP 443 to 10.1.25.42 only, the Nix binary cache). Each
peer allows only its VPS's tunnel address. `fluxer: drop new from wg-fluxer`
likewise lets k8s-01's scrape in and nothing fluxer starts, except `fluxer: fluxer doco-cd to
NAS OpenBao` (its OpenBao Agent's logins, despite the name) and `fluxer: fluxer to niks3 on envoy-internal` above it (TCP 443 to 10.1.25.21
and to 10.1.25.42 only); `public edge: public-edge to niks3 on envoy-internal` does the same for
public-edge; `wireguard fluxer` accepts UDP
51833 only from 192.3.55.67.

Newly added rules can show the `I` (invalid) flag briefly while interface lists resolve.
It clears on its own.

## DNS

DHCP hands every network except work the Technitium pair, 10.1.20.23 (dns-01) and
10.1.20.25 (dns-02), which resolve and filter;
see [dns-dhcp.md](dns-dhcp.md). Technitium forwards every
outside lookup to resolver-01 and resolver-02 over WireGuard ([upstream-dns.md](upstream-dns.md)), so
nothing at home queries the internet's DNS directly. Work gets 1.1.1.1 and 8.8.8.8.
The router does not answer DNS (`allow-remote-requests=no`, no static entries); it uses
Quad9 for its own lookups.

`office-crs309` repeats mDNS between VLANs 10 and 20. It does not answer DNS: a host that
asks its VLAN 10/20 gateway for DNS gets no answer.

**Every DNS query from `LAN`, cameras and guest goes to Technitium on dns-01, whatever server
the client asked for, except from the servers VLAN.** `dstnat` rules `dns: force lan to dns-01`,
`dns: force guest to dns-01` and `dns: force cameras to dns-01` (UDP and TCP 53) send it
to 10.1.20.23, excluding the `dns` address list (both DNS servers) and `vlan30-container`
itself, where a redirect would reply off-path. Forward accepts `dns to dns servers` (UDP and
TCP) let networks outside `LAN` reach that list. A
redirect has one target, so clients with a hard-coded resolver get no DNS while dns-01 is
down. VLAN 10 reaches VLAN 20 through `office-crs309`, which would send Technitium's reply
straight back and skip the router, so `srcnat` rules `dns: masquerade lan redirect to
dns-01` (UDP and TCP) make those redirected queries come from the router (10.255.0.1, its
transit address); Technitium sees them from the router, not the client. DNS-over-TLS (853) is rejected from the same networks
(guest has its own `guest: reject encrypted dns 853` pair).
**VLAN 20 (servers, the cluster) is never captured**
(`src-address=!10.1.20.0/24` on both): servers resolve wherever they are configured to.
Neither is Home Assistant (10.1.10.3): `dstnat` accepts `dns: home assistant bypasses
capture` (UDP and TCP), ahead of the redirects, let its DNS-01 renewals query outside
servers directly. Work is not redirected. DNS-over-HTTPS cannot be caught this way.

### Service exposure

`www-ssl` is restricted to 10.1.10.0/24, 10.1.20.0/24, 10.1.30.0/24 and 10.1.99.0/24 -
internal, servers, containers and management. IoT, cameras, guest and the WAN are
excluded. `www`, `api` and `api-ssl` are disabled. Winbox is a separate service on 8291.

The cluster arrives as a node address, not a pod address: Cilium runs `masquerade: true`
with `routingMode: native` and `ipv4NativeRoutingCIDR: 10.244.0.0/16`, so pod traffic to
the router leaves that CIDR and is masqueraded to the node's server-VLAN address.

The CLI keyword is `available-from`; `address=` still works but warns that it is
deprecated.

### Users

| User             | Group            | Used by                                   | Stored at                          |
| ---------------- | ---------------- | ----------------------------------------- | ---------------------------------- |
| `cert-updater`   | `cert-updater`   | router-cert-updater-mikrotik (`network`)  | `op://Kubernetes/mikrotik-cert-updater`   |
| `netbox-inbound` | `netbox-inbound` | netbox-inbound CronJob (`network`), SSH   | `op://Kubernetes/mikrotik-netbox-inbound` |

The `netbox-inbound` group is `ssh,read` only. The `cert-updater` group is
`ssh,ftp,read,write` (`ftp` for its SFTP uploads), limited to `address=10.1.20.0/24` and
key-only.

## DHCP

The router serves no DHCP. Kea on dns-01 and dns-02 does, for every VLAN (see
[dns-dhcp.md](dns-dhcp.md) for its subnets and options). The router
relays each VLAN it routes to both Kea addresses; office-crs309 relays VLAN 10, and Kea hears
VLAN 20 directly:

| VLAN          | Relay                                                                                   |
| ------------- | --------------------------------------------------------------------------------------- |
| 10 (internal) | office-crs309 `relay-vlan10` on `vlan10-internal`, local-address 10.1.10.1              |
| 50 (IoT)      | `relay-vlan50` on `vlan50-iot`, local-address 10.1.50.1                                 |
| 60 (cameras)  | `relay-vlan60` on `vlan60-cameras`, local-address 10.1.60.1                             |
| 99 (mgmt)     | `relay-vlan99` on `vlan99-mgmt`, local-address 10.1.99.1                                |
| 4000 (guest)  | `relay-vlan4000` on `vlan4000-guest`, local-address 192.168.23.1                        |
| 4001 (work)   | `relay-vlan4001` on `vlan4001-work`, local-address 192.168.24.1                         |

Every relay sends to 10.1.20.29,10.1.20.30. RouterOS creates a relay disabled and accepts no
comment on one. `LOCALSVC` lets cameras, guest and work reach the router on 67/udp for
their relays. The router has no DHCP servers.

Kea's settings: 8h leases (guest 4h); pools from `.6` (`.100` on VLANs 20 and 99,
`.2` on guest and work); the two Technitium servers for DNS everywhere except work (guest lands in
Advanced Blocking's `guest` group); the four time servers (10.1.20.16-.19) except on guest and
work; the domain `internal.greyrock.io` except on VLAN 20, guest and work.

**VLAN 20 hands out no domain.** Talos takes it as a search domain and passes it to every
pod, and `*.internal.greyrock.io` answers NOERROR with no records for names that do not
exist (public resolvers included). glibc moves on to the next candidate, but musl (Alpine)
stops at the first NOERROR. With a domain and `ndots:5`, an Alpine container's
`dl-cdn.alpinelinux.org` becomes `dl-cdn.alpinelinux.org.internal.greyrock.io` and fails
with "no address for host", which breaks every image build's `apk add`.

Work hands out Cloudflare and Google (1.1.1.1, 8.8.8.8) so a work VPN client does not
depend on anything at home.

Reservations live only in NetBox: each is an IP address tagged `dhcp-reservation`, with the
device name as its description and `MAC <mac>; DHCP server <dhcp-vlanNN>` in its comments.
The `dhcp-vlanNN` name only picks the Kea subnet. Reservations for hosts with static
addresses (Scrypted, Bambuddy, nas) only hold the address and name. kea-sync puts
every change into Kea within seconds, and dns-sync puts the address's `dns_name` into
Technitium's `internal.greyrock.io` (A and PTR). DHCP itself registers nothing; Technitium's Top Clients shows
clients by name through reverse lookup. Anything dynamic has no DNS name and shows in
there as a bare address, which is the cue to reserve it. Deliberately dynamic: everything
on guest and work.

To add a device, find its lease on dns-01:
`sudo grep -i <mac or hostname> /var/lib/kea/kea-leases4.csv`. Add the
address to NetBox with the `dhcp-reservation` tag, the description, the comment above and a
`dns_name` (Kea keeps the address the device already has); Kea and DNS follow.

### Network boot

The router serves no TFTP: it has no `/ip tftp` entries, and the `tftp` firewall
service-port (conntrack helper) is disabled. dns-01 serves netboot.xyz's boot file over TFTP
(`netboot-tftp`, from nix-config): Kea's VLAN 10 and 20 subnets set `next-server` to
10.1.20.23 and `boot-file-name` to `netboot.xyz-snponly.efi`. Both VLANs are routed by
office-crs309, so PXE traffic does not cross the router. UEFI HTTP boot loads netboot.xyz
from `boot.netboot.xyz`: Kea's `HTTPClient` class sends the boot file URL
([dns-dhcp.md](dns-dhcp.md#network-boot)).

## Containers

None, and no USB storage. The `container` device mode is enabled and VLAN 30
(`vlan30-container`, in the `LAN` interface list) is configured, with nothing on it. The
router's certificate comes from
[router-cert-updater-mikrotik](../router-cert-updater-mikrotik/design.md).

`/container envs` takes `key=`, and `/container mounts` takes `list=`, with
`mountlists=` on `/container add`. Every published guide uses `name=`/`mounts=`.

## BGP

Local AS 64513 (instance `greyrock`), router ID 10.1.99.1 from `/routing id`. Both
sessions are sourced from transit, 10.255.0.1, with `multihop=yes` (the peers set eBGP
multihop 2). `office-crs309` (AS 64516) peers with the same hosts on 10.1.20.1 and imports
only the service /32s. Next hops resolve through the static VLAN 20 route, which is
`scope=10` for that reason.

The peers are k8s-01 (Cilium, `CiliumBGPClusterConfig`) and nas (FRR,
nix-config `nixos/modules/nas/bgp.nix`); their addresses and ASNs are in NetBox.

The Cilium config selects all linux nodes with one `localASN` and both peers,
so any k8s node peers the same way. nas advertises `10.1.25.21/32`; Cilium
advertises the load-balancer /32s.

RouterOS 7 specifics: an `instance` is mandatory and carries the AS - `as=` on a
connection is rejected. The AFI parameter is `afi`, not `address-families`. `router-id`
and `local.router-id` are both invalid on a connection; it comes from `/routing id`.

`10.1.25.0/24` is the Cilium load-balancer range, learned over BGP. It is not a VLAN and
has no SVI.
