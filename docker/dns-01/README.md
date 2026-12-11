# dns-01 and dns-02

Two Fedora IoT NUCs in VLAN 20 that replace Control D and the RB5009's DNS and DHCP. Both
are configured by `ansible/dns/playbook.yaml` and deploy `docker/dns-01` or `docker/dns-02`
with doco-cd. dns-02's stacks match dns-01's except for addresses and names.

| Host   | Address    | Kea address | Role                                      |
| ------ | ---------- | ----------- | ----------------------------------------- |
| dns-01 | 10.1.20.23 | 10.1.20.29  | Technitium cluster primary, Kea primary   |
| dns-02 | 10.1.20.25 | 10.1.20.30  | Technitium cluster secondary, Kea standby |

Each host has two addresses: Technitium (DNS, its console and the cluster API) and Traefik
on the first, and Kea on the second, which the DHCP relays send to.

## Stacks

- `01-traefik`: `*.greyrock.io` from Google Trust Services through Cloudflare DNS
  (the host's own token in `op://Docker/Cloudflare - Traefik - <host>`; the host's EAB key in
  `op://Docker/Google Trust Services - EAB`), listening on the host's first address. Routes
  `<host>.greyrock.io` to the Technitium console. The routers are labels on
  the Traefik container (services stay in its file configs), so dexd can read them.
- `02-technitium`: host networking, binding the host's first address. Its DHCP server stays
  off; Kea does DHCP. The stock `Default` scope was deleted on both nodes, so there is no
  scope to enable by mistake. The console listens on the first address only, and the firewall keeps 5380 closed, so it
  is only reachable through Traefik. The admin password is `op://Docker/Technitium`. The
  environment settings apply only on the first start. A `dns-sync` container keeps
  `internal.greyrock.io` in step with NetBox; see "DNS from NetBox" below. Filtering is done
  by Technitium's apps; see "Blocking" below.
  Outside names are forwarded to resolver-01 and resolver-02 over WireGuard (set on dns-01, copied by
  the cluster); see [docs/network/upstream-dns.md](../../docs/network/upstream-dns.md).
- `03-dexd`: creates this host's `greyrock.io` service records (`<host>`, `<host>-dns-sync`,
  `<host>-kea-sync`) from Traefik's `Host()` labels, pointing at the host's first address. Each DNS
  host runs its own (`TXT_OWNER=dexd-<host>`), each with its own API token `dexd-<host>` of the
  Technitium user `dexd` (`op://Docker/Technitium - dexd - <host>`, field `token`) against dns-01's API, whose name is
  pinned in the container because it is one of the records dexd creates.
- `05-kea`: Kea DHCPv4, host networking, bound only to the host's Kea address. dns-01 is
  the hot-standby primary and answers every client; dns-02 takes over if dns-01 stops
  answering, and the two keep their leases in sync over 8005. A `kea-sync` container builds
  Kea's config from `kea-base.json` and NetBox; see "Kea DHCP" below.
- `06-exporters`: node-exporter (host network, 9100) and smartctl-exporter (9633), the same
  as nas's. Prometheus scrapes both hosts through the `node-exporter` and
  `smartctl-exporter` ScrapeConfigs in `kubernetes/apps/observability/kube-prometheus-stack`.
  On dns-01 node-exporter's textfile collector also reads `/var/lib/node-exporter`.
- `07-backup` (dns-01 only): nightly encrypted Technitium backup to R2; see "Backups" below.
- `08-netbootxyz` (dns-01 only): netboot.xyz for PXE clients; see "Network boot" below.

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
through each subnet's `router-dhcp-server` user context. On VLAN 20 the pool starts at
`.100`: everything below is for reservations and static service addresses, which Kea hands
only to the client they are reserved for.

