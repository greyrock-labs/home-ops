# Router baseline

`office-gw`, an RB5009UG+S+ on RouterOS 7.25.1, the only gateway since the UniFi removal
(cut over 2026-11-20). Every VLAN except 10 and 20 is routed here; `office-crs309` routes
those two in hardware (see [tools/l3/README.md](tools/l3/README.md)). Its management
endpoint is `office-gw.internal.greyrock.io` (10.1.99.1). See
[switch-baseline.md](switch-baseline.md) for the switch side and
[router-acme.md](router-acme.md) for certificates.

Configs are not stored here. This documents the _decisions_ and the conventions that the
running config cannot explain about itself.
[NetBox](https://netbox.greyrock.io) is the source of truth for addressing and inventory.

## Interfaces and addressing

The trunk to `office-crs309` is `sfp-sfpplus1`, carrying VLANs 10, 20, 50, 60, 99, 4000,
4001 and 4090 (transit) tagged on a VLAN-filtering `bridge`. `ether2`-`ether8` are untagged access ports on
VLAN 99 for bench and recovery work.

Interface addresses, VLANs and prefixes are in [NetBox](https://netbox.greyrock.io)
(device `office-gw`). `ether1` is the WAN (Spectrum DHCP) and `wg-public-edge` is the
WireGuard tunnel to skedaddle; see [public-edge.md](public-edge.md).

VLAN 1 carries no addresses; it is only the native VLAN that RSTP runs on.

A static route sends 10.255.255.10/32, `office-crs309`'s management loopback, via 10.255.0.2.

### Interface lists

`LAN` holds `vlan4090-transit`, `vlan30-container`, `vlan50-iot` and `vlan99-mgmt`.
Traffic from VLANs 10 and 20 arrives on transit, so it keeps its `LAN` policy. `WAN` is `ether1`. `vlan60-cameras` is `RESTRICTED`, `vlan4000-guest` is
`GUEST` and `vlan4001-work` is `WORK`, all deliberately outside `LAN` - the v4 input chain
and both v6 chains end in a drop for anything not from `LAN`.

`LOCALSVC` covers cameras, guest and work so they can still reach the router for DHCP and
DNS despite being outside `LAN`. It does this with `include=RESTRICTED,GUEST,WORK` rather
than direct members - the lists are pulled in dynamically.

**`/interface list member print` shows nothing for a list built from includes.** An empty
member listing is not an empty list; check `/interface list print` for the `INCLUDE`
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
same /56 comes back. Replacing the router hardware is what changes it and renumbers
everything downstream - the 2026-11-20 cutover from the UDM did exactly that.

### Subnets

Public /64s come from `spectrum-pd` (`from-pool=spectrum-pd`); the subnet IDs match the ULA.
IDs `00`-`1f` are a /59 delegated to `office-crs309` by the `sync-office-pd` script
([sync-office-pd.rsc](sync-office-pd.rsc)), so VLAN 10 and 20 live on the switch; keep
other allocations out of that range. Transit is ULA `fdc0:ffee:215:fe::/64`, no RA prefix.

| VLAN | Subnet ID | Public address    | ULA                      |
| ---- | --------- | ----------------- | ------------------------ |
| 10   | `0a`      | `::a:0:0:0:1/64`  | `fdc0:ffee:215:a::1/64`  |
| 20   | `14`      | `::14:0:0:0:1/64` | `fdc0:ffee:215:14::1/64` |
| 4000 | `ff`      | `::ff:0:0:0:1/64` | `fdc0:ffee:215:ff::1/64` |

VLANs 30, 50, 60, 99 and 4001 are IPv4-only. Router advertisements come from the default
`interface=all` ND entry with DNS advertisement off: clients take SLAAC and keep the IPv4
DNS servers DHCP gives them.

### Firewall

**The v4 and v6 filter chains have opposite shapes and this matters.** v4 forward is
default-accept with targeted drops (cameras get no new outbound connections beyond DNS to
the AdGuards and NTP, guest cannot reach `LAN` or `RESTRICTED`). v6 forward is stock defconf: default-deny,
ending in `drop everything else not coming from LAN`.

The consequence is that anything outside the `LAN` list gets v4 connectivity for free and
no v6 connectivity at all. Guest needed three explicit v6 rules above that final drop to
mirror its v4 policy - drop to `LAN`, drop to `RESTRICTED`, accept to `WAN`, in that
order. Cameras and work need no equivalent: they have no v6 address and no RA, so the
final drop covers them.

The one exception to guest's `LAN` drop is `guest: voucher portal`, an accept above it for
TCP 443 to envoy-internal (10.1.25.42), kept for the voucher manager. It has no
connection-state match, because the drop below it has none either and would otherwise
catch the rest of the connection.

Work (VLAN 4001) is internet-only: `work: internet only` drops anything from `WORK` not
bound for `WAN`, and `guest: no work` keeps guest out of it. It exists so a work laptop
can join Wi-Fi before anyone signs in.

Newly added rules can show the `I` (invalid) flag briefly while interface lists resolve.
It clears on its own.

## DNS

DHCP hands every network except work the AdGuard Home pair, 10.1.20.23 (hobnob) and
10.1.20.25 (gabble), which filter and forward to the Technitium cluster on the same NUCs;
see [docker/hobnob/README.md](../../docker/hobnob/README.md). Work gets 1.1.1.1 and 8.8.8.8.
The router still runs `allow-remote-requests` with Quad9 upstream, and `ctrld` on 10.1.30.2
and `ctrld-b` on 10.1.30.4 still run for anything not yet moved; both go when Control D is
retired.

`office-crs309` repeats mDNS between VLANs 10 and 20. It does not answer DNS: a host that
asks its VLAN 10/20 gateway for DNS gets no answer.

**Every DNS query from `LAN`, cameras and guest goes to AdGuard on hobnob, whatever server
the client asked for, except from the servers VLAN.** `dstnat` rules `dns: force lan to ctrld`,
`dns: force guest to ctrld` and `dns: force cameras to ctrld` (UDP and TCP 53; the names
predate the move) send it to 10.1.20.23, excluding the `ctrld` address list (both AdGuards
and both ctrlds) and `vlan30-container` itself, where a redirect would reply off-path. A
redirect has one target, so clients with a hard-coded resolver get no DNS while hobnob is
down. VLAN 10 reaches VLAN 20 through `office-crs309`, which would send AdGuard's reply
straight back and skip the router, so `srcnat` rules `dns: masquerade lan redirect to
adguard` (UDP and TCP) make those redirected queries come from the router; AdGuard sees them
from the router, not the client. DNS-over-TLS (853) is rejected from the same networks
(guest has its own `guest: reject encrypted dns 853` pair).
**VLAN 20 (servers, the cluster) is never captured**
(`src-address=!10.1.20.0/24` on both): servers resolve wherever they are configured to.
Work is not redirected. DNS-over-HTTPS cannot be caught this way.

Every static entry is either hand-made and commented, or created by automation that tracks
it with a TXT ownership record:

| Comment         | Source               | Notes                                                                   |
| --------------- | -------------------- | ----------------------------------------------------------------------- |
| `static-lease`  | Hand-made            | `static-lease name` / `static-lease hostname`, one set per reservation   |
| `infra`         | Hand-made            | Router, switches, APs, `unleashed` (10.1.99.2) and time1-4              |
| `service`       | Hand-made            | `k8s.internal.greyrock.io` → 10.1.25.50, the Kubernetes API             |
| _(none)_        | `external-dns`       | Owned via TXT registry, `txtPrefix: k8s.main.%{record_type}-`           |
| `dexd-mikrotik` | `dexd` on codswallop | Owned via `a-<name>` TXT records (`heritage=dexd-mikrotik`); 10.1.25.21 |

To find an unlabelled hand-made entry, filter on `!comment` - `comment=""` does not match an
unset comment.

`external-dns` and dexd only delete records they hold an ownership TXT for, so hand-made
entries are safe from them.

`office-gw.internal.greyrock.io` exists so `external-dns` and dexd can reach the REST API by
a name the router's certificate covers.

### Service exposure

`www-ssl` is restricted to 10.1.10.0/24, 10.1.20.0/24, 10.1.30.0/24 and 10.1.99.0/24 -
internal, servers, containers and management. IoT, cameras, guest and the WAN are
excluded. `www`, `api` and `api-ssl` are disabled. Winbox is a separate service on 8291.

The cluster arrives as a node address, not a pod address: Cilium runs `masquerade: true`
with `routingMode: native` and `ipv4NativeRoutingCIDR: 10.244.0.0/16`, so pod traffic to
the router leaves that CIDR and is masqueraded to the node's server-VLAN address.

The CLI keyword is `available-from`; `address=` still works but warns that it is
deprecated.

### API users

| User          | Group         | Used by                                   | 1Password                 |
| ------------- | ------------- | ----------------------------------------- | ------------------------- |
| `externaldns` | `externaldns` | external-dns MikroTik webhook             | `MikroTik - External DNS` |
| `dexd`        | `dexd`        | dexd-mikrotik on codswallop               | `MikroTik - dexd`         |
| `acme`        | `acme`        | acme.sh deploy hook, see `router-acme.md` | -                         |
| `mcp`         | `mcp`         | mikrotik-mcp (`ai` namespace), over SSH   | `MikroTik MCP`            |

The API groups are `read,write,web,api,rest-api` with no `ssh`, `winbox` or `local`.
`rest-api` alone is not enough: without `web` and `api` every REST call returns 500
`not allowed (9)`.

The `mcp` group is the opposite: `ssh,ftp,read,write,test` and nothing else (no `policy`,
`sensitive`, `reboot` or REST), because mikrotik-mcp drives RouterOS over SSH and uses SFTP
for file tools. The same user and group exist on all three CRS309s. The user is limited to
`address=10.1.20.0/24`: the cluster reaches the routers as its node address.

## DHCP

The router serves no DHCP. Kea on hobnob and gabble does, for every VLAN (see
[docker/hobnob/README.md](../../docker/hobnob/README.md) for its subnets and options). The router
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
comment on one. `LOCALSVC` still lets cameras, guest and work reach the router on 67/udp for
their relays. The router's DHCP servers, pools, networks and static leases were removed on
2026-12-04 once every VLAN had moved.

Kea copies the old router settings: 8h leases (guest 4h); pools from `.6` (`.100` on VLAN 99,
`.2` on guest and work); the two AdGuards for DNS everywhere except work (guest lands in
AdGuard's `Guest` client profile); the four time servers (10.1.20.16-.19) except on guest and
work; the domain `internal.greyrock.io` except on VLAN 20, guest and work.

**VLAN 20 hands out no domain.** Talos takes it as a search domain and passes it to every
pod, and `*.internal.greyrock.io` answers NOERROR with no records for names that do not
exist (public resolvers included). glibc moves on to the next candidate, but musl (Alpine)
stops at the first NOERROR, so with `ndots:5` an Alpine container's
`dl-cdn.alpinelinux.org` became `dl-cdn.alpinelinux.org.internal.greyrock.io` and failed
with "no address for host". This broke every image build's `apk add` after the 2026-11-20
cutover until the domain was removed.

Work hands out Cloudflare and Google (1.1.1.1, 8.8.8.8) so a work VPN client does not
depend on anything at home.

Reservations live only in NetBox: each is an IP address tagged `dhcp-reservation`, with the
device name as its description and `MAC <mac>; DHCP server <dhcp-vlanNN>` in its comments.
The `dhcp-vlanNN` name only picks the Kea subnet now. Reservations for hosts with static
addresses (Scrypted, Bambuddy, Codswallop) only hold the address and name. kea-sync puts
every change into Kea within seconds, and dns-sync puts the address's `dns_name` into
Technitium's `internal.greyrock.io` (A and PTR). DHCP itself registers nothing; AdGuard shows
clients by name through reverse lookup. Anything dynamic has no DNS name and shows in
AdGuard as a bare address, which is the cue to reserve it. Deliberately dynamic: everything
on guest and work.

To add a device, find its lease on hobnob:
`sudo docker exec kea grep -i <mac or hostname> /var/lib/kea/kea-leases4.csv`. Add the
address to NetBox with the `dhcp-reservation` tag, the description, the comment above and a
`dns_name` (Kea keeps the address the device already has); Kea and DNS follow.

### Network boot

The router's built-in TFTP server hands out netboot.xyz on VLANs 10 and 20; the menus
and installers load from `boot.netboot.xyz` over HTTPS. The boot files live in
`usb1/tftp`, and each has an `/ip tftp` entry limited to those two subnets. Kea's VLAN 10
and 20 subnets set `next-server` to 10.255.0.1 (the router's transit address) and `boot-file-name` to
`netboot.xyz-snponly.efi`, which uses the firmware's network driver rather than iPXE's
own. `netboot.xyz.efi` (iPXE drivers) and `netboot.xyz.kpxe` (BIOS) are served too, if a
machine needs them.

## Containers

Three, all on `vlan30-container` via veth, with layers and tmpdir shared on `usb1/pull`.

| Container | veth           | Address   | Purpose                             |
| --------- | -------------- | --------- | ----------------------------------- |
| `ctrld`   | `veth-ctrld`   | 10.1.30.2 | DNS, split-horizon to the router    |
| `ctrld-b` | `veth-ctrld-b` | 10.1.30.4 | Second DNS, same config             |
| `acme`    | `veth-acme`    | 10.1.30.3 | Let's Encrypt, see `router-acme.md` |

VLAN 30 is in the `LAN` interface list, so containers reach the router without a
dedicated firewall rule. Bridge membership comes from `pvid=30` on the bridge port alone.

`/container envs` takes `key=`, and `/container mounts` takes `list=`, with
`mountlists=` on `/container add`. Every published guide uses `name=`/`mounts=`.

### Two ctrlds

`ctrld` and `ctrld-b` share the `ctrld` mount list, so both read the one
`usb1/ctrld/ctrld.toml`. That works because the listener binds `0.0.0.0` and ctrld never
writes to that directory. Clients outside `LAN` reach them through the `dns to ctrld`
forward accepts, which match the `ctrld` address list holding both addresses. After a
config change, restart them one at a time so DNS never goes fully down.

`[service]` sets `cache_enable = true` and `cache_serve_stale = true`. ctrld does not
cache by default, so without it every query goes out to Control D. Each instance keeps its
own cache, and a container restart empties it.

### Image updates

Container images are updated by hand: set `remote-image` to the new tag and RouterOS
stops, repulls and starts the container on its own. Do one ctrld at a time.

## BGP

Local AS 64513 (instance `greyrock`), router ID 10.1.99.1 from `/routing id`. Both
sessions are sourced from transit, 10.255.0.1, with `multihop=yes` (the peers set eBGP
multihop 2). `office-crs309` (AS 64516) peers with the same hosts on 10.1.20.1 and imports
only the service /32s. Next hops resolve through the static VLAN 20 route, which is
`scope=10` for that reason.

| Peer       | Address    | AS    | Source                                          |
| ---------- | ---------- | ----- | ----------------------------------------------- |
| kerfuffle  | 10.1.20.10 | 64514 | Cilium, `CiliumBGPClusterConfig`                |
| codswallop | 10.1.20.12 | 64515 | FRR, `docker/codswallop/00-frr/config/frr.conf` |

The Cilium config selects all linux nodes with one `localASN` and both peers,
so any k8s node peers the same way. codswallop advertises `10.1.25.21/32`; Cilium
advertises the load-balancer /32s.

RouterOS 7 specifics: an `instance` is mandatory and carries the AS - `as=` on a
connection is rejected. The AFI parameter is `afi`, not `address-families`. `router-id`
and `local.router-id` are both invalid on a connection; it comes from `/routing id`.

`10.1.25.0/24` is the Cilium load-balancer range, learned over BGP. It is not a VLAN and
has no SVI.
