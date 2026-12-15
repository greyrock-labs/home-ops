# Plan: back from NixOS, Fedora IoT on the kept hosts

The hosts moved to NixOS (`greyrock-labs/nix-config`) come back to this repository. The NixOS
setup worked, but nixpkgs lags upstream releases, and a host that runs containers anyway is as well
served by Docker here or by the cluster. Forgejo and its runner return to the cluster; the other
hosts run Fedora IoT, managed by Ansible and doco-cd as before. nix-config is not maintained.

This plan is deleted when its last item is done.

## Current state

- **Done:** this plan (#1414); public-edge on Fedora IoT and Docker (#1415, #1416), checked;
  resolver-02 on Fedora IoT and Docker (#1418, #1419), checked; resolver-01 on Fedora IoT and
  Docker (#1424, #1425), checked; dns-02 on Fedora IoT and Docker on the third NUC13 (#1428),
  checked; dns-01 on Fedora IoT and Docker on `builder` (#1433, #1434), checked; the resolvers'
  Gatus on the Watchdog heartbeat (#1461), tested. Forgejo back on
  the cluster with `forge`'s database and repositories (#1439, #1440), checked; Forgejo on `forge`
  stopped with its mirrors off, then powered off in step 9. Forgejo runner back on the cluster (#1444),
  checked. tailscale-exit-01 on Fedora IoT and Docker with its Tailscale identity (#1465, #1466),
  checked. Cleanup (step 9): `forge` off and out of NetBox with the NUC5s, the NixOS-only rule,
  services, names and records removed, checked. Scrypted off the Mac mini (step 11):
  `scrypted-worker` on Fedora IoT with OpenVINO on its NPU (#1521 and this follow-up), checked
  without a person detection. fluxer on Fedora IoT with its tunnel for node-exporter and its data
  restored from R2 (#1524, #1525), checked.
- **In flight:** nothing.
- **Next step:** this plan deleted (step 11's last item).
- **Open questions for the owner:** none.

## How the work runs

- In reverse order of the move, one host at a time. A host keeps running NixOS until its own step.
- A host comes back by restoring what its removal PR deleted, then changing it for Fedora IoT.
- Its secrets come back from 1Password's deleted items or earlier item versions, where the move
  deleted them. Each step lists them.
- Each step updates NetBox in the same task, and states every live change before making it.
- Fedora IoT follows the conversion in
  [bjw-s-labs/home-ops](https://github.com/bjw-s-labs/home-ops/commit/3c2f1be12a2d9c474c86863b5b88067f436c1b76)
  (`ansible/icarus`): a one-time `convert.yaml` that runs `bootc install to-existing-root`, and a
  playbook that can be run again at any time. Updates are staged daily and booted by a weekly
  reboot, with greenboot to roll back. Docker comes from `moby-engine`, and dockerd starts without
  SELinux so containers can read the journal. The CrowdSec firewall bouncer runs as a container.
  public-edge keeps SSH on 22222; every other host keeps it on 22.
- Every VPS's Gatus takes a heartbeat from Alertmanager's Watchdog, as public-edge's does, in
  place of its own check of the tunnel to home. It needs the VPS's `status-<host>.greyrock.io`
  to resolve to the host.
- Every host runs node-exporter, scraped by Prometheus (over the tunnel on a VPS);
  smartctl-exporter runs on the home machines only, never on a VPS, whose disks are virtual. The
  old playbooks missed this, fluxer included.

## Lessons from the NixOS setup

Built into each host's step:

- **CrowdSec must read logs, not only run.** On Debian, public-edge's CrowdSec container read no
  log lines, so the sshd scenarios and `custom/gafam-asn` never fired. Under NixOS, CrowdSec ran on
  the host and read them. The container needs the `-debian` image (Alpine has no journalctl), the
  host's `/etc/machine-id`, its acquisition file directly in `acquis.d` (not a subdirectory),
  dockerd without SELinux, and the filter on `sshd.service`, Fedora's unit name.
  Each host's checks include `cscli metrics show acquisition` showing lines read for every source.
- **`custom/gafam-asn` runs on every VPS's CrowdSec** (public-edge, resolver-01, resolver-02,
  fluxer), not only public-edge: more hosts see more of the networks it bans.
- **public-edge resolves names when home is down.** CrowdSec's LAPI (`crowdsec-lapi.greyrock.io`)
  and Pushover must resolve without home, and the LAPI name must get its public answer
  (public-edge, then `envoy-external`), not home's `10.1.25.41`, which the tunnel does not carry.
- **Real client addresses reach Envoy.** After public-edge comes back, Envoy's access log shows
  outside addresses, not the tunnel's.
- **A rebuilt Caddy needs a new EAB key.** A Google Trust Services EAB key binds to the first
  ACME account registered with it, and that account lives in Caddy's data volume, so a reinstall
  needs a new key (`gcloud publicca external-account-keys create --project grey-rock-labs`).
  caddy-l4's own names get their certificates through TLS-ALPN: its HTTP server answers 400 to
  the PROXY header on port 80, so HTTP-01 fails first.
- **bootc over a running system:** NixOS needed `podman` on the standard `PATH`, a plain
  `/etc/fstab` file, and its `root=fstab` kernel argument replaced by `root=UUID=` in the new
  boot entry; bootc's final SELinux relabel fails there, so `/boot` and injected files were
  labeled with `setfiles` before the reboot.
- **A reinstall leaves the installer's DHCP lease holding the host's reservation.** At home, after
  a reinstall, delete the installer's lease and the host's old one in Kea.

## Steps

### 0. This plan

- [x] This plan, and the restored `add-docker-app` skill — #1414

### 1. public-edge

Restore from #1409. On Fedora IoT 44 `/opt` is read-only (part of the image), so doco-cd and
geo-block live in `/var/opt`. The closest host to bjw-s's `icarus`. RackNerd offers no Fedora IoT: install
Fedora from its panel and convert, or install from an ISO.

- [x] `ansible/public-edge` and `docker/public-edge` restored for Fedora IoT; sshd on 22222; the
      `public-edge` rows of the add-docker-app skill restored — #1415, #1416
- [x] Secrets: a new doco-cd service account and `Infrastructure/1Password - Doco-CD - public-edge`
      token; `Docker/Google Trust Services - EAB` fields `public-edge kid` and `public-edge hmac`;
      `Infrastructure - Automation/CrowdSec` and `Gatus` fields as listed in `.doco-cd.yaml`
      — new service account (reads `Docker`, `Infrastructure - Automation`); a new EAB key
- [x] Installed, converted and checked (public names, Gatus and heartbeat, CrowdSec reading
      logs, bouncer, geo-block, tunnel, node-exporter scrape) — 2026-12-12, public names dark
      09:52–10:03; all names 200 with valid certificates; Gatus 8/8 with heartbeat; CrowdSec
      reads sshd (lines parsed) as machine `public-edge`, bouncer 16,837 decisions; 23,458
      networks geo-blocked; tunnel handshake; `up` 1; Envoy logs outside addresses
- [x] NetBox: the device's platform and interfaces as before the move — interfaces renamed
      (`ens3`, `public-edge`); NetBox has no Fedora platform to set

### 2. resolver-02, 3. resolver-01

Restore from #1406 (`ansible/dns-upstream`) and #1405.

resolver-01, from what resolver-02 showed:

- `docker/resolver-01` is `docker/resolver-02` with the host's own values: name, tunnel
  `10.254.53.2` (router side `10.254.53.1`, the Gatus ping target), `AGENT_USERNAME`, dexd's
  `TXT_OWNER` and `DEFAULT_TARGET`, and New York in its README. Its inventory entry comes from
  before #1405 (port 51831, `resolver-01 - Wireguard - MikroTik`), and its network file
  `templates/resolver-01.nmconnection` holds the address and gateway read from the running host.
- Its updates reboot on Sundays like resolver-02's; give the two hosts different times, so
  home never loses both resolvers at once.
- Secrets as for resolver-02: the deleted Docker items restored from Recently Deleted, but the
  dexd token is new (dns-01's Technitium, user `dexd`, token `dexd-resolver-01`), and so are the
  Cloudflare token (the owner makes it), the EAB key, the doco-cd service account and the
  `Doco-CD` fields (new values: restoring an older version of that item would drop fields
  added since).
- office-gw, over SSH with `[find …]`: the dexd rule `upstream dns: resolver-01 dexd to dns-01
  Technitium API` (TCP 443 to 10.1.20.23) above `upstream dns: drop new from wg-resolver-01`;
  after the install, the resolver-01 attic rule, the `10.254.53.129` route and that address in
  the `resolver-01` peer removed.
- The Reinstall's step 2 runs in a root shell. The install itself needs no approval at each step.

- [x] resolver-02 restored, installed and checked — #1418, #1419; installed 2026-12-12, home DNS
      on resolver-01 alone 10:47–11:00. `dns_upstream` and `wg_upstream` probes up, `up` 1;
      public-edge's open-resolver checks green; GTS certificate; CrowdSec reads sshd (lines
      parsed) as machine `resolver-02`, bouncer 16,852 decisions; 19,991 networks geo-blocked.
      Until dns-01 is back on Traefik (step 5), dexd cannot reach its API, and
      `resolver-02.greyrock.io` and `status-resolver-02.greyrock.io` still point at the NixOS
      Caddy (`10.254.53.130`)
- [x] resolver-01 restored, installed and checked — #1424, #1425; installed 2026-12-12, home DNS
      on resolver-02 alone 11:33–11:42. `dns_upstream` and `wg_upstream` probes up, `up` 1;
      Gatus suites green; public-edge's open-resolver checks green; GTS certificate; CrowdSec
      reads sshd (lines parsed) as machine `resolver-01`, bouncer 16,850 decisions; 23,458
      networks geo-blocked; update reboot Sundays 03:00, resolver-02's 04:00. As on
      resolver-02, dexd cannot reach dns-01's API until step 5, and `resolver-01.greyrock.io`
      and `status-resolver-01.greyrock.io` still point at the NixOS Caddy (`10.254.53.129`),
      which office-gw no longer routes
- [x] `custom/gafam-asn` in each resolver's CrowdSec
- [x] Secrets per host: `Docker/Technitium - <host>`, `Docker/Technitium - dexd - <host>`,
      `Docker/Cloudflare - Traefik - <host>`, its `Google Trust Services - EAB` fields, doco-cd
      credentials — for each: admin password restored; new dexd token, Cloudflare token,
      EAB key, doco-cd service account and Doco-CD fields; the `opnix - <host>` service
      accounts revoked

### 4. dns-02, 5. dns-01

Restore from #1401 and #1400 (and #1398, #1399). One at a time, while the other serves DNS and
DHCP.

Both move from the NUC5i5RYBs to NUC13ANHi5s, installed fresh (power off, swap the cable, boot
the new machine) rather than converted: dns-02 onto the spare third NUC13, then dns-01 onto
`builder`, which is wiped for it. `forge` stays in service until Forgejo is verified on the
cluster (step 6). The NUC5s become spares. Each install boots over UEFI HTTP boot into
netboot.xyz, with no ISO. Its Fedora menu has no IoT edition: install Fedora 44 Server from
it, then convert to `quay.io/fedora/fedora-iot:44` with `bootc install to-existing-root`, as
bjw-s's `convert.yaml` and the VPSs did. Try first `bootc install to-disk` from the booted
installer's shell, which skips the Server install if the installer can run the image.

- The restored `kea-base.json` gets an `HTTPClient` class (option 60 starting `HTTPClient`): it
  sends `vendor-class-identifier` `HTTPClient` and `boot-file-name`
  `http://boot.netboot.xyz/ipxe/netboot.xyz.efi`. The subnets' TFTP `next-server` and
  `boot-file-name` (`netboot.xyz-snponly.efi` on dns-01) and the `08-netbootxyz` stack are not
  restored.
- For dns-02's install, dns-01 is still NixOS and Kea's HA primary. Its Kea gets the same class
  at runtime (`config-set`), stated before the change: kea-sync rewrites the configuration only
  when its output changes (a NetBox reservation change), so it lasts the install. For dns-01's
  install, dns-02's restored Kea answers, after its failover.
- The new machine's interface name replaces `enp0s25` (`dns_lan_interface`), read from the
  installer; NetBox gets the device type, serial and interfaces, with names and addresses
  unchanged.
- For dns-01's install, set netboot.xyz's Fedora mirror in its iPXE shell first
  (`set fedora_mirror http://mirrors.rit.edu`, `set fedora_base_dir fedora/fedora/linux`,
  `exit`), as in dns-02's README, Reinstall step 2: mirrors.kernel.org, the default, crawled
  during dns-02's install. Not needed after dns-01.

dexd publishes the Docker hosts' names again, so the dns-sync changes made for NixOS are reverted,
not restored: `dns-sync.py`, the dns-01 README and `docs/network/netbox.md` come from before #1385
(dns-sync owns `internal.greyrock.io` and its reverse zones, A/AAAA and PTR only), dropping
#1385, #1386 and #1395 (`greyrock.io` names and CNAMEs for NetBox services). dexd's API address
comes from before #1398 (Traefik, not dns-01's Caddy). #1395's removal of the unused anubis
component stays.

dns-02, from what resolver-01 showed:

- A new EAB key before the install, with the command in `ansible/dns-upstream/README.md`: it
  keeps gcloud's stderr, which also carries the key, off the terminal. dns-02's restored files
  have no command of their own.
- Its dexd token is made on dns-01's Technitium as an admin (`/api/admin/sessions/createToken`,
  user `dexd`, token `dexd-dns-02`) and stored straight into `Docker/Technitium - dexd - dns-02`,
  in both `password` and `token`, like the resolvers'.
- The doco-cd service account (`op service-account create "Doco-CD - dns-02"`, reading
  `Docker`, the only vault dns-02's `.doco-cd.yaml` uses), its token in
  `Infrastructure/1Password - Doco-CD - dns-02`, and new `api_secret_dns_02` and
  `webhook_secret_dns_02` in `Infrastructure/Doco-CD`. Creating the account needs the owner's
  go each time: ask for it with the other secrets, before the install.

dns-01, from what dns-02 showed:

- **The Technitium cluster first.** dns-01 is the cluster primary and holds the primary zones;
  dns-02 has only catalog copies. Before the wipe, take a full backup through dns-01's API
  (`/api/settings/backup` with `clusterConfig`, `authConfig`, `webServiceSettings`,
  `dnsSettings`, `logSettings`, `zones`, `allowedZones`, `blockedZones`, `apps`), keep it off
  the host, and restore it (`/api/settings/restore`) onto the new dns-01 at the same name and
  address before anything else configures Technitium, so it comes back as the same primary
  with its zones, users, tokens and apps, and dns-02 reconnects. Check that dns-02 shows it
  Connected; if the certificate check (TLSA) refuses it, run Update IP Address on the node, as
  dns-02's README says. Not promoted to dns-02: dexd, external-dns and dns-sync all use dns-01
  as the API. Whether a restore onto a fresh install keeps the cluster identity is untested:
  verify before going on. dns-01's nightly restic backups (NAS, R2) are the fallback.
- `docker/dns-01` from before #1400 (with #1398 undone for dexd, as on dns-02), `dns-sync.py`
  from before #1385, the `07-backup` stack (nightly API backup to R2) and the
  `TechnitiumBackupMissing` rule and its alerting.md entry that #1398 removed; not
  `08-netbootxyz`. Its `kea-base.json` the same as dns-02's (HTTPClient class, no TFTP).
- The machine is `builder` (NetBox device 19, NUC13ANHi5, `enp85s0`, 10.1.20.27): read its
  interface and serial from the installer. In NetBox, dns-01's NUC5 (device 22) becomes
  `spare-nuc5-01` (Inventory) and the NUC13 takes dns-01's name and addresses (.23, .29, .33)
  and services; builder's address, reservation and scrape targets (node-exporter,
  smartctl-exporter) go in the same change, so no alert fires for the wiped builder.
- The install as dns-02's (its README, Reinstall): unplug the NUC5, and dns-02's Kea takes over
  after `max-response-delay` (60 s) and answers the HTTP boot (its config has the HTTPClient
  class); netboot.xyz's mirror set in the iPXE shell; the installer's sshd started by hand;
  `bootc install to-disk` with container storage on a tmpfs and `--network=host`. Check what
  is on the disk before wiping it.
- After the install, change the MAC in 10.1.20.23's reservation. dns-02's kea-sync misses
  NetBox's webhook until dexd publishes `dns-02-kea-sync.greyrock.io`, so restart its
  `kea-sync` container (`docker restart kea-sync`) instead of waiting 15 minutes; then delete
  the installer's lease on dns-02's Kea and reboot the NUC.
- Secrets, asked for up front: `Kea Sync` has only dns-02's fields (dns-01's
  `netbox_token_dns_01` and `webhook_secret_dns_01`, the latter matching NetBox webhook 1,
  come from an earlier item version or are new); `Technitium - backup`,
  `Technitium Backups - age`, `Cloudflare - R2 - Technitium Backups` and
  `Cloudflare - Traefik - dns-01` are gone (Recently Deleted); `Technitium - dexd - dns-01`
  is a new token made on dns-01 after the restore; a new EAB key, doco-cd service account and
  `Doco-CD` fields as for dns-02. `NetBox - dns-sync` and `Technitium - dns-sync` exist.
- Once dns-01's Traefik answers on 10.1.20.23, dns-02's and the resolvers' dexd reach it: do the
  NetBox cleanup in the list below, then check their names resolve to them.

- [x] dns-02 restored, installed and checked — #1428; installed 2026-12-12, dns-01 alone
      12:13–12:46. `bootc install to-disk` from netboot.xyz's Fedora 44 installer worked (container
      storage on a tmpfs, `--network=host`); the HTTP boot needed `netboot.xyz-snponly.efi`, as
      the full build loses the keyboard. DNS answers internal, `greyrock.io` and public names,
      blocking applies; `dns_home` and `dns_home_public` probes up; Kea HA `hot-standby`, in touch,
      115 leases on each; Technitium secondary Connected, `internal.greyrock.io` serial equal; GTS
      certificate; node-exporter and smartctl-exporter `up` 1. NetBox: device 27 (NUC13ANHi5,
      `enp85s0`), the NUC5 `spare-nuc5-02`. Until step 5, dexd cannot reach dns-01's API (it
      restarts in a loop), and `dns-02.greyrock.io` and `dns-02-kea-sync.greyrock.io` stay CNAMEs
      to `dns-02-ingress-int` (10.1.20.34, gone): external-dns has no failover and NetBox's
      dns-02 kea-sync webhook fails; kea-sync still syncs every 15 minutes
- [x] dns-01 restored, installed and checked, its nightly Technitium backup to R2 running —
      #1433, #1434; installed 2026-12-12, dns-02 alone 13:07–13:32. The Technitium restore onto
      the fresh install kept the cluster: dns-01 Primary, dns-02 shows it Connected, zones,
      users, tokens and apps back. dns-02's Kea needed `ha-maintenance-start` to take over
      (`max-unacked-clients`), kea-sync paused there (its reloads reset HA) and 10.1.20.25 first
      in VLAN 20's DNS for the HTTP boot; all in the dns-01 README's "Reinstall dns-01". Kea HA
      `hot-standby`, 116 leases on each; DNS answers internal and public names, blocking applies;
      GTS certificate; node-exporter and smartctl-exporter `up` 1; backup uploaded to the
      recreated R2 bucket `home-ops-technitium-backups`. NetBox: device 19 (`enp85s0`), the NUC5
      `spare-nuc5-01`
- [x] The resolvers' dexd create `resolver-0N.greyrock.io` and `status-resolver-0N.greyrock.io`
      (their tunnel addresses): first remove NetBox services 8 and 9 (resolver-01) and 10 and 11
      (resolver-02), tag `nix-config`, whose CNAMEs to `resolver-0N-ingress-int` block the
      names, and the `dns_name`s of `10.254.53.129` and `10.254.53.130`. Likewise dns-02's dexd
      (`dns-02.greyrock.io`, `dns-02-kea-sync.greyrock.io`): remove services 6 and 7 and
      10.1.20.34 from NetBox — 2026-12-12: removed; every name resolves to its host
- [x] The resolvers' Gatus take the Watchdog heartbeat in place of their tunnel check, once
      `status-resolver-0N.greyrock.io` resolves to them (allow 443 from kerfuffle on `wg-home`) —
      #1461 and this follow-up; 443 from kerfuffle applied 2026-12-12 (`--tags firewall`). Both
      heartbeats green, pushes about every 4m, no webhook failures. Of their four home-DNS
      checks only the two public-name checks stay (home DNS answering only its own names keeps the
      heartbeats green while Alertmanager cannot reach Pushover); the cluster's blackbox probes
      cover the rest, and both home DNS servers down stops the heartbeats. Tested: resolver-02's tunnel stopped 23:16–23:35 ET; `UpstreamDnsDegraded`,
      the failed-to-send pair, `TargetDown` and the heartbeat (after 19 minutes) all fired, and
      everything resolved within 3 minutes of the restart, with resolved notices
- [x] dns-sync as before #1385; the `greyrock.io` records with the comment `netbox` that NixOS's
      dns-sync left in Technitium removed by hand, once dexd or the cluster publishes each name —
      2026-12-12: dns-sync syncs `internal.greyrock.io` only; the `netbox` records for dns-01,
      dns-02, the resolvers and `public-edge.vps` removed, forge's (`git`, `docs`,
      `forge-ingress-ext`) kept until Forgejo is on the cluster (step 6)
- [x] Secrets: `Docker/Kea Sync`, `Docker/NetBox - dns-sync`, `Docker/Technitium - dns-sync`,
      `Docker/Technitium - backup`, `Docker/Technitium Backups - age`,
      `Docker/Cloudflare - R2 - Technitium Backups`, per host `Docker/Technitium - dexd - <host>`,
      `Docker/Cloudflare - Traefik - <host>`, its EAB fields, doco-cd credentials — dns-02's done:
      `Kea Sync` and `Cloudflare - Traefik - dns-02` restored (new Cloudflare token), new dexd
      token, EAB key, doco-cd service account and `Doco-CD` fields; the `opnix - dns-02` service
      account revoked. dns-01's likewise: `Technitium - backup`, `Technitium Backups - age`,
      `Cloudflare - R2 - Technitium Backups` (new R2 token) and `Cloudflare - Traefik - dns-01`
      restored; new `Kea Sync` fields (NetBox token, webhook 1 secret), dexd token, `backup`
      user and token, EAB key, doco-cd service account and `Doco-CD` fields; the Technitium
      admin password rotated; `opnix - dns-01` revoked

### 6. Forgejo back to the cluster

Restore from #1394 and #1393, creating the database from the CNPG backup and the volume from the
kopia snapshot, then copy `forge`'s live database and repositories over them while Forgejo is
stopped on both, and cut over. nix-config comes along in the copy but is not maintained.
`forge` keeps running until the cluster instance is verified, in case a fuller restore is needed.

Forgejo, from what dns-01 showed (checked 2026-12-12):

- **What comes back.** #1394's `kubernetes/apps/dev/forgejo` (ks.yaml with the `cnpg/pg18`,
  `kopiur/backup`, `valkey` and `anubis` components) and #1393's HTTPRoute and ks.yaml lines.
  `forgejo-oauth2` stayed (KanidmOAuth2Client `forgejo` in `security`). Both data sources
  restore on creation: the CNPG Cluster's permanent `bootstrap.recovery` reads the latest base
  backup and WAL from `forgejo-postgres-pg18` in the object store, and the kopiur Restore fills
  the new PVC from the last snapshot. Check both exist (the last backups ran before #1394,
  merged 2026-12-11 13:19 EST) before merging.
- **The copy.** The cluster Forgejo waits in its first init container (#1439) for
  `/data/.forge-copied` while Forgejo on `forge` is stopped, its PostgreSQL is dumped into the
  restored `forgejo-postgres`, and its repositories and data are unpacked onto the restored PVC
  through that container. `forge` runs 17.0.2 and the chart 17.0.3. Encrypted columns (push-mirror keys, the OAuth2 source secret,
  2FA) need `forge`'s `SECRET_KEY`: check it against the restored `app.ini` first.
- **The GitHub mirror.** Flux reads the GitHub mirror, which Forgejo push-mirrors (force, sync on
  commit). The copied database carries `forge`'s mirror and today's `main`, so either instance
  pushes the same tree; turn `forge`'s mirror off once the cluster instance runs, so only one
  pushes.
- **Names.** `git.greyrock.io` and `docs.greyrock.io` are CNAMEs to `forge-ingress-ext`
  (10.1.20.32), records with the comment `netbox` in Technitium, kept by the dns-sync revert.
  Publicly, public-edge forwards forge's names (#1396) and forge reports to CrowdSec (#1397).
  Cutover: remove those three Technitium records, revert #1396 and #1397, restore #1391 (Git
  SSH through public-edge), and update NetBox (forge's services and addresses). Check what
  serves `docs.greyrock.io` on forge before removing it.
- `git remote` `origin` is `ssh://git@git.greyrock.io/...`; after the cutover the same URL
  reaches the cluster, and Git SSH needs #1391 back. The SSH host key came over with `forge`'s
  data, so it is unchanged.
- **Secrets.** `Kubernetes/Cloudflare - Email` (mailer) came back from Recently Deleted.
  `Kubernetes/Forgejo` (signing key) and `Kubernetes/Anubis` had been moved to the NixOS vault
  as `Forgejo signing key - forge` and `Anubis - forge`, and were created again from them with the
  field names the ExternalSecrets read.
- `forge` keeps running until the cluster instance is verified; its wipe is step 9.

- [x] Forgejo restored and `forge`'s database and repositories copied in — 2026-12-12: CNPG
      recovered base backup `20261211T070000` and kopiur the 2026-12-11 12:41 snapshot (#1439);
      `forge`'s dump restored over it with row counts, indexes, constraints and sequences equal on
      both sides, and its repositories and data unpacked with matching file lists; `SECRET_KEY`
      equal; Forgejo 17.0.3 started clean, home-ops `main` at the same commit as GitHub
- [x] `git.greyrock.io` back on the cluster; public-edge forwards Git SSH again (#1391) and
      forge's public names are removed (#1396, #1397) — 2026-12-12 (#1440): the three Technitium
      records removed, office-gw's envoy-external rule has 8022 and the forge rule is gone,
      public-edge's playbook run (port 22, tunnel without 10.1.20.32); HTTPS and Git SSH work
      inside and through public-edge; the cluster instance's mirror pushed #1440 to GitHub;
      `forge`'s six mirrors set to interval 0 and no sync on commit; NetBox: forge's `git` and
      `docs` services deleted, 10.1.20.32's `dns_name` cleared
- [x] Secrets: `Kubernetes/Forgejo`, `Kubernetes/Cloudflare - Email`, `Kubernetes/Anubis` —
      2026-12-12: all four Forgejo ExternalSecrets synced

### 7. Forgejo runner back to the cluster

Forgejo runner, from what the Forgejo cutover showed (checked 2026-12-12):

- **What comes back.** #1392's `kubernetes/apps/forgejo-runner` (the namespace directory with
  `flux-alerts`, `namespace` and the PSS baseline-audit patch, and `forgejo-runner/` with its
  ExternalSecret, OCIRepository, HelmRelease and CiliumNetworkPolicy), `docs/README.md`'s link
  and `docs/apps.md`'s paragraph. Revert #1388 with it: Forgejo is in `dev` again, so the runner
  registers against `http://forgejo-http.dev.svc.cluster.local:3000` and its job egress selects
  the Forgejo pods in `dev` on 3000 instead of `10.1.20.32:443`.
- **Nothing left in the cluster.** The `forgejo-runner` namespace is gone, so the runner's cache
  PVC is gone too; its contents were disposable.
- **Registration.** Forgejo (`/api/v1/admin/actions/runners`) lists only `builder` (id 2,
  offline, labels `ubuntu-latest`, `ubuntu-26.04`, `default`, `docker`). The Kubernetes runner's
  record was deleted on `forge`, so its old UUID and token no longer authenticate. Register it
  again (`forgejo forgejo-cli actions register --secret-stdin` in the Forgejo pod, with a
  new 40-hex secret), store the UUID and token in `Kubernetes/Forgejo - Kubernetes Runner` (fields `uuid`,
  `token`, which the ExternalSecret reads), and delete the `builder` runner.
- **Secret.** `Kubernetes/Forgejo - Kubernetes Runner` is not in the Kubernetes vault. Check
  Recently Deleted and the NixOS vault (`Forgejo runner - builder`, field `password`, is
  `builder`'s, not this one) before making a new one.
- **Check.** A workflow run on a pull request goes green: the `Docs check`, `Lint` and `Labeler`
  jobs have waited for a runner since dns-01 took `builder`.

- [x] Restored from #1392 and #1388; secret `Kubernetes/Forgejo - Kubernetes Runner` — 2026-12-12
      (#1444): registered again as runner id 4 `home-ops-forgejo-runner` with
      `forgejo-cli actions register --secret-stdin`, stored in a new item (the archived one held the
      dead registration); the `builder` runner was already deleted. Kustomization, ExternalSecret
      and HelmRelease Ready, the runner `active` and taking jobs from
      `forgejo-http.dev.svc.cluster.local:3000`; this PR's `Docs check`, `Lint` and `Labeler` jobs
      ran green on it

### 8. tailscale-exit-01

Its Supermicro board has no UEFI HTTP boot, only PXE, so dns-01's `08-netbootxyz` (TFTP) and the
VLAN 10 and 20 subnets' `next-server` and `boot-file-name`, left out in step 5, come back as they
were before #1400; the `HTTPClient` class stays.

- [x] Restored from #1379 for Fedora IoT, its Tailscale state carried over — #1465; installed
      2026-12-13, down 00:11–00:49 (PXE from dns-01, `bootc install to-disk` on the NVMe). Same
      node `100.96.213.69` with no new login; its seven home prefixes primary and the exit node
      offered, as approved before; Tailscale DNS off, SNAT on, forwarding on. The copied state
      needed the volume's SELinux label (`chcon`, now in the README). node-exporter and
      smartctl-exporter `up` 1; nothing firing for the host. NetBox: serial `OM213S009887` (board
      serial), `eno1` only. The owner connected over Wi-Fi with the node green; the off-LAN phone
      test was skipped (no cell signal)
- [x] netboot.xyz over TFTP on dns-01 again, for PXE — #1466; the boot file answers on
      10.1.20.23, both Kea servers send it on VLANs 10 and 20, HA `hot-standby` after the reload

### 9. Cleanup

- [x] `forge` off and out of NetBox, and the NUC5s out of NetBox (spares are not kept there);
      `builder`'s and `forge`'s scrape targets removed (#1407, #1468) — 2026-12-13: the owner
      powered `forge` off. NetBox devices 20, 22 and 23 and addresses 10.1.20.31 and .32
      deleted; Kea on both servers rewrote 125 reservations, and Technitium has no `forge` A or
      PTR. Port `1/1/3` on office-c08zp lost its `forge` name (still VLAN 20, saved); TargetDown
      for both exporters cleared 01:11 EST after the targets went
- [x] office-gw: the attic rule and other rules only the NixOS hosts used removed — both resolvers'
      attic rules, Caddy routes (`10.254.53.129`, `.130`) and peer addresses removed 2026-12-12;
      2026-12-13: the last one, `public edge: public-edge to attic on builder` (10.1.20.27:8080),
      removed; nothing else matches forge, attic, comin, nix or 10.1.20.27/.31–.33
- [x] NetBox: services the nix-config DNS job created, and `greyrock.io` `dns_name`s added for
      NixOS, removed (nothing reads them after the dns-sync revert) — 2026-12-13: the four
      `nix-config` services and the tag deleted; 10.1.20.33 (`dns-01-ingress-int`, no longer on
      dns-01) deleted; role `Server` described as managed from home-ops.
      `public-edge.vps.greyrock.io` stays: it is public-edge's SSH name
- [x] Cloudflare: the public `docs.greyrock.io` CNAME (to `ingress-ext.greyrock.io`) served
      nix-config's documentation on `forge`; nothing serves it now — 2026-12-13: deleted;
      `git.greyrock.io`'s stale `nix-config` comment cleared

### 10. fluxer

Still Debian, never on NixOS.

- [x] fluxer on Fedora IoT like public-edge, with node-exporter scraped (no smartctl-exporter)
      and `custom/gafam-asn` in its CrowdSec — #1524, #1525; converted in place 2026-12-15 with
      `bootc install to-existing-root` (an MBR disk, which bootc installs on), Fluxer down
      10:35–10:54 EST. Data from the R2 backup taken at 10:35 (MD5 equal to a copy on the Mac,
      `restore --check` passed), restored after doco-cd deployed the stacks. Both health
      endpoints 200 with a new GTS certificate; the owner's login shows existing messages and
      uploads; gatus-cadshosting green; CrowdSec reads sshd
      (3 lines) and Caddy (108 lines, all parsed) as machine `fluxer`, `custom/gafam-asn`
      loaded, bouncer 16,314 decisions; 7881/tcp open; a backup by hand swept to R2 and the
      `fluxer backup` heartbeat green; node-exporter `up` 1 over the new tunnel (office-gw
      `wg-fluxer`, port 51833, `10.254.46.0/30`). `/usr/local` is read-only on Fedora IoT, so the
      sweep script moved to `/var/opt` (#1525). NetBox: device 29 (`ens3`, `wg-home`), prefix
      `10.254.46.0/30`, office-gw `wg-fluxer`

### 11. Scrypted off the Mac mini

A Minisforum mini PC with an Intel NPU, `scrypted-worker`, replaces the Mac mini as Scrypted's
cluster worker (a Scrypted cluster client, not a Kubernetes node), on Fedora IoT with Ansible
and doco-cd like the other hosts.

- **Swap.** The owner resets the Mac mini and takes it off office-c08zp `1/1/1`; the new host
  takes the port, still VLAN 10. Detection is off between the two (recording continues). Nothing
  on the Mac needs keeping: plugins and settings live on the server, and the cluster secret is
  in `Kubernetes/scrypted`.
- **Image and plugin**, checked upstream 2026-12-15: `ghcr.io/koush/scrypted` at the server's
  tag (`-noble-full`, whose Dockerfile installs the Intel graphics and NPU userspace), host
  network, `/dev/dri` and `/dev/accel`. OpenVINO (`@scrypted/openvino` label) in place of
  CoreML; plugin 0.1.200 picks `AUTO:NPU,GPU,CPU` when an NPU is present. Fedora IoT lacks the
  GPU and NPU firmware, so the playbook layers `intel-gpu-firmware` and `intel-npu-firmware`.
- **Secret.** Scrypted reads `SCRYPTED_CLUSTER_SECRET` from its volume's `.env`, written by the
  playbook, so doco-cd needs no service account (no read on the Kubernetes vault); only new
  `api_secret_scrypted_worker` and `webhook_secret_scrypted_worker` in `Infrastructure/Doco-CD`.
- **Firewall.** A worker listens on random ports at its cluster address for the server, so
  10.1.10.2 and kerfuffle's 10.1.20.10 (where the server's connections back come from) go in
  firewalld's `trusted` zone.
- **NetBox.** The Mac has no device, only its reservation `10.1.10.16` and port names. The
  new device takes that address (new name and MAC) and `1/1/1`. The Mac's JetKVM moves to
  the new host and is renamed `kvm-mac-mini` → `kvm-scrypted-worker` (10.1.20.22, `2/1/3`,
  jetkvm-cert-updater). CoreML is uninstalled.

- [x] Host, stack, scrape targets and docs (`ansible/scrypted-worker`, `docker/scrypted-worker`)
      — #1521, and this PR for the GPU firmware and kerfuffle's address in the firewall
- [x] Installed and checked — 2026-12-15, detection off from the Mac's reset until 10:08 EST.
      `bootc install to-disk` from netboot.xyz on the NVMe (an old Proxmox install wiped).
      The server logged `Cluster client authenticated. ::ffff:10.1.10.16` at 10:00 with labels
      `compute, transcode, @scrypted/openvino, x64, linux`; Workers lists it; OpenVINO 0.1.199
      runs on it with `["CPU", "GPU", "NPU"]` and no errors since 10:08. Without
      `intel-npu-firmware` there was no `/dev/accel`, without `intel-gpu-firmware` i915 declared the
      GPU wedged (GuC `mtl_guc_70.bin` missing), and without 10.1.20.10 trusted the fork failed with
      `EHOSTUNREACH`. node-exporter and smartctl-exporter `up` 1. The person detection was
      skipped by the owner (rain; detection worked on this machine before). The first firmware
      reboot's `ostree-finalize-staged` failed (`Remounting /boot read-write: Invalid argument`)
      and booted the old deployment; the rerun took
- [x] The Mac mini out of NetBox and the docs; CoreML uninstalled — the Mac had no device; its
      reservation `10.1.10.16` became the new host's (NetBox device 28, M1 Pro-125H), office-c08zp
      `1/1/1` renamed; the JetKVM is `kvm-scrypted-worker` in NetBox, on office-c08pf `2/1/3`,
      in jetkvm-cert-updater and on the device; CoreML removed by the owner
- [ ] This plan deleted

## Later, after this plan

- [x] Renovate automerges on Kritika's per-PR score, and renovate-steward is retired. —
      2026-12-12: Kritika gates every PR at 5 (#1447, #1448), branch protection on five
      repositories, high-risk list (#1449), automerge in the shared preset (renovate-config#6),
      steward removed (#1451). Seen working: #1453 merged by Forgejo's scheduled merge that
      Renovate set, #1450 merged by Renovate; threshold review in #1452
