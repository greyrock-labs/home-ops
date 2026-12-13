# dns-upstream

The upstream DNS VPSs are RackNerd VPSs that run Fedora IoT. They are the recursive resolvers
that home Technitium forwards to over WireGuard ([Upstream DNS](../../docs/network/upstream-dns.md)).
Each runs doco-cd, CrowdSec, Technitium, Traefik, Gatus, dexd and node-exporter from
`docker/<host>/`, and the WireGuard tunnel `wg-home` to office-gw. The hosts are resolver-01 and
resolver-02.

## Files

- `inventory.yaml`: the hosts, their tunnel addresses, and the home addresses allowed through the
  tunnel.
- `playbook.yaml`: all host configuration. You can run it again at any time.
- `templates/`: configuration files and systemd units that the playbook installs, and each host's
  static network configuration (`<host>.nmconnection`).

## Reinstall

Warning: a reinstall replaces the operating system. The other resolver serves home's lookups
from the reboot in step 3 until Technitium is back in step 7. The Gatus on this host loses its
uptime history, and Traefik requests a new certificate. The commands below name resolver-02;
for resolver-01 use its name.

Before you start, create a new Google Trust Services EAB key: a key binds to the first ACME
account registered with it, and the account is lost with Traefik's data volume. In fish, with
`<host>` the host's name:

```fish
set -l j (gcloud publicca external-account-keys create --project grey-rock-labs --format=json 2>/dev/null | string collect); and set -l k (echo $j | jq -er .keyId); and set -l h (echo $j | jq -er .b64MacKey); and op item edit "Google Trust Services - EAB" --vault Docker "<host> kid=$k" "<host> hmac=$h" >/dev/null; set -e j k h
```

The command changes the item only when `gcloud` succeeded and both values are present
(`jq -e` fails on a missing one), so a failed key creation leaves the old fields alone.
gcloud also prints the new key on stderr; `2>/dev/null` keeps it off the terminal.

The doco-cd service account (`Infrastructure/1Password - Doco-CD - <host>`) must be valid and
read `Docker` and `Infrastructure - Automation`.

RackNerd offers no Fedora IoT, and its Fedora images are too old to run `bootc`. So Fedora IoT is
installed over the running system, whatever it is, with `bootc install to-existing-root` from a
podman container. The disk is GPT with a 1 MB BIOS boot partition, swap and one ext4 root; GRUB
boots it (BIOS). SSH stays on port 22.

1. Copy the network configuration to the host. RackNerd has no DHCP, so Fedora IoT needs its
   static address before its first boot.

   ```sh
   scp ansible/dns-upstream/templates/resolver-02.nmconnection resolver-02.vps.greyrock.io:/tmp/public.nmconnection
   ```

2. On the host, as root, install Fedora IoT over the running system.
   `--root-ssh-authorized-keys` takes your SSH key from the running system (on NixOS
   `/etc/ssh/authorized_keys.d/todd`, elsewhere `/home/todd/.ssh/authorized_keys`).

   From NixOS, three things first: bootc runs `podman` in the host's namespace on the standard
   `PATH`, so link Nix's podman into `/usr/local/bin`; it reads `/etc/fstab`, which must be a
   plain file, not NixOS's symlink; and the image is pulled with that podman. Run the commands
   in a root shell (`sudo -i`): a command run with `sudo` alone does not have `/usr/local/bin` on
   its `PATH`, and does not find podman.

   ```sh
   p=$(nix --extra-experimental-features "nix-command flakes" build --no-link --print-out-paths nixpkgs#podman | grep -v -- -man)
   mkdir -p /usr/local/bin /etc/containers && ln -sf $p/bin/podman /usr/local/bin/podman
   cp --remove-destination "$(readlink -f /etc/fstab)" /etc/fstab
   test -e /etc/containers/policy.json || echo '{"default":[{"type":"insecureAcceptAnything"}]}' > /etc/containers/policy.json
   podman pull quay.io/fedora/fedora-iot:44
   podman run --rm --privileged --pid=host --network=host --security-opt label=type:unconfined_t \
     -v /:/target -v /dev:/dev -v /var/lib/containers:/var/lib/containers \
     quay.io/fedora/fedora-iot:44 \
     bootc install to-existing-root --acknowledge-destructive \
       --root-ssh-authorized-keys /target/etc/ssh/authorized_keys.d/todd
   ```

   From NixOS it ends with `Final SELinux relabeling of physical root: Operation not permitted`:
   the relabel walks the old system's files. Everything bootc installed is labeled by then, and
   step 3 labels the rest. GRUB is already replaced, so the old system does not boot again.

