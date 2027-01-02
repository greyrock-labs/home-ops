# DNS and DHCP: dns-01 and dns-02

Two NUC13ANHi5s in VLAN 20 that serve DNS and DHCP for the whole house. Both run NixOS,
configured and deployed (comin) from
[nix-config](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/README.md)
(`nixos/modules/dns/`, `nixos/modules/kea/`, `nixos/hosts/dns-01/`, `nixos/hosts/dns-02/`); their install and reinstall are
there too. This file describes what the pair does and the parts that live outside nix-config:
Technitium's settings, NetBox's records, the cluster's DNS names and the alerts. It also describes the BIND servers in the
cluster, which are to replace Technitium for `greyrock.io`.

| Host   | Address    | Kea address | Role                                      |
| ------ | ---------- | ----------- | ----------------------------------------- |
| dns-01 | 10.1.20.23 | 10.1.20.29  | Technitium cluster primary, Kea primary   |
| dns-02 | 10.1.20.25 | 10.1.20.30  | Technitium cluster secondary, Kea standby |

Each host has two addresses: Technitium (DNS, its console and the cluster API) and Caddy on the
first, and Kea on the second, which the DHCP relays send to.

## Services

- **Technitium**: DNS on the host's first address. Its DHCP server stays off; Kea does DHCP. The
  stock `Default` scope does not exist on either node, so there is no scope to enable by mistake. The
  firewall keeps the console's port 5380 closed, so it is reachable only through Caddy at
  `<host>.greyrock.io`. The `admin` password is in `kv/shared/technitium`. Filtering is done by
  Technitium's apps; see "Blocking" below. Outside names are forwarded to resolver-01 and
  resolver-02 over WireGuard (set on dns-01, copied by the cluster); see
  [upstream-dns.md](upstream-dns.md).
- **Caddy**: `*.greyrock.io` from Google Trust Services through deSEC (each host's own
  token and EAB key, `kv/hosts/<host>/desec-caddy` and `google-trust-services-eab-caddy`).
  Serves `<host>.greyrock.io` (the console) and `/hook` only on `<host>-kea-sync` and, on dns-01,
  `dns-01-dns-sync`.
