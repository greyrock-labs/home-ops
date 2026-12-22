# dns-01 (and its partner dns-02)

Two NUC13ANHi5s in VLAN 20 that replace Control D and the RB5009's DNS and DHCP. dns-01 runs
Fedora IoT, is configured by `ansible/dns/playbook.yaml` and deploys `docker/dns-01` with doco-cd.
dns-02 runs NixOS with the same services (Technitium, Kea with kea-sync, Caddy in place of Traefik,
no dexd), configured and deployed from [nix-config](https://git.greyrock.io/greyrock-labs/nix-config/src/branch/main/docs/servers/README.md); this file describes dns-01 and what the pair shares.

| Host   | Address    | Kea address | Role                                      |
| ------ | ---------- | ----------- | ----------------------------------------- |
| dns-01 | 10.1.20.23 | 10.1.20.29  | Technitium cluster primary, Kea primary   |
| dns-02 | 10.1.20.25 | 10.1.20.30  | Technitium cluster secondary, Kea standby |

Each host has two addresses: Technitium (DNS, its console and the cluster API) and Traefik
(Caddy on dns-02) on the first, and Kea on the second, which the DHCP relays send to.

## Stacks

- `01-traefik`: `*.greyrock.io` from Google Trust Services through Cloudflare DNS
  (the host's own token in `kv/hosts/<host>/cloudflare-traefik`; the host's EAB key in
  `kv/hosts/<host>/google-trust-services-eab`), listening on the host's first address. Routes
  `<host>.greyrock.io` to the Technitium console. The routers are labels on
  the Traefik container (services stay in its file configs), so dexd can read them.
- `02-technitium`: host networking, binding the host's first address. Its DHCP server stays
  off; Kea does DHCP. The stock `Default` scope was deleted on both nodes, so there is no
  scope to enable by mistake. The console listens on the first address only, and the firewall keeps 5380 closed, so it
  is only reachable through Traefik. The admin password is in `kv/shared/technitium`. The
  environment settings apply only on the first start. A `dns-sync` container keeps
  `internal.greyrock.io` in step with NetBox; see "DNS from NetBox" below. Filtering is done
  by Technitium's apps; see "Blocking" below.
  Outside names are forwarded to resolver-01 and resolver-02 over WireGuard (set on dns-01, copied by
  the cluster); see [docs/network/upstream-dns.md](../../docs/network/upstream-dns.md).
- `03-dexd`: creates this host's `greyrock.io` service records (`<host>`, `<host>-dns-sync`,
  `<host>-kea-sync`) from Traefik's `Host()` labels, pointing at the host's first address. Each DNS
  host runs its own (`TXT_OWNER=dexd-<host>`), each with its own API token `dexd-<host>` of the
  Technitium user `dexd` (`kv/hosts/<host>/technitium-dexd`, key `token`) against dns-01's API, whose name is
  pinned in the container to dns-01's Traefik (10.1.20.23) because it is one of the records dexd
  creates. dns-02 has no dexd: its names (`dns-02`, `dns-02-kea-sync`) come from the DNSEndpoint
  `dns-hosts` (`kubernetes/apps/network/external-dns/technitium/`). dns-01's three names are in that
  DNSEndpoint too, ahead of its NixOS install, which stops dexd and hands the records to external-dns
  (nix-config `docs/servers/README.md`, dns-01 "Install (step 23)", step 4).
- `05-kea`: Kea DHCPv4, host networking, bound only to the host's Kea address. dns-01 is
  the hot-standby primary and answers every client; dns-02 takes over if dns-01 stops
  answering, and the two keep their leases in sync over 8005. A `kea-sync` container builds
  Kea's config from `kea-base.json` and NetBox; see "Kea DHCP" below (dns-02 runs the same script as
  a systemd service).
- `06-exporters`: node-exporter (host network, 9100) and smartctl-exporter (9633), the same
  as nas's (dns-02 runs both as NixOS services). Prometheus scrapes both hosts through the `node-exporter` and
  `smartctl-exporter` ScrapeConfigs in `kubernetes/apps/observability/kube-prometheus-stack`.
  On dns-01 node-exporter's textfile collector also reads `/var/lib/node-exporter`.
- `07-backup` (dns-01 only): nightly encrypted Technitium backup to R2; see "Backups" below.
- `08-netbootxyz` (dns-01 only): netboot.xyz for PXE clients; see "Network boot" below.
- `09-openbao-unseal` (dns-01 only): the OpenBao unlocker; see "OpenBao unlocker" below.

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