3. Still as root, finish the new system from a container of the same image, then reboot into
   it: label `/boot`, set the root filesystem by UUID in the boot entry (bootc copies `root=`
   from the running kernel, and NixOS's `root=fstab` does not boot Fedora), and put in the
   network configuration with its SELinux label (NetworkManager cannot read an unlabeled file,
   and the VPS would come up without network).

   ```sh
   podman run --rm --privileged --network=host -v /:/target -v /dev:/dev -v /tmp/public.nmconnection:/in/public.nmconnection:ro quay.io/fedora/fedora-iot:44 sh -c '
     dep=$(ls -d /target/ostree/deploy/default/deploy/*.0)
     fc=$dep/etc/selinux/targeted/contexts/files/file_contexts
     e=/target/boot/loader/entries/ostree-1.conf
     sed -i "s|root=[^ ]*|root=UUID=$(blkid -s UUID -o value $(findmnt -n -o SOURCE /target | sed "s/\[.*//"))|" $e
     setfiles -F -r /target $fc /target/boot
     install -m 0600 /in/public.nmconnection $dep/etc/NetworkManager/system-connections/public.nmconnection
     setfiles -F -r $dep $fc $dep/etc/NetworkManager/system-connections
     grep ^options $e'
   systemctl reboot
   ```

   The `options` line must show `root=UUID=`. `/boot/grub2/bootuuid.cfg` must name the same
   UUID.

   If it does not come back, open the VNC console in RackNerd's panel.

4. On your workstation, remove the old host key, then log in as root and check that Fedora IoT
   booted.

   ```sh
   ssh-keygen -R resolver-02.vps.greyrock.io
   ssh root@resolver-02.vps.greyrock.io 'bootc status --booted'
   ```

5. Remove the old system's files. They stay in the physical root, `/sysroot`. Fedora IoT uses
   only `boot`, `ostree` and `.bootc-aleph.json` there; `lost+found` belongs to ext4. As root on
   the host:

   ```sh
   mount -o remount,rw /sysroot
   ls -A /sysroot
   ```

   Warning: the next command deletes files. Remove every name from the `ls` output except
   `boot`, `ostree`, `.bootc-aleph.json` and `lost+found`. If you remove one of the first three,
   the VPS does not boot. For an old NixOS system the list is about:

   ```sh
   chattr -R -i /sysroot/var/empty 2>/dev/null
   cd /sysroot && rm -rf -- bin dev etc home lib lib64 mnt nix opt proc root run srv sys tmp usr var
   ```

   `/sysroot` turns read-only again at the next boot, which step 6 does.

   ```sh
   ls -A /sysroot
   ```

6. Run the bootstrap part of the playbook as root. This creates `todd`, writes the network
   configuration, layers the packages, reboots once, sets up firewalld and hardens sshd.

   ```sh
   ansible-playbook -i ansible/dns-upstream/inventory.yaml ansible/dns-upstream/playbook.yaml --limit resolver-02 -e ansible_user=root --tags users,network,packages,firewall,ssh
   ```

7. Run the full playbook. It connects as `todd`, brings up the tunnel, starts doco-cd, which
   deploys the stacks, and applies Technitium's settings once Technitium answers.

   ```sh
   ansible-playbook -i ansible/dns-upstream/inventory.yaml ansible/dns-upstream/playbook.yaml --limit resolver-02
   ```

8. At home, the host's names point at its tunnel address once dexd has written them to dns-01's
   Technitium (`resolver-02.greyrock.io`, `status-resolver-02.greyrock.io`).

## Checks

After a reinstall or a change to the stacks:

- Home Technitium resolves through the host: from dns-01 or dns-02,
  `dig @10.254.53.6 cloudflare.com` answers, and blackbox's `dns_upstream` probe for the host
  succeeds.
- Nothing answers DNS on the public address: public-edge's Gatus checks `resolver-02 not an open
  resolver` and `no public dns` are green.
- Gatus on the host is green, `home/heartbeat` included: `https://status-resolver-02.greyrock.io`
  from Internal.
- CrowdSec reads logs, not only runs. Every source shows lines read:
  `sudo docker exec crowdsec cscli metrics show acquisition`. On the LAPI, machine
  `resolver-02` and bouncer `resolver_02` show a recent heartbeat.
- `sudo docker exec crowdsec cscli scenarios list | grep gafam` shows `custom/gafam-asn`.
- `sudo wg show wg-home` shows a recent handshake.
- Prometheus scrapes `resolver-02.internal.greyrock.io:9100` (`up` is 1).
- `sudo ipset list countries-blocked | head` shows networks.

## Design notes

- sshd stays on port 22, with the settings in `/etc/ssh/sshd_config.d/10-hardening.conf` and
  post-quantum key exchange only. Image updates do not change files in `/etc`.
- firewalld is the whole policy: Technitium, Traefik and node-exporter use host networking and
  publish nothing through Docker. The `public` zone allows only SSH. The tunnel is in its own
  `wg-home` zone, which allows DNS from dns-01, dns-02 and kerfuffle, 443 (Traefik) from
  Internal and from kerfuffle (Alertmanager's Watchdog heartbeat to Gatus), and 9100
  (node-exporter) from kerfuffle.
- Docker comes from the Fedora `moby-engine` package. Two systemd drop-ins: dockerd starts
  without `--selinux-enabled`, because CrowdSec reads `/var/log` and the journal through bind
  mounts, and it starts after `wg-quick@wg-home`, so the stacks can bind the tunnel address.
  CrowdSec's journal source needs the `-debian` image, the host's `/etc/machine-id` and the
  acquisition file directly in `acquis.d`; without any one it reads nothing, without an error.
- The CrowdSec firewall bouncer runs as a container from `docker/<host>/06-crowdsec-bouncer`,
  with host networking and `NET_ADMIN`, as on public-edge. Its key is registered on the
  cluster's LAPI, not here.
- Technitium's environment applies on first start only. The settings it has no variable for
  (listen address, console address, recursion ACL, DNSSEC, QNAME minimization, ECS, logging,
  blocking, DoH/DoT/DoQ off, a 100,000-entry cache) are applied through its API by the
  `technitium` tag.
- DNS is Quad9, set in the static network configuration, not home DNS, so Gatus still alerts
  and CrowdSec still reaches its LAPI when every home resolver is down.
- A systemd timer refreshes the GeoIP country blocks at boot and every Sunday.
- The host follows the `quay.io/fedora/fedora-iot:44` tag. OS updates are automatic:
  rpm-ostreed downloads and stages updates daily (`AutomaticUpdatePolicy=stage`),
  `update-reboot.timer` reboots into a staged update every Sunday (`update_reboot_time` in the
  inventory: resolver-01 at about 03:00, resolver-02 at about 04:00, never both at once), and greenboot
  rolls back a deployment that fails its health checks. `bootc upgrade` does not work here,
  because the host has layered packages.
- To go to a new Fedora release, run
  `sudo rpm-ostree rebase ostree-unverified-registry:quay.io/fedora/fedora-iot:<release>` and
  reboot.