- **Names**: `<host>`, `<host>-kea-sync` and `dns-01-dns-sync` (`greyrock.io`, on each host's first
  address) are declared in nix-config and written by the cluster's Technitium external-dns
  ([platform](../platform.md#gateways-and-routes)).
- **Kea** DHCPv4, bound only to the host's Kea address. dns-01 is the hot-standby primary and
  answers every client; dns-02 takes over if dns-01 stops answering, and the two keep their leases
  in sync over 8005. `kea-sync` builds Kea's config from `kea-base.json` and NetBox; see "Kea DHCP".
- **dns-sync** (dns-01 only): keeps `internal.greyrock.io` in step with NetBox; see "DNS from
  NetBox".
- **Exporters**: node-exporter (9100) and smartctl-exporter (9633), scraped through the
  `node-exporter` and `smartctl-exporter` ScrapeConfigs in
  `kubernetes/apps/observability/kube-prometheus-stack`; comin on 4243.
- dns-01 only: the nightly Technitium backup ("Backups"), the netboot TFTP server ("Network
  boot") and the OpenBao unlocker ("OpenBao unlocker").

Logs are in the journal: `journalctl -u <unit>` with `technitium-dns-server`, `kea-dhcp4-server`,
`kea-sync`, `dns-sync`, `caddy`, `technitium-backup`, `netboot-tftp` or `openbao`. Kea commands go
to its control socket with nix-config's `scripts/kea-command.py` (its docstring has the usage).

## Kea DHCP

Kea serves DHCP for every VLAN; the router has no DHCP servers. The router's and
office-crs309's DHCP relays send each VLAN to both Kea addresses, except VLAN 20: Kea is on
it and hears its broadcasts directly, so it has no relay. Kea is
authoritative, so a client asking to keep a lease Kea does not know gets an answer at once
instead of silence.

`kea-base.json` (nix-config `nixos/modules/kea/`) holds the subnets (pools, lease
times, DNS, NTP, domain, netboot) and the HA setup, but no reservations,
so no MAC addresses are in a repository. Its `MSFT` client class matches Windows clients (vendor
class `MSFT 5.0`) and sends Microsoft's vendor option 43, sub-option 1 = 2, which turns off
NetBIOS over TCP/IP on adapters left at "Default". Its `RUCKUS` class matches Ruckus APs (vendor
class starting `Ruckus`; an AP sends `Ruckus CPE`) and sends option 43, sub-option 3 =
`10.1.99.15,10.1.99.16`, the addresses where an AP looks for its Unleashed master. VLAN 1
(10.1.1.0/24, pool `.100`-`.150`, 10-minute leases) serves only APs that are joining
([wifi-baseline.md](wifi-baseline.md#how-an-ap-joins)). Reservations live only in NetBox: the IP
addresses tagged `dhcp-reservation`, whose comments hold `MAC <mac>; DHCP server <dhcp-vlanNN>`;
the server name picks the subnet through each subnet's `router-dhcp-server` user context. On
VLAN 20 the pool starts at `.100`: everything below is for reservations and static service
addresses, which Kea hands only to the client they are reserved for.

`kea-sync.py` (nix-config `nixos/modules/kea/`, the same on both hosts) writes Kea's full config:
the base, the host's interface and HA name, and the reservations. Kea starts from that file as
soon as its address is on the interface, so once a first sync has written it, a reboot needs neither
NetBox nor OpenBao. `kea-sync` syncs at startup, every 15 minutes, and when NetBox's event rule calls
`https://<host>-kea-sync.greyrock.io/hook` (Caddy, `/hook` only; the body is checked against
NetBox's HMAC signature). A changed config goes through Kea's `config-test` on its Unix control
socket (Kea refuses an HTTP control socket without TLS or authentication) and is then applied
with `config-set`; a rejected config, or NetBox being unreachable, leaves the running config
alone. Secrets come from `kv/hosts/<host>/kea-sync`: `netbox_token` (read-only NetBox token
`kea-sync <host>`) and `webhook_secret` (also set on that host's NetBox webhook,
`kea-sync <host>`).

Edit a reservation in NetBox and both hosts have it within seconds; nothing is committed. For a new device, find its lease on
dns-01 (`sudo grep -i <mac or hostname> /var/lib/kea/kea-leases4.csv`) and add that address; Kea keeps the address it has.

**VLAN 20 hands out no domain.** Talos takes it as a search domain and passes it to every pod, and
`*.internal.greyrock.io` answers NOERROR without records for names that do not exist. glibc then tries the next candidate, but
musl (Alpine) stops at the first NOERROR, so with `ndots:5` a container's `dl-cdn.alpinelinux.org` fails with "no address for
host", which breaks every image build's `apk add`.

Kea does not register names in DNS. A reserved device's name is its NetBox `dns_name`,
which dns-sync puts in Technitium (see "DNS from NetBox").

## DNS from NetBox

NetBox is the record for `internal.greyrock.io`. `dns-sync.py` (nix-config `nixos/modules/dns/`;
dns-01 only, next to the cluster primary; dns-02 gets the changes by zone transfer) gives every
NetBox IP address with a `dns_name` in that zone an A (or AAAA) record, and a PTR in the most
specific reverse zone Technitium holds for the address (`1.10.in-addr.arpa` and
`255.255.10.in-addr.arpa` today; none and a log line if there is no zone). It syncs at startup,
every 15 minutes and on NetBox's signed webhook at `https://dns-01-dns-sync.greyrock.io/hook`, the
same event as kea-sync.

The records it owns carry the comment `netbox`; it adds, changes and deletes only those. A
record without that comment is never touched. A hand-made record that disagrees with NetBox is
logged as a conflict and left alone. NetBox unreachable or returning no names changes nothing,
and a run that would delete more than 20 records skips the deletes and logs why.

It uses an API token of the Technitium user `dns-sync` (`kv/hosts/dns-01/technitium-dns-sync`,
key `token`), which can modify only `internal.greyrock.io` and the reverse zones (a new reverse
zone needs the same grant; zones it cannot see are left out). Its own read-only NetBox token and
webhook secret are `kv/hosts/dns-01/netbox-dns-sync` (`netbox token`, `password`). A dry run by
hand from a nix-config checkout, with your OpenBao login:

```sh
export BAO_ADDR=https://bao.greyrock.io:443
DRY_RUN=1 NETBOX_TOKEN="$(mise x -- bao kv get -mount=kv -field='netbox token' hosts/dns-01/netbox-dns-sync)" \
  TECHNITIUM_TOKEN="$(mise x -- bao kv get -mount=kv -field=token hosts/dns-01/technitium-dns-sync)" \
  TECHNITIUM_URL=https://dns-01.greyrock.io \
  python3 nixos/modules/dns/dns-sync.py
```

## After Technitium first starts

Its DNS service listens on every address by default and cannot be set from the environment.
In **Settings > General > DNS Server Local End Points**, replace the defaults with the
host's first address only (`10.1.20.23:53` on dns-01, `10.1.20.25:53` on dns-02) and save.
Otherwise it also binds the Kea address.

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
`external-dns` (OpenBao `kv/cluster/technitium-external-dns`) has Zones: View and Modify (the
webhook reads zone options, which needs section Modify) and View, Modify and Delete on
`greyrock.io` only, so it cannot touch `internal.greyrock.io`.

## BIND in the cluster

`kubernetes/apps/network/bind/` runs BIND for `greyrock.io` at home, with the same names as Technitium's zone. No client uses it
yet: it is part of the [DNS redesign](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/dns-redesign.md).

| Server | Address | Role |
| --- | --- | --- |
| `bind-primary` | `10.96.0.53`, in the cluster only | Holds the zone on its volume (kopiur backup). Takes updates from the two external-dns instances |
| `bind-secondary-0` | `10.1.25.45` | Transfers the zone from the primary and answers; keeps nothing on disk |
| `bind-secondary-1` | `10.1.25.46` | the same, always on another node |

- **Who may ask.** The network policies admit the cluster (its pods and nodes) and, on port 53, the three DNS nodes of the
  redesign: ns-01 (`10.1.20.34`), ns-02 (`10.1.20.35`) and ns-03 (`10.1.20.36`). None of them is installed yet, and none
  copies the zone: they only ask. Any other client gets no answer, dns-01 and dns-02 included. Both addresses are announced
  by k8s-01, the only node that speaks BGP.
- **Who writes.** `externaldns-bind` (routes and Services, owner `main`) and `externaldns-bind-crd` (`DNSEndpoint`s, owner
  `main-crd`). Each has its own key and leaves the other's records alone, so a name that moves from one to
  the other is only written once its old owner has deleted it. If that owner can't (the name was added to its
  `excludeDomains`), delete the record and its ownership TXT (`k8s.main.a-<name>` or `k8s.main-crd.a-<name>`) from the
  primary by hand. A record that sets no TTL gets 300 s; the ownership TXT records, which only external-dns reads, have 0.
- **When the primary starts**, its init container `zone` compares the volume with the copies in `primary/resources/copies` and
  takes the newest it can reach, so that the serial does not go back. If there is nothing to start from it refuses
  ([Zone `greyrock.io` lost](../runbooks.md#zone-greyrockio-lost)). `bind/test_zone_init.py` tests it; with
  `BIND_IMAGE=docker.io/internetsystemsconsortium/bind9:9.20` it uses the real BIND tools.
- **Who copies.** Only the secondaries, from the primary, and the primary from them when it starts.
- **Metrics** come from a bind-exporter beside each BIND.

Every key is a TSIG key (`hmac-sha256`). Its name is part of the BIND configuration, so it is revoked there:

| Name at the issuer | Issuer | Stored at (OpenBao) | Used by |
| --- | --- | --- | --- |
| `external-dns` | `bind-primary` | `kv/cluster/bind-external-dns#secret` | `externaldns-bind`, to read and update the zone |
| `external-dns-crd` | `bind-primary` | `kv/cluster/bind-external-dns-crd#secret` | `externaldns-bind-crd`, to read and update the zone |
| `cluster-transfer` | `bind-primary` | `kv/cluster/bind-transfer#secret` | zone transfers and notifies between the primary and its secondaries |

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
from 10.255.0.1, because the router sends such questions to dns-01 in its own name
([DNS](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/gateway.md)). Blocked names answer NXDOMAIN with a 120-second TTL; a
TXT query for a blocked name reports the group and list that blocked it.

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
driver). dns-01's `netboot-tftp` (dnsmasq with TFTP only, `--tftp-single-port`, on
10.1.20.23:69/udp) serves that one file, the netboot.xyz release's, from nix-config's
`pkgs/netbootxyz-snponly`; the menus and installers then load from `boot.netboot.xyz` over
HTTPS. There is no netboot.xyz web UI and no other boot file.

Kea's `HTTPClient` class answers UEFI HTTP boot (vendor class starting `HTTPClient`) with
vendor class `HTTPClient` and the boot file `http://boot.netboot.xyz/ipxe/netboot.xyz-snponly.efi`, so a
machine that can boot over HTTP needs no TFTP. A class's boot file overrides the subnet's.
Machines without HTTP boot, such as tailscale-exit-01's Supermicro board, use PXE.

Test the boot file from any VLAN 10 or 20 host (binary mode: tftp-hpa's default netascii mode
changes the bytes):

```sh
nix shell nixpkgs#tftp-hpa -c tftp -m binary 10.1.20.23 -c get netboot.xyz-snponly.efi
```

## Backups

dns-02 is a cluster copy, not a backup: a bad change or a broken zone reaches it too. So
`technitium-backup` on dns-01 takes a Technitium backup every night at 08:15 UTC (a systemd
timer): settings, auth (users, tokens, permissions), cluster config, web service settings, zones,
allowed and blocked zones and apps (about 35 MB, mostly the apps' own packages). Logs, the Query
Logs app's database, stats and block list caches are left out.

- Technitium user `backup` (Settings: View + Delete, which the backup API needs; token in
  `kv/hosts/dns-01/technitium-backup`).
- Encrypted with age to the recipient in `kv/hosts/dns-01/technitium-backups-age`; the private
  key is only in 1Password (`OpenBao/Technitium Backups - age`).
- Uploaded to B2 bucket `home-ops-technitium-backups` as `dns-01-<UTC time>.zip.age`, with a
  key limited to that bucket (`kv/hosts/dns-01/backblaze-b2-technitium-backups`). B2 keeps it for
  [30 days](../backups/README.md#lifecycle-rules-and-keys).
- After each upload it writes `technitium_backup_last_success_timestamp_seconds` to
  `/var/lib/node-exporter`, which node-exporter's textfile collector reads;
  `TechnitiumBackupMissing` (warning) fires when that is over 26 h old or missing.

Run one now: `ssh dns-01.internal.greyrock.io sudo systemctl start technitium-backup`.

Restore: download the newest object, `age -d -i <key file> -o backup.zip <object>`, then in
the console Settings → Backup Settings → Restore (or `/api/settings/restore`), choosing the
parts to restore.

## OpenBao unlocker

A small OpenBao on dns-01 that does one thing: hold the transit key `nas-unseal`, with which the
NAS OpenBao unseals itself (`seal "transit"`,
[scripts/openbao/README.md](../../scripts/openbao/README.md#design)). The unlocker unseals itself
with OpenBao's built-in `static` seal from a key encrypted to dns-01's TPM, so after a power cut it comes up
on its own and the NAS unseals through it, with nothing outside the house involved.

- **Service:** nixpkgs' `services.openbao` (unit `openbao`; nix-config
  `nixos/modules/dns/openbao-unseal.nix`), Raft storage in `/var/lib/private/openbao`. It reads
  nothing from the NAS OpenBao.
- **Network:** the API listens with TLS on `10.1.20.23:8200`, admitted only from the NAS
  (`10.1.20.12`, its VLAN 20 address); the seal connects by address, so unsealing needs no DNS.
  A second listener on `10.1.20.23:9201` serves only `/v1/sys/metrics` (unauthenticated, plain
  HTTP), admitted only from the cluster nodes; the API listener refuses metrics. Raft, one node,
  binds cluster ports 8201 and 9202, which stay closed.
- **Files:** in `/var/lib/openbao-unseal/` (root only), the static key and the TLS key only as
  `.cred` files encrypted to dns-01's TPM, which systemd decrypts for the service, and `tls.crt`.
  The disk alone therefore does not open the unlocker. Their originals are documents in the owner's
  1Password vault `OpenBao`, which no service account reads. Making the files, replacing the static
  key and what to do after a TPM or mainboard change: [nix-config](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/README.md#openbao-unlocker-keys).
  A changed file needs `systemctl restart openbao`, which reads them only at start.
- **TLS:** a private CA (20 years) signs the certificate (10 years; SANs
  `dns-01.internal.greyrock.io` and `10.1.20.23`). The NAS OpenBao pins that CA. Making and
  re-issuing them, and every break-glass item: [scripts/openbao/README.md](../../scripts/openbao/README.md).
- **Inside:** one recovery key and the root token (break-glass), the `transit` engine with
  `nas-unseal` (exportable, plaintext backup allowed; its backup is in break-glass), the
  `nas-unseal` policy and one orphan periodic token (`768h`) with it, which the NAS seal uses
  and renews.
- **Health:** on dns-01:

  ```sh
  bao status -address=https://10.1.20.23:8200 -tls-skip-verify
  ```

  `Sealed false`; `OpenBaoSealed` alerts on `vault_core_unsealed{openbao="unlocker"}`.
- **If dns-01 is lost:** a new unlocker on any host the NAS reaches restores `nas-unseal` from
  the break-glass backup and gets a new seal token; the NAS seal config's address and token
  change. No secret is lost.

## Secrets

Each host's OpenBao Agent (`openbao-agent-host`) logs in with the host's AppRole (`dns-01`,
`dns-02`), bound to its first address, and renders the services' secrets to `/run/secrets/`. Its
policy `host-<host>` grants only `kv/hosts/<host>/*`: both hosts are `[]` in
[scripts/openbao/nixos_hosts.yaml](../../scripts/openbao/nixos_hosts.yaml) (nix-config
`docs/servers/README.md`, "Secrets").
