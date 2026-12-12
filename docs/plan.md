# Plan: back from NixOS, Fedora IoT on the kept hosts

The hosts moved to NixOS (`greyrock-labs/nix-config`) come back to this repository. The NixOS
setup worked, but nixpkgs lags upstream releases, and a host that runs containers anyway is as well
served by Docker here or by the cluster. Forgejo and its runner return to the cluster; the other
hosts run Fedora IoT, managed by Ansible and doco-cd as before. nix-config is not maintained.

This plan is deleted when its last item is done.

## Current state

- **Done:** this plan (#1414).
- **In flight:** public-edge (step 1): branch `feat/public-edge-fedora-iot`, its Ansible and
  stacks restored from #1409 and changed for Fedora IoT; not yet installed.
- **Next step:** merge it, then the reinstall (`ansible/public-edge/README.md`).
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
  The VPSs keep SSH on 22222.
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
- **`custom/gafam-asn` comes back with public-edge's CrowdSec,** to work for the first time.
- **public-edge resolves names when home is down.** CrowdSec's LAPI (`crowdsec-lapi.greyrock.io`)
  and Pushover must resolve without home, and the LAPI name must get its public answer
  (public-edge, then `envoy-external`), not home's `10.1.25.41`, which the tunnel does not carry.
- **Real client addresses reach Envoy.** After public-edge comes back, Envoy's access log shows
  outside addresses, not the tunnel's.
- **A reinstall leaves the installer's DHCP lease holding the host's reservation.** At home, after
  a reinstall, delete the installer's lease and the host's old one in Kea.

## Steps

### 0. This plan

- [x] This plan, and the restored `add-docker-app` skill — #1414

### 1. public-edge

Restore from #1409. On Fedora IoT 44 `/opt` is read-only (part of the image), so doco-cd and
geo-block live in `/var/opt`. The closest host to bjw-s's `icarus`. RackNerd offers no Fedora IoT: install
Fedora from its panel and convert, or install from an ISO.

- [ ] `ansible/public-edge` and `docker/public-edge` restored for Fedora IoT; sshd on 22222; the
      `public-edge` rows of the add-docker-app skill restored
- [ ] Secrets: a new doco-cd service account and `Infrastructure/1Password - Doco-CD - public-edge`
      token; `Docker/Google Trust Services - EAB` fields `public-edge kid` and `public-edge hmac`;
      `Infrastructure - Automation/CrowdSec` and `Gatus` fields as listed in `.doco-cd.yaml`
- [ ] Installed, converted and checked (public names, Gatus and heartbeat, CrowdSec reading
      logs, bouncer, geo-block, tunnel, node-exporter scrape)
- [ ] NetBox: the device's platform and interfaces as before the move

### 2. resolver-02, 3. resolver-01

Restore from #1406 (`ansible/dns-upstream`) and #1405.

- [ ] resolver-02 restored, installed and checked
- [ ] resolver-01 restored, installed and checked
- [ ] Secrets per host: `Docker/Technitium - <host>`, `Docker/Technitium - dexd - <host>`,
      `Docker/Cloudflare - Traefik - <host>`, its `Google Trust Services - EAB` fields, doco-cd
      credentials

### 4. dns-02, 5. dns-01

Restore from #1401 and #1400 (and #1398, #1399). One at a time, while the other serves DNS and
DHCP.

- [ ] dns-02 restored, installed and checked
- [ ] dns-01 restored, installed and checked, its nightly Technitium backup to R2 running
- [ ] Secrets: `Docker/Kea Sync`, `Docker/NetBox - dns-sync`, `Docker/Technitium - dns-sync`,
      `Docker/Technitium - backup`, `Docker/Technitium Backups - age`,
      `Docker/Cloudflare - R2 - Technitium Backups`, per host `Docker/Technitium - dexd - <host>`,
      `Docker/Cloudflare - Traefik - <host>`, its EAB fields, doco-cd credentials

### 6. Forgejo back to the cluster

Restore from #1394 and #1393, with its data from the kopia snapshot and the CNPG backup, then push
the local home-ops over it. No other repository changed on `forge`; nix-config is not restored.
`forge` keeps running until the cluster instance is verified, in case a fuller restore is needed.

- [ ] Forgejo restored and home-ops pushed
- [ ] `git.greyrock.io` back on the cluster; public-edge forwards Git SSH again (#1391) and
      forge's public names are removed (#1396, #1397)
- [ ] Secrets: `Kubernetes/Forgejo`, `Kubernetes/Cloudflare - Email`

### 7. Forgejo runner back to the cluster

- [ ] Restored from #1392 and #1388; secret `Kubernetes/Forgejo - Kubernetes Runner`

### 8. tailscale-exit-01

- [ ] Restored from #1379 for Fedora IoT, its Tailscale state carried over

### 9. Cleanup

- [ ] `builder` and `forge` wiped and marked spare in NetBox; their scrape targets removed (#1407)
- [ ] office-gw: the attic rule and other rules only the NixOS hosts used removed
- [ ] NetBox: services the nix-config DNS job created removed

### 10. fluxer

Still Debian, never on NixOS; last.

- [ ] fluxer on Fedora IoT like public-edge, with node-exporter scraped (no smartctl-exporter)
- [ ] This plan deleted

## Later, after this plan

- [ ] Replace the Mac mini with an Intel machine that runs Scrypted from doco-cd and is still a
      cluster node. Details when started.
- [ ] Renovate automerges on Kritika's per-PR score, and renovate-steward
      (`kubernetes/apps/ai/hermes/renovate-steward-design.md`) is retired. Own plan when started.
