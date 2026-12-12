# public-edge

public-edge is a RackNerd VPS that runs Fedora IoT. It is the public edge for `*.greyrock.io`
and `*.cadshosting.com` ([Public edge](../../docs/network/public-edge.md)). It runs doco-cd,
CrowdSec, caddy-l4, Gatus and node-exporter from `docker/public-edge/`, and the WireGuard tunnel
`public-edge` to office-gw.

## Files

- `playbook.yaml`: all host configuration. You can run it again at any time.
- `templates/`: configuration files and systemd units that the playbook installs.

## Reinstall

Warning: a reinstall replaces the operating system. public-edge is the public ingress, so
nothing public answers from the reboot in step 3 until doco-cd has deployed the stacks in step 7
(12 minutes on 2026-12-12). Gatus loses its uptime history, and caddy-l4 requests new
certificates.

Before you start, create a new Google Trust Services EAB key: a key binds to the first ACME
account registered with it, and the account is lost with Caddy's data volume. In fish:

```fish
set -l j (gcloud publicca external-account-keys create --project grey-rock-labs --format=json 2>/dev/null | string collect); and set -l k (echo $j | jq -er .keyId); and set -l h (echo $j | jq -er .b64MacKey); and op item edit "Google Trust Services - EAB" --vault Docker "public-edge kid=$k" "public-edge hmac=$h" >/dev/null; set -e j k h
```

The doco-cd service account (`Infrastructure/1Password - Doco-CD - public-edge`) must be valid and
read `Docker` and `Infrastructure - Automation`.

The command changes the item only when `gcloud` succeeded and both values are present
(`jq -e` fails on a missing one), so a failed key creation leaves the old fields alone.
gcloud also prints the new key on stderr; `2>/dev/null` keeps it off the terminal.

RackNerd offers no Fedora IoT, and its Fedora images are too old to run `bootc`. So Fedora IoT is
installed over the running system, whatever it is, with `bootc install to-existing-root` from a
podman container. The disk is GPT with a 1 MB BIOS boot partition, swap and one ext4 root; GRUB
boots it (BIOS).

1. Copy the network configuration to the host. RackNerd has no DHCP, so Fedora IoT needs its
   static address before its first boot.

   ```sh
   scp ansible/public-edge/templates/public.nmconnection public-edge.vps.greyrock.io:/tmp/
   ```

2. On public-edge, as root, install Fedora IoT over the running system.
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

4. On your workstation, remove the old host keys, then log in as root on port 22 and check that
   Fedora IoT booted.

   ```sh
   ssh-keygen -R public-edge.vps.greyrock.io
   ssh-keygen -R '[public-edge.vps.greyrock.io]:22222'
   ssh -p 22 root@public-edge.vps.greyrock.io 'bootc status --booted'
   ```

5. Remove the old system's files. They stay in the physical root, `/sysroot`. Fedora IoT uses
   only `boot`, `ostree` and `.bootc-aleph.json` there; `lost+found` belongs to ext4. As root on
   public-edge:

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

6. Run the bootstrap part of the playbook as root on port 22. This creates `todd`, writes the
   network configuration, layers the packages, reboots once, and moves sshd to port 22222.

   ```sh
   ansible-playbook -i public-edge.vps.greyrock.io, ansible/public-edge/playbook.yaml -e ansible_user=root -e ansible_port=22 --tags users,network,packages,firewall,ssh
   ```

7. Set your SSH client back to port 22222 for the host if it says 22. Run the full playbook. It
   connects as `todd` on port 22222, starts doco-cd, which deploys the stacks, and brings up the
   tunnel.

   ```sh
   ansible-playbook -i public-edge.vps.greyrock.io, ansible/public-edge/playbook.yaml
   ```

## Checks

After a reinstall or a change to the stacks:

- Public names answer through public-edge, from outside the LAN: `status.greyrock.io`,
  `git.greyrock.io`, a `cadshosting.com` site, and `status-public-edge.greyrock.io`.
- Gatus is green, including `heartbeat`, which keeps Alertmanager's Watchdog from paging.
- CrowdSec reads logs, not only runs. Every source shows lines read:
  `sudo docker exec crowdsec cscli metrics show acquisition`. On the LAPI, machine
  `public-edge` and bouncer `public_edge` show a recent heartbeat.
- `sudo docker exec crowdsec cscli scenarios list | grep gafam` shows `custom/gafam-asn`.
- `sudo wg show public-edge` shows a recent handshake.
- Envoy's access log shows outside client addresses, not the tunnel's.
- Prometheus scrapes `public-edge.internal.greyrock.io:9100` (`up` is 1).
- `sudo ipset list countries-blocked | head` shows networks.

## Design notes

- sshd listens on port 22222, set in `/etc/ssh/sshd_config.d/10-public-edge.conf`, with
  post-quantum key exchange only. Image updates do not change files in `/etc`.
- Docker comes from the Fedora `moby-engine` package. A systemd drop-in starts dockerd without
  `--selinux-enabled`, because CrowdSec reads `/var/log` and the journal through bind mounts.
  CrowdSec's journal source needs three things, and without any one it reads nothing, without
  an error: the `-debian` image (the default image is Alpine, without journalctl), the host's
  `/etc/machine-id` (journalctl looks for the journal under it), and the acquisition file
  mounted directly in `acquis.d` (CrowdSec does not read its subdirectories). On Debian all three
  were missing, so the sshd scenarios and `custom/gafam-asn` never fired.
- The CrowdSec firewall bouncer runs as a container from `docker/public-edge/02-crowdsec-bouncer`,
  with host networking and `NET_ADMIN`. CrowdSec publishes no image and no rpm for Fedora 42 or
  later, so the image is `ghcr.io/bjw-s-labs/crowdsec-firewall-bouncer`. Renovate updates it, and
  doco-cd deploys it. Its key is registered on the cluster's LAPI, not here.
- The tunnel is in firewalld's `trusted` zone. office-gw decides what enters it: replies from
  `envoy-external` and `forge`, and Prometheus on kerfuffle reaching node-exporter on
  `10.254.45.2:9100`.
- DNS is Quad9, set in the static network configuration. CrowdSec's LAPI and Pushover must
  resolve when home is down, and `crowdsec-lapi.greyrock.io` must get its public answer.
- A systemd timer refreshes the GeoIP country blocks at boot and every Sunday.
- The host follows the `quay.io/fedora/fedora-iot:44` tag. OS updates are automatic:
  rpm-ostreed downloads and stages updates daily (`AutomaticUpdatePolicy=stage`),
  `update-reboot.timer` reboots into a staged update every Sunday at about 04:00, and greenboot
  rolls back a deployment that fails its health checks. `bootc upgrade` does not work here,
  because the host has layered packages.
- To go to a new Fedora release, run
  `sudo rpm-ostree rebase ostree-unverified-registry:quay.io/fedora/fedora-iot:<release>` and
  reboot.