`kea-sync.py` (identical on both hosts) writes Kea's full config into the shared `config`
volume: the base, the host's interface and HA name, and the reservations. Kea starts only
once that file exists. It syncs at startup, every 15 minutes, and when NetBox's event rule
calls `https://<host>-kea-sync.greyrock.io/hook` (Traefik, `/hook` only; the body is
checked against NetBox's HMAC signature). A changed config goes through Kea's `config-test`
on its Unix control socket (the shared `control` volume; Kea refuses an HTTP control socket
without TLS or authentication) and is then reloaded with `config-reload`; a rejected config,
or NetBox being unreachable, leaves the running config alone. Secrets come from
`op://Docker/Kea Sync`, one pair per host: `netbox_token_<host_>` (read-only NetBox token
`kea-sync <host>`) and `webhook_secret_<host_>` (also set on that host's NetBox webhook,
`kea-sync <host>`). Its log: `docker logs kea-sync`.

Edit a reservation in NetBox and both hosts have it within seconds; nothing is committed.

Kea does not register names in DNS. A reserved device's name is its NetBox `dns_name`,
which dns-sync puts in Technitium (see "DNS from NetBox").

## DNS from NetBox

NetBox is the record for `internal.greyrock.io`, and for the `greyrock.io` service names of
hosts managed from `greyrock-labs/nix-config` (`git.greyrock.io` on forge first).
`02-technitium/dns-sync.py` (dns-01 only, next to the cluster primary; dns-02 gets the changes
by zone transfer) gives every NetBox IP address with a `dns_name` in either zone an A (or
AAAA) record in the most specific of the two, and a PTR in the most specific
reverse zone Technitium holds for the address (`1.10.in-addr.arpa` and
`255.255.10.in-addr.arpa` today; none and a log line if there is no zone). It syncs at startup, every 15 minutes and on NetBox's signed webhook at
`https://dns-01-dns-sync.greyrock.io/hook`, sent on changes to IP addresses and services.

Names that share a host's address are NetBox services (Application Services, `ipam.service`):
nix-config's CI writes one per virtual host, named for it (`docs.greyrock.io`) and attached to
the address it is served on. Each service named in either zone gets a CNAME to the `dns_name` of
its first IP address (`docs.greyrock.io` → `forge.internal.greyrock.io`), and no PTR. A service
whose address has no such name, or whose name is also an address's `dns_name` (the address wins),
gets none and a log line; so does a name that already holds another record, since a CNAME
cannot share its name. A name that moves from a service to an address gets its A record on the
next run, once the CNAME is gone.

The records it owns carry the comment `netbox`; it adds, changes and deletes only those. A
record without that comment is never touched: the `technitium-*`, `kea-sync-*`
and `dns-sync-*` service names belong to dexd (ownership TXT records), and in `greyrock.io`
the cluster's external-dns and dexd own the rest. A hand-made record that disagrees with
NetBox, or a name that is a CNAME it does not own (external-dns's records), is logged as a conflict and left
alone, with no PTR: a name moving off the cluster is published once external-dns has removed
its CNAME.
NetBox unreachable or returning no names changes nothing, and a run that would delete more
than 20 records skips the deletes and logs why.

It uses an API token of the Technitium user `dns-sync` (`op://Docker/Technitium - dns-sync`,
field `token`), which has View, Modify and Delete on `internal.greyrock.io`, `greyrock.io` and the reverse
zones only (Technitium needs Delete to remove a record; a new zone needs the same grant, set by
hand in its zone permissions; zones it cannot see are left out and logged). Its own read-only NetBox token and webhook secret are
`op://Docker/NetBox - dns-sync` (`netbox token`, `password`). Its log: `docker logs dns-sync`. A dry run by hand:

```sh
DRY_RUN=1 NETBOX_TOKEN="$(op-sa read 'op://Docker/NetBox - dns-sync/netbox token')" \
  TECHNITIUM_TOKEN="$(op-sa read 'op://Docker/Technitium - dns-sync/token')" \
  TECHNITIUM_URL=https://dns-01.greyrock.io \
  python3 docker/dns-01/02-technitium/dns-sync.py
```

## After Technitium first starts

Its DNS service listens on every address by default and cannot be set from the environment.
In **Settings > General > DNS Server Local End Points**, replace the defaults with the
host's first address only (`10.1.20.23:53` on dns-01, `10.1.20.25:53` on dns-02) and save.
Otherwise it also binds the Kea address and Docker's bridges.

In the same page, set **DNS Server IPv4 Source Addresses** to the same address. Otherwise
zone transfers and notifies may leave from the Kea address, the primary refuses them, and
the secondary shows the primary as Unreachable.

## Technitium cluster

dns-01 is the primary and dns-02 the secondary, with cluster domain
`dns.internal.greyrock.io`. Initialise it on dns-01 with primary address `10.1.20.23`, then
join dns-02 with secondary address `10.1.20.25` and primary URL
`https://dns-01.dns.internal.greyrock.io:53443/`, ignoring the self-signed certificate. After
that, settings and zones are made on dns-01 only. A zone reaches dns-02 only if it is a member
of the catalog `cluster-catalog.dns.internal.greyrock.io`.

The nodes check each other's self-signed certificate against the TLSA records in
`dns.internal.greyrock.io`. Changing a node's web service addresses makes it generate a new
certificate; if the other node then shows it as Unreachable with a DANE validation error in
the log, run **Administration > Cluster > Update IP Address** (API
`admin/cluster/updateIpAddress`) on that node with its unchanged address, which sends the new
certificate to the primary.

`greyrock.io` is a Forwarder zone (`this-server`, in the catalog) for `externaldns-technitium`
(`kubernetes/apps/network/external-dns/technitium`): it holds only the records external-dns
writes, and every other `greyrock.io` name resolves publicly. Its Technitium user
`external-dns` (`op://Kubernetes/Technitium - External DNS`) has Zones: View and Modify (the
webhook reads zone options, which needs section Modify) and View, Modify and Delete on
`greyrock.io` only, so it cannot touch `internal.greyrock.io`.

## Blocking

Technitium's **Advanced Blocking** app filters, by client subnet; **DNS Rebinding Protection**
removes private answers from public names; **Query Logs (Sqlite)** keeps 90 days of queries
on each node (the dashboard's Cluster view aggregates). All three are configured on dns-01 and
reach dns-02 through the cluster. Both blocking apps start enabled with sample configs that
block everything, so install them by uploading the store zip with `dnsApp.config` replaced by
the config below. Settings > Blocking (the built-in blocking) has no lists.

The query log shows client addresses only; the dashboard's Top Clients shows names. A bare
address there, or one with no name, is the cue to reserve it.

### Groups

| Networks                                                        | Group        | Result                    |
| --------------------------------------------------------------- | ------------ | ------------------------- |
| 10.1.10.0/24, 10.1.50.0/24, 10.1.60.0/24, everything else        | `filtered`   | The blocklists            |
| 10.255.0.1/32 (the router's transit address)                     | `filtered`   | The blocklists            |
| 10.1.20.0/24, 10.1.30.0/24, 10.1.99.0/24                         | `unfiltered` | Nothing blocked           |
| 172.16.0.0/12, 127.0.0.0/8, ::1/128 (containers, the host)       | `unfiltered` | Nothing blocked           |
| 192.168.23.0/24                                                  | `guest`      | Adult content only        |

The most specific network wins. VLAN 10 clients with a hard-coded resolver reach Technitium
from 10.255.0.1, through the router's `dns: masquerade lan redirect to dns-01` rules (see
`docs/network/router-baseline.md`). Blocked names answer NXDOMAIN with a 120-second TTL; a TXT
query for a blocked name reports the group and list that blocked it.

### Lists

`filtered` (HaGeZi lists in the `wildcard/*-onlydomains.txt` format through jsDelivr, which
also block subdomains):

- Pro++, Threat Intelligence Feeds, and Encrypted DNS/VPN/TOR/Proxy Bypass.
- device telemetry: every HaGeZi native tracker list (`native.<vendor>`: amazon, apple,
  huawei, lgwebos, oppo-realme, roku, samsung, tiktok, vivo, winoffice, xiaomi). A vendor's
  list blocks only that vendor's telemetry, so one for hardware we do not own never matches.
  `tiktok.extended` is left out because it breaks the TikTok app.
- algorithm-generated new domains: HaGeZi DGA, past 7 days (`hagezi/nrd`, `domains/dga7.txt`).
- typosquatting: ShadowWhisperer `Lists/Typo`.
- fake news: StevenBlack `alternates/fakenews-only/hosts`.

Allowed in `filtered`: `mask-api.icloud.com`, `tailscale.com` (Tailscale is in use; the
bypass list blocks it) and `greyrock.io`.

`guest`: HaGeZi NSFW only. Guest has no SafeSearch: Technitium cannot enforce it per subnet.

Advanced Blocking reads only plain `||domain^` / `@@||domain^` AdBlock rules and drops rules
with other modifiers without a log line, so lists written for AdGuard's syntax need a
domains-format equivalent.

### DNS rebinding

DNS Rebinding Protection strips private, loopback and link-local answers for names outside
`home.arpa`, `greyrock.io` (our names and external-dns's answer with private addresses),
`plex.direct` and `ipv4only.arpa`. It skips 10.1.20.0/24, 10.1.30.0/24, 10.1.99.0/24 and the
container and loopback networks.

## Network boot

Kea's VLAN 10 and 20 subnets send PXE clients to `next-server` 10.1.20.23 (dns-01's main
address) with `boot-file-name` `netboot.xyz-snponly.efi` (UEFI with the firmware's network
driver). `08-netbootxyz` serves it over TFTP, along with `netboot.xyz.efi` (iPXE's own
drivers) and `netboot.xyz.kpxe` (BIOS); a client that needs one of those has to ask for it by
name. The menus and installers then load from `boot.netboot.xyz` over HTTPS.

The image downloads the boot files and menus of its `MENU_VERSION` into its `config` volume
on first start only: after changing `MENU_VERSION`, update the menus from the web UI or
delete the volume. Its dnsmasq runs TFTP only (no DNS and no DHCP), on 10.1.20.23:69/udp
published by Docker, with `--tftp-single-port` so the transfer stays on port 69 through
Docker's NAT. The web UI, which has no login, is
`https://dns-01-netboot.greyrock.io` through Traefik. Its nginx is not exposed.

Test a boot file from any VLAN 10 or 20 host:

```sh
curl -s -o /dev/null -w '%{size_download}\n' tftp://10.1.20.23/netboot.xyz-snponly.efi
```

## Backups

dns-02 is a cluster copy, not a backup: a bad change or a broken zone reaches it too. So
`07-backup` on dns-01 takes a Technitium backup every night at 08:15 UTC: settings, auth
(users, tokens, permissions), cluster config, web service settings, zones, allowed and
blocked zones and apps (about 35 MB, mostly the apps' own packages). Logs, the Query Logs
app's database, stats and block list caches are left out.

- Technitium user `backup` (Settings: View + Delete, which the backup API needs; token in
  `op://Docker/Technitium - backup`).
- Encrypted with age to the recipient in `op://Docker/Technitium Backups - age`; the private
  key is only in 1Password.
- Uploaded to R2 bucket `home-ops-technitium-backups` as `dns-01-<UTC time>.zip.age`, with a
  token limited to that bucket (`op://Docker/Cloudflare - R2 - Technitium Backups`).
- After each upload it writes `technitium_backup_last_success_timestamp_seconds` to
  `/var/lib/node-exporter`; `TechnitiumBackupMissing` (warning) fires when that is over 26 h
  old or missing.

Run one now: `sudo docker exec technitium-backup /backup/backup.sh now`.

Restore: download the newest object, `age -d -i <key file> -o backup.zip <object>`, then in
the console Settings → Backup Settings → Restore (or `/api/settings/restore`), choosing the
parts to restore.

## Firewall

The playbook opens SSH, DNS, DHCP and DHCPv6 in the public zone, Technitium's HTTPS API
(53443) only to the other node's address, for clustering, and Kea's HA port (8005)
only to the other node's two addresses: its main one, which the HA traffic actually comes
from, and its Kea address. node-exporter's 9100 is open to everyone, as on nas. Traefik's 80/443 and
netboot.xyz's TFTP (69/udp, dns-01 only) are published by Docker, whose firewalld zone
accepts them; the playbook does not open them.
