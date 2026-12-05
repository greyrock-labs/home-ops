# hobnob and gabble

Two Fedora IoT NUCs in VLAN 20 that replace Control D and the RB5009's DNS and DHCP. Both
are configured by `ansible/dns/playbook.yaml` and deploy `docker/hobnob` or `docker/gabble`
with doco-cd. gabble's stacks match hobnob's except for addresses and names.

| Host   | Address    | Technitium address | Kea address | Role                                     |
| ------ | ---------- | ------------------ | ----------- | ---------------------------------------- |
| hobnob | 10.1.20.23 | 10.1.20.27         | 10.1.20.29  | Technitium cluster primary, Kea primary  |
| gabble | 10.1.20.25 | 10.1.20.28         | 10.1.20.30  | Technitium cluster secondary, Kea standby |

Each host has three addresses so AdGuard Home and Technitium can both use port 53 and the DHCP
relays have an address for Kea: AdGuard Home on the first, Technitium on the second, Kea on
the third.

## Stacks

- `01-traefik`: `*.internal.greyrock.io` from Let's Encrypt through Cloudflare DNS
  (`op://Docker/Cloudflare - Traefik`), listening on the host's first address. Routes
  `technitium-<host>.internal.greyrock.io` to the Technitium console.
- `02-technitium`: host networking, binding the Technitium address. Its DHCP server stays
  off; Kea does DHCP. The stock `Default` scope was deleted on both nodes, so there is no
  scope to enable by mistake. The console listens on the Technitium address only, and the firewall keeps 5380 closed, so it
  is only reachable through Traefik. The admin password is `op://Docker/Technitium`. The
  environment settings apply only on the first start. A `dns-sync` container keeps
  `internal.greyrock.io` in step with NetBox; see "DNS from NetBox" below.
- `03-adguard-home`: DNS published on the host's first address; the admin UI is only on the
  `apps` network, reached through Traefik at `adguard-<host>.internal.greyrock.io`. Clients'
  real addresses reach it, because Docker does not rewrite the source of published ports.
- `04-adguard-home-sync` (hobnob only): copies hobnob's AdGuard Home settings to gabble every
  10 minutes, except DHCP and TLS. Make every AdGuard Home change on hobnob; changes made on
  gabble are overwritten. Credentials are `op://Docker/AdGuard Home`.
- `05-kea`: Kea DHCPv4, host networking, bound only to the host's Kea address. hobnob is
  the hot-standby primary and answers every client; gabble takes over if hobnob stops
  answering, and the two keep their leases in sync over 8005. A `kea-sync` container builds
  Kea's config from `kea-base.json` and NetBox; see "Kea DHCP" below.
- `06-exporters`: node-exporter (host network, 9100) and smartctl-exporter (9633), the same
  as codswallop's. Prometheus scrapes both hosts through the `node-exporter` and
  `smartctl-exporter` ScrapeConfigs in `kubernetes/apps/observability/kube-prometheus-stack`.

## Kea DHCP

Kea serves DHCP for every VLAN; the router has no DHCP servers left. The router's and
office-crs309's DHCP relays send each VLAN to both Kea addresses, except VLAN 20: Kea is on
it and hears its broadcasts directly, so it has no relay. Kea is
authoritative, so a client asking to keep a lease Kea does not know gets an answer at once
instead of silence.

`kea-base.json` holds the subnets (the router's old DHCP settings: pools, lease times, DNS,
NTP, domain, netboot) and the HA setup, but no reservations, so no MAC addresses are in the
repo. Its `MSFT` client class matches Windows clients (vendor class `MSFT 5.0`) and sends
Microsoft's vendor option 43, sub-option 1 = 2, which turns off NetBIOS over TCP/IP on
adapters left at "Default". Reservations live only in NetBox: the IP addresses tagged `dhcp-reservation`, whose
comments hold `MAC <mac>; DHCP server <dhcp-vlanNN>`; the server name picks the subnet
through each subnet's `router-dhcp-server` user context.