`kea-sync.py` (the same on both hosts; dns-02's copy is in nix-config) writes Kea's full config into the shared `config`
volume: the base, the host's interface and HA name, and the reservations. Kea starts only
once that file exists. It syncs at startup, every 15 minutes, and when NetBox's event rule
calls `https://<host>-kea-sync.greyrock.io/hook` (Traefik, `/hook` only; the body is
checked against NetBox's HMAC signature). A changed config goes through Kea's `config-test`
on its Unix control socket (the shared `control` volume; Kea refuses an HTTP control socket
without TLS or authentication) and is then reloaded with `config-reload`; a rejected config,
or NetBox being unreachable, leaves the running config alone. Secrets come from
`kv/hosts/<host>/kea-sync`: `netbox_token` (read-only NetBox token
`kea-sync <host>`) and `webhook_secret` (also set on that host's NetBox webhook,
`kea-sync <host>`). Its log: `docker logs kea-sync`.

Edit a reservation in NetBox and both hosts have it within seconds; nothing is committed.

Kea does not register names in DNS. A reserved device's name is its NetBox `dns_name`,
which dns-sync puts in Technitium (see "DNS from NetBox").

## DNS from NetBox

NetBox is the record for `internal.greyrock.io`. `02-technitium/dns-sync.py` (dns-01 only,
next to the cluster primary; dns-02 gets the changes by zone transfer) gives every NetBox IP
address with a `dns_name` in that zone an A (or AAAA) record, and a PTR in the most specific
reverse zone Technitium holds for the address (`1.10.in-addr.arpa` and
`255.255.10.in-addr.arpa` today; none and a log line if there is no zone). It syncs at startup, every 15 minutes and on NetBox's signed webhook at
`https://dns-01-dns-sync.greyrock.io/hook`, the same event as kea-sync.

The records it owns carry the comment `netbox`; it adds, changes and deletes only those. A
record without that comment is never touched: the `technitium-*`, `kea-sync-*`
and `dns-sync-*` service names belong to dexd (ownership TXT records). A hand-made record that disagrees with NetBox is logged as a conflict and left alone.
NetBox unreachable or returning no names changes nothing, and a run that would delete more
than 20 records skips the deletes and logs why.

It uses an API token of the Technitium user `dns-sync` (`kv/hosts/dns-01/technitium-dns-sync`,
key `token`), which can
modify only `internal.greyrock.io` and the reverse zones (a new reverse zone needs the same
grant; zones it cannot see are left out). Its own read-only NetBox token and webhook secret are
`kv/hosts/dns-01/netbox-dns-sync` (`netbox token`, `password`). Its log: `docker logs dns-sync`. A dry run by hand, with your OpenBao login:

```sh
export BAO_ADDR=https://bao.greyrock.io:443
DRY_RUN=1 NETBOX_TOKEN="$(mise x -- bao kv get -mount=kv -field='netbox token' hosts/dns-01/netbox-dns-sync)" \
  TECHNITIUM_TOKEN="$(mise x -- bao kv get -mount=kv -field=token hosts/dns-01/technitium-dns-sync)" \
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
`external-dns` (OpenBao `kv/cluster/technitium-external-dns`) has Zones: View and Modify (the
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

Kea's `HTTPClient` class answers UEFI HTTP boot (vendor class starting `HTTPClient`) with
vendor class `HTTPClient` and the boot file `http://boot.netboot.xyz/ipxe/netboot.xyz-snponly.efi`, so a
machine that can boot over HTTP needs no TFTP. A class's boot file overrides the subnet's.
Machines without HTTP boot, such as tailscale-exit-01's Supermicro board, use PXE.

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
  `kv/hosts/dns-01/technitium-backup`).
- Encrypted with age to the recipient in `kv/hosts/dns-01/technitium-backups-age`; the private
  key is only in 1Password (`OpenBao/Technitium Backups - age`).
- Uploaded to R2 bucket `home-ops-technitium-backups` as `dns-01-<UTC time>.zip.age`, with a
  token limited to that bucket (`kv/hosts/dns-01/cloudflare-r2-technitium-backups`).
- After each upload it writes `technitium_backup_last_success_timestamp_seconds` to
  `/var/lib/node-exporter`; `TechnitiumBackupMissing` (warning) fires when that is over 26 h
  old or missing.

Run one now: `sudo docker exec technitium-backup /backup/backup.sh now`.

Restore: download the newest object, `age -d -i <key file> -o backup.zip <object>`, then in
the console Settings → Backup Settings → Restore (or `/api/settings/restore`), choosing the
parts to restore.

## OpenBao unlocker

A small OpenBao that does one thing: hold the transit key `nas-unseal`, with which the NAS
OpenBao unseals itself (`seal "transit"`, [scripts/openbao/README.md](../../scripts/openbao/README.md#design)). The unlocker unseals itself with
OpenBao's built-in `static` seal from a key file on this host, so after a power cut it comes up
on its own and the NAS unseals through it, with nothing outside the house involved.

- **Stack:** `09-openbao-unseal/openbao-unseal.yaml` and `config.hcl`. It is deployed by its
  own document (`name: openbao-unseal`) in `.doco-cd.yaml`; the compose file's name is not a
  default one, so auto-discovery skips the directory and the stack inherits none of the
  base document's external secrets. It reads nothing from OpenBao at deploy time.
- **Network:** host networking, like Technitium and Kea, so firewalld's public zone applies
  (a port Docker publishes would be open to everyone). The API listens with TLS on
  `10.1.20.23:8200`, admitted only from the NAS (`10.1.20.12`, its VLAN 20 address); the
  seal connects by address, so unsealing needs no DNS. A second listener on `10.1.20.23:9201`
  serves only `/v1/sys/metrics` (unauthenticated, plain HTTP), admitted only from the cluster
  node (`10.1.20.10`); the API listener refuses metrics. Raft, one node, binds cluster ports
  8201 and 9202, which stay closed.
- **Files**, placed by `ansible/dns/playbook.yaml` (tag `openbao-unseal`, dns-01 only) in
  `/var/opt/openbao-unseal`, owned by the image's `openbao` user (uid 100): `static.key`,
  `tls.crt` and `tls.key`, from documents in the owner's 1Password vault `OpenBao`, which no
  service account reads, so each `op` call in the run prompts. The playbook restarts the
  unlocker when they change. A `--tags openbao-unseal` run reads nothing from the NAS OpenBao,
  so it works while that is down.
- **TLS:** a private CA (20 years) signs the certificate (10 years; SANs
  `dns-01.internal.greyrock.io` and `10.1.20.23`). The NAS OpenBao pins that CA. Making and
  re-issuing them, and every break-glass item: [scripts/openbao/README.md](../../scripts/openbao/README.md).
- **Inside:** one recovery key and the root token (break-glass), the `transit` engine with
  `nas-unseal` (exportable, plaintext backup allowed; its backup is in break-glass), the
  `nas-unseal` policy and one orphan periodic token (`768h`) with it, which the NAS seal uses
  and renews.
- **Health:** `docker ps` shows the container healthy only when it is unsealed
  (`bao status`). From the host:

  ```sh
  sudo docker exec openbao-unseal bao status -address=https://10.1.20.23:8200 -tls-skip-verify
  ```

- **If dns-01 is lost:** a new unlocker on any host the NAS reaches restores `nas-unseal` from
  the break-glass backup and gets a new seal token; the NAS seal config's address and token
  change. No secret is lost.

## doco-cd and OpenBao

Each host's doco-cd reads the stacks' external secrets from the NAS OpenBao
(`SECRET_PROVIDER: openbao`). References in a host's `.doco-cd.yaml` are
`kv:kv:<path>:<key>`; its policy `host-<host>`
(`scripts/openbao/policies/`, generated by `scripts/openbao/host_policies.py`) reads
`kv/hosts/<host>/*` and each other path they name (`kv/shared/technitium`). dns-02's OpenBao Agent reads
only `kv/hosts/dns-02/*`; its policy comes from `scripts/openbao/nixos_hosts.yaml`. A new secret is
written to its path in OpenBao first, then referenced; after changing `external_secrets`, run
`host_policies.py` and apply the policy (`scripts/openbao/README.md`).

- **Token:** doco-cd's provider takes only a token file, re-read on every call. An OpenBao Agent
  beside it in its own stack (`.doco-cd/docker-compose.app.yaml`, container
  `doco-cd-openbao-agent`) logs in with the host's AppRole and keeps the token current in
  `/var/opt/doco-cd/openbao-token`. doco-cd waits for the agent to be healthy (the file exists);
  a token left from an earlier run counts, so doco-cd starts while OpenBao is down and resolves
  secrets once it is back.
- **AppRole:** its `role_id` and `secret_id` (no TTL) live in `kv/admin/approle/<host>` and in
  `/var/opt/doco-cd/openbao-approle` (uid 100, 0400). The playbook makes the `secret_id` on its
  first run and stores both there; later runs, a reinstall included, reuse them. It runs with
  the owner's OpenBao login (`BAO_TOKEN` or `~/.vault-token`):

  ```sh
  ansible-playbook -i ansible/dns/inventory.yaml ansible/dns/playbook.yaml -l <host> --tags openbao-agent
  ```

- **Address:** the `secret_id` and its tokens are bound to the host's first address
  (`10.1.20.23` for dns-01; dns-02's, `10.1.20.25`, was minted at its NixOS install). Requests from the `doco-cd_default` bridge
  leave masqueraded to it (measured from the audit log), so doco-cd and the agent stay on the
  bridge network.
- **A provider change** cannot happen in a poll (the old provider would read the new
  references), so it is applied by stopping doco-cd, merging, then running the playbook with
  `--tags doco-cd`, which starts the new one.

## Firewall

The playbook opens SSH, DNS, DHCP and DHCPv6 in the public zone, Technitium's HTTPS API
(53443) only to the other node's address, for clustering, and Kea's HA port (8005)
only to the other node's two addresses: its main one, which the HA traffic actually comes
from, and its Kea address. On dns-01 the OpenBao unlocker's API (8200) is open only to the NAS
and its metrics listener (9201) only to the cluster node. node-exporter's 9100 is open to everyone, as on nas. Traefik's 80/443 and
netboot.xyz's TFTP (69/udp, dns-01 only) are published by Docker, whose firewalld zone accepts them; the playbook does not open them.

## SSH

The playbook's `ssh` tag, run last, disables root and password logins and allows only
post-quantum key exchange. The bootstrap run as root leaves it out.

## Reinstall

Warning: a reinstall wipes the disk. dns-02 serves DNS and DHCP alone until the playbook and the
Technitium restore are done. dns-02 runs NixOS and is reinstalled from nix-config, not this way;
"Reinstall dns-01" below lists what dns-01 adds to these steps.

Before you start, create a new Google Trust Services EAB key (the account it binds to is lost
with Traefik's data volume). It stores the key in OpenBao, which the host reads ("doco-cd and OpenBao")
(fish, with your OpenBao login; the values go over stdin):

```sh
set -l j (gcloud publicca external-account-keys create --project grey-rock-labs --format=json 2>/dev/null | string collect); and echo $j | jq -e '{kid: .keyId, hmac: .b64MacKey}' | env BAO_ADDR=https://bao.greyrock.io:443 mise x -- bao kv put -mount=kv hosts/dns-01/google-trust-services-eab - >/dev/null; set -e j
```

It writes a new version only when `gcloud` succeeded and both values are present (`jq -e` fails on a
missing one), so a failed key creation leaves the old version current; `2>/dev/null` keeps the key gcloud
also prints on stderr off the terminal.

The playbook runs with your OpenBao login and reuses the host's AppRole credentials.

The NUC installs over UEFI HTTP boot, with no ISO: Kea's `HTTPClient` class sends it
netboot.xyz (see "Network boot"), and the other host's Kea answers. netboot.xyz's Fedora
installer is only the environment that runs `bootc install to-disk`; nothing is installed
through Anaconda.

1. In the NUC's firmware, turn on UEFI HTTP boot and turn off Secure Boot (netboot.xyz is
   unsigned). Boot it from the network.
2. mirrors.kernel.org, netboot.xyz's Fedora mirror, is slow. In netboot.xyz's menu open
   **iPXE shell** and type:

   ```text
   set fedora_mirror http://mirrors.rit.edu
   set fedora_base_dir fedora/fedora/linux
   exit
   ```

   Then choose Linux Network Installs, Fedora, 44, Server, text install.
3. When Anaconda's text menu shows, leave it and open its shell (Ctrl+B, then 2). The
   installer has no `sshd_config`, so start sshd with a minimal one, after putting your public
   key in `/root/.ssh/authorized_keys` (for example with `curl` from a workstation):

   ```sh
   printf 'PermitRootLogin prohibit-password\nPasswordAuthentication no\nAuthorizedKeysFile .ssh/authorized_keys\n' > /tmp/sshd_config && /usr/sbin/sshd -f /tmp/sshd_config -t && /usr/sbin/sshd -f /tmp/sshd_config
   ```

   Read the interface name (`ip -br link`) and serial
   (`cat /sys/class/dmi/id/product_serial`) for NetBox and `dns_lan_interface`.
4. Over SSH, as root, install Fedora IoT on the disk. Container storage goes on a tmpfs
   (overlay cannot stack on the installer's overlay root), and the container uses the host's
   network (the installer cannot set up podman's):

   ```sh
   cp /root/.ssh/authorized_keys /tmp/keys
   mount -t tmpfs -o size=16G tmpfs /var/lib/containers
   podman pull quay.io/fedora/fedora-iot:44
   podman run --rm --privileged --pid=host --network=host -v /var/lib/containers:/var/lib/containers \
     -v /dev:/dev -v /tmp/keys:/keys:ro --security-opt label=type:unconfined_t \
     quay.io/fedora/fedora-iot:44 \
     bootc install to-disk --wipe --filesystem xfs --root-ssh-authorized-keys /keys /dev/sda
   ```

5. In NetBox, put the new MAC address in the comment of the host's reservation (10.1.20.23).
   Then, on the other host, delete the installer's lease and the host's old one
   (`lease4-del` on Kea's control socket), and reboot the NUC from the installer.
6. On your workstation, remove the old host key, then run the bootstrap part of the playbook
   as root. It creates `todd`, layers the packages and reboots once, and sets the static
   addresses and the firewall.

   ```sh
   ssh-keygen -R dns-01.internal.greyrock.io
   ansible-playbook -i ansible/dns/inventory.yaml ansible/dns/playbook.yaml -e ansible_user=root --tags users,system,packages,updates,network,firewall
   ```

7. Run the full playbook. It connects as `todd` and starts doco-cd, which deploys the stacks.

   ```sh
   ansible-playbook -i ansible/dns/inventory.yaml ansible/dns/playbook.yaml
   ```

8. Apply "After Technitium first starts" above, if the restore below did not bring those settings back.

### Reinstall dns-01

dns-01 is the Technitium cluster primary and holds the primary zones, and its Kea is the HA
primary, so its reinstall adds these steps (done this way on 2026-12-12):

- **Before the wipe**, take a full Technitium backup through dns-01's API as `admin`
  (`/api/settings/backup` with `authConfig`, `clusterConfig`, `webServiceSettings`,
  `dnsSettings`, `logSettings`, `zones`, `allowedZones`, `blockedZones` and `apps`) and keep
  it off the host. After the full playbook, as soon as Technitium's API answers on
  `10.1.20.23:5380` (from the host itself; the firewall keeps 5380 closed), restore it with
  `/api/settings/restore` (the same parts, `deleteExistingFiles=true`) before anything else
  configures it. dns-01 comes back as the same primary with its zones, users, tokens and apps,
  and dns-02 shows it Connected without a new join.
- **dns-02's Kea does not take over on its own** when dns-01 goes off: a hot-standby partner
  waits for more than `max-unacked-clients` (5) unanswered clients. Send it
  `ha-maintenance-start`; with dns-01 offline it goes straight to `partner-down`. Its kea-sync
  reloads Kea's config every 15 minutes, and each reload puts HA back to `waiting`, which
  serves no one, so stop it for the install (`sudo systemctl stop kea-sync`; Kea keeps running and
  `/run/kea` stays) and start it again once dns-01's Kea runs; the two then negotiate and sync their
  leases. dns-02 has no python3 on the system: send Kea commands with nix-config's
  `scripts/kea-command.py`, from a nix-config checkout:

  ```sh
  ssh dns-02.internal.greyrock.io sudo nix shell nixpkgs#python3 -c python3 - ha-maintenance-start < scripts/kea-command.py
  ```

- **HTTP boot needs a DNS server that answers.** VLAN 20 lists 10.1.20.23 first, and with
  dns-01 off the NUC's HTTP boot hangs after "Station IP address". For the install, put
  10.1.20.25 first in dns-02's running Kea (`config-get`, change VLAN 20's
  `domain-name-servers`, `config-test`, `config-set`, then `ha-maintenance-start` again, as the
  new config resets HA); kea-sync's next write, once it is started again, restores the repo's order.
- **doco-cd resolves every secret before it deploys anything**, and dns-01's dexd token can
  only be made on the restored Technitium. If `kv/hosts/dns-01/technitium-dexd` has no
  `token`, write a placeholder there first; after the restore, make the token (user `dexd`, name
  `dexd-dns-01`), write it to `token` (a new version), and restart doco-cd.
- After the install, put the new MAC in 10.1.20.23's reservation in NetBox. dns-02's stopped
  kea-sync misses the webhook: start it so it writes the reservation and reloads Kea, send
  `ha-maintenance-start` again, stop kea-sync again, and delete the installer's lease (`lease4-del`)
  before rebooting the NUC.