`kea-sync.py` (identical on both hosts) writes Kea's full config into the shared `config`
volume: the base, the host's interface and HA name, and the reservations. Kea starts only
once that file exists. It syncs at startup, every 15 minutes, and when NetBox's event rule
calls `https://kea-sync-<host>.internal.greyrock.io/hook` (Traefik, `/hook` only; the body is
checked against NetBox's HMAC signature). A changed config goes through Kea's `config-test`
on its Unix control socket (the shared `control` volume; Kea refuses an HTTP control socket
without TLS or authentication) and is then reloaded with `config-reload`; a rejected config,
or NetBox being unreachable, leaves the running config alone. Secrets come from
`op://Docker/Kea Sync`: `netbox token` (read-only) and `password` (the webhook secret, also
set on both NetBox webhooks). Its log: `docker logs kea-sync`.

Edit a reservation in NetBox and both hosts have it within seconds; nothing is committed.

Kea does not register names in DNS. A reserved device's name is its NetBox `dns_name`,
which dns-sync puts in Technitium (see "DNS from NetBox").

## DNS from NetBox

NetBox is the record for `internal.greyrock.io`. `02-technitium/dns-sync.py` (hobnob only,
next to the cluster primary; gabble gets the changes by zone transfer) gives every NetBox IP
address with a `dns_name` in that zone an A (or AAAA) record, and a PTR in the most specific
reverse zone Technitium holds for the address (`1.10.in-addr.arpa` and
`255.255.10.in-addr.arpa` today; none and a log line if there is no zone). It syncs at startup, every 15 minutes and on NetBox's signed webhook at
`https://dns-sync-hobnob.internal.greyrock.io/hook`, the same event as kea-sync.

The records it owns carry the comment `netbox`; it adds, changes and deletes only those. A
record without that comment is hand-made and never touched: the `adguard-*`, `technitium-*`,
`kea-sync-*` and `dns-sync-*` service names, which point at the hosts' addresses NetBox already
names. A hand-made record that disagrees with NetBox is logged as a conflict and left alone.
NetBox unreachable or returning no names changes nothing, and a run that would delete more
than 20 records skips the deletes and logs why.

It logs in as the Technitium user `dns-sync` (`op://Docker/Technitium - dns-sync`), which can
modify only `internal.greyrock.io` and the reverse zones (a new reverse zone needs the same
grant; zones it cannot see are left out). Its own read-only NetBox token and webhook secret are
`op://Docker/NetBox - dns-sync` (`netbox token`, `password`). Its log: `docker logs dns-sync`. A dry run by hand:

```sh
DRY_RUN=1 NETBOX_TOKEN="$(op-sa read 'op://Docker/NetBox - dns-sync/netbox token')" \
  TECHNITIUM_PASSWORD="$(op-sa read 'op://Docker/Technitium - dns-sync/password')" \
  TECHNITIUM_URL=https://technitium-hobnob.internal.greyrock.io \
  python3 docker/hobnob/02-technitium/dns-sync.py
```

## After Technitium first starts

Its DNS service listens on every address by default and cannot be set from the environment.
In **Settings > General > DNS Server Local End Points**, replace the defaults with the
Technitium address only (`10.1.20.27:53` on hobnob, `10.1.20.28:53` on gabble) and save.
This must be done before AdGuard Home is deployed on the host.

In the same page, set **DNS Server IPv4 Source Addresses** to the Technitium address too.
Otherwise zone transfers and notifies leave from the host's first address, the primary
refuses them, and the secondary shows the primary as Unreachable.

## Technitium cluster

hobnob is the primary and gabble the secondary, with cluster domain
`dns.internal.greyrock.io`. Initialise it on hobnob with primary address `10.1.20.27`, then
join gabble with secondary address `10.1.20.28` and primary URL
`https://hobnob.dns.internal.greyrock.io:53443/`, ignoring the self-signed certificate. After
that, settings and zones are made on hobnob only. A zone reaches gabble only if it is a member
of the catalog `cluster-catalog.dns.internal.greyrock.io`.

`greyrock.io` is a Forwarder zone (`this-server`, in the catalog) for `externaldns-technitium`
(`kubernetes/apps/network/external-dns/technitium`): it holds only the records external-dns
writes, and every other `greyrock.io` name resolves publicly. Its Technitium user
`external-dns` (`op://Kubernetes/Technitium - External DNS`) has Zones: View and Modify (the
webhook reads zone options, which needs section Modify) and View, Modify and Delete on
`greyrock.io` only, so it cannot touch `internal.greyrock.io`.

## After AdGuard Home first starts

The setup wizard is served through Traefik at `https://adguard-<host>.internal.greyrock.io`.
On both hosts:

1. Leave the defaults: admin web interface on all interfaces, port 80 (Traefik routes there),
   and DNS on all interfaces, port 53 (inside the container). Before setup the wizard itself
   is served on 3000: on a fresh install, set the Traefik port label to 3000 until the wizard
   finishes.
2. Create the user from `op://Docker/AdGuard Home`, the same on both hosts.

Then on hobnob only (the sync copies it to gabble), under **Settings > DNS settings**:

- Upstream DNS servers: `10.1.20.27` and `10.1.20.28`, in parallel mode, so both nodes'
  caches see every query.
- DNS cache: off. Technitium is the only cache, so its prefetch and serve-stale see every
  query.
- Private reverse DNS servers: the same two, with private reverse DNS enabled, so client names
  show in the query log.

### Profiles

AdGuard Home's blocklists are global. A persistent client hides device names: AdGuard Home
labels every address a client covers with the client's name instead of its reverse-DNS name.
So only Guest has one, and the Control D profiles are otherwise done without clients:

| Subnets                                  | How                                                                     | Result                                            |
| ---------------------------------------- | ----------------------------------------------------------------------- | ------------------------------------------------- |
| 10.1.10.0/24, 10.1.50.0/24, 10.1.60.0/24 | nothing: the global settings                                            | The blocklists                                    |
| 10.1.20.0/24, 10.1.30.0/24, 10.1.99.0/24 | custom rule `@@\|\|*^$client=<subnet>,important`, one per subnet       | Nothing blocked                                   |
| 192.168.23.0/24                          | persistent client `Guest`                                               | Filtering off, parental control and SafeSearch on |

The exception rules match only blocklist filtering; safe browsing, parental control and
SafeSearch are off globally, so they need nothing more. `important` makes them beat
`$important` rules in the lists.

Blocklists: HaGeZi's Pro++, Threat Intelligence Feeds and Encrypted DNS/VPN/TOR/Proxy Bypass,
from AdGuard's catalog. Added by URL to cover Control D categories the catalog lacks:

- device telemetry: every HaGeZi native tracker list (`adblock/native.<vendor>.txt`: amazon,
  apple, huawei, lgwebos, oppo-realme, roku, samsung, tiktok, vivo, winoffice, xiaomi). A
  vendor's list blocks only that vendor's telemetry, so one for hardware we do not own never
  matches. `tiktok.extended` is left out because it breaks the TikTok app.
- algorithm-generated new domains: HaGeZi DGA, past 7 days (`hagezi/nrd`, `adblock/dga7.txt`).
  The full newly-registered-domain lists (about 2 million names a week) were not added.
- fake news: StevenBlack `alternates/fakenews-only/hosts`.
- typosquatting: ShadowWhisperer `Lists/Typo` (misspellings of popular sites, about 74k).
- DNS rebinding: HaGeZi DNS Rebind Protection (`adguard/dns-rebind-protection.txt`). It blocks
  any answer with a private, loopback or link-local address; its own allow rules cover
  `plex.direct` and other known local-answer domains.

Blocked names answer NXDOMAIN with a 120-second TTL. Custom rules: `@@||mask-api.icloud.com^`,
`@@||greyrock.io^` (our own names, internal and external-dns's, answer with private addresses;
without it rebind protection blocks them), plus the three exception rules above.

## Firewall

The playbook opens SSH, DNS, DHCP and DHCPv6 in the public zone, Technitium's HTTPS API
(53443) only to the other node's two addresses, for clustering, and Kea's HA port (8005)
only to the other node's two addresses: its main one, which the HA traffic actually comes
from, and its Kea address. node-exporter's 9100 is open to everyone, as on codswallop. Traefik's 80/443 are
published by Docker.
