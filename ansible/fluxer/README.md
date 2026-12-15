# fluxer

fluxer is a RackNerd VPS (Dallas, 192.3.55.67) that runs Fedora IoT. It runs Fluxer for
`fluxer.cadshosting.com`, with doco-cd, CrowdSec, Caddy and node-exporter, from
`docker/fluxer/` ([README](../../docker/fluxer/README.md)). Public traffic does not go through
home; the WireGuard tunnel `wg-home` to office-gw carries only Prometheus's scrape of
node-exporter.

## Files

- `playbook.yaml`: all host configuration. You can run it again at any time.
- `templates/`: configuration files and systemd units that the playbook installs.

## Reinstall

Warning: a reinstall replaces the operating system and wipes `fluxer-data`. Fluxer is down from
the last backup until the restore in step 8, and Caddy requests a new certificate.

Before you start:

- Create a new Google Trust Services EAB key: a key binds to the first ACME account registered
  with it, and the account is lost with Caddy's data volume. In fish:

  ```fish
  set -l j (gcloud publicca external-account-keys create --project grey-rock-labs --format=json 2>/dev/null | string collect); and set -l k (echo $j | jq -er .keyId); and set -l h (echo $j | jq -er .b64MacKey); and op item edit "Google Trust Services - EAB" --vault Docker "fluxer kid=$k" "fluxer hmac=$h" >/dev/null; set -e j k h
  ```

  The command changes the item only when `gcloud` succeeded and both values are present.
  gcloud also prints the new key on stderr; `2>/dev/null` keeps it off the terminal.
- The doco-cd service account (`Infrastructure/1Password - Doco-CD - fluxer`) must be valid and
  read `Docker` and `Infrastructure - Automation`.
- Take a backup and check it ([Backups](../../docker/fluxer/README.md#backups)). Stop doco-cd
  first, so it does not start Fluxer again, then stop Fluxer once the sweep has uploaded the
  archive, so nothing changes after it:

  ```sh
  sudo docker stop doco-cd
  sudo docker exec fluxer fluxerd backup
  journalctl -u fluxer-backup-sweep.service -n 5
  sudo docker stop fluxer
  ```

  Run the check command from the README's Restore section on the uploaded object. It must
  pass before the wipe.

RackNerd offers no Fedora IoT, and its Fedora images are too old to run `bootc`. So Fedora IoT is
installed over the running system with `bootc install to-existing-root` from a podman container.
GRUB boots the disk (BIOS).

1. Copy the network configuration to the host. RackNerd has no DHCP, so Fedora IoT needs its
   static address before its first boot.

   ```sh
   scp ansible/fluxer/templates/public.nmconnection fluxer.vps.greyrock.io:/tmp/
   ```

2. On fluxer, in a root shell (`sudo -i`), install Fedora IoT over the running system.
   `--root-ssh-authorized-keys` takes your SSH key from the running system.

   ```sh
   command -v podman || apt-get install -y podman
   podman pull quay.io/fedora/fedora-iot:44
   podman run --rm --privileged --pid=host --network=host --security-opt label=type:unconfined_t \
     -v /:/target -v /dev:/dev -v /var/lib/containers:/var/lib/containers \
     quay.io/fedora/fedora-iot:44 \
     bootc install to-existing-root --acknowledge-destructive \
       --root-ssh-authorized-keys /target/home/todd/.ssh/authorized_keys
   ```

3. Still as root, finish the new system from a container of the same image, then reboot into
   it: label `/boot`, set the root filesystem by UUID in the boot entry (bootc copies `root=`
   from the running kernel), and put in the network configuration with its SELinux label
   (NetworkManager cannot read an unlabeled file, and the VPS would come up without network).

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

   The `options` line must show `root=UUID=`. If the VPS does not come back, open the VNC
   console in RackNerd's panel.

4. On your workstation, remove the old host key, then log in as root and check that Fedora IoT
   booted.

   ```sh
   ssh-keygen -R fluxer.vps.greyrock.io
   ssh root@fluxer.vps.greyrock.io 'bootc status --booted'
   ```

5. Remove the old system's files. They stay in the physical root, `/sysroot`. Fedora IoT uses
   only `boot`, `ostree` and `.bootc-aleph.json` there; `lost+found` belongs to ext4. As root on
   fluxer:

   ```sh
   mount -o remount,rw /sysroot
   ls -A /sysroot
   ```

   Warning: the next command deletes files. Remove every name from the `ls` output except
   `boot`, `ostree`, `.bootc-aleph.json` and `lost+found`. If you remove one of the first three,
   the VPS does not boot. For an old Debian system the list is about, with Debian's kernels and
   GRUB in `/boot`:

   ```sh
   cd /sysroot && rm -rf -- bin dev etc home initrd.img initrd.img.old lib lib64 media mnt opt proc root run sbin srv sys tmp usr var vmlinuz vmlinuz.old
   rm -rf -- /sysroot/boot/grub /sysroot/boot/config-* /sysroot/boot/initrd.img-* /sysroot/boot/System.map-* /sysroot/boot/vmlinuz-*
   ls -A /sysroot /sysroot/boot
   ```

6. Run the bootstrap part of the playbook as root. This creates `todd`, writes the network
   configuration, layers the packages and reboots once.

   ```sh
   ansible-playbook -i fluxer.vps.greyrock.io, ansible/fluxer/playbook.yaml -e ansible_user=root --tags users,network,packages,firewall,ssh
   ```

   After the reboot, `rpm-ostree status` must show the booted deployment (`●`) with the layered
   packages. A staged deployment can fail to finalize and boot the old one; run the command
   again if it did.

7. Bring up Docker and the backup tooling, without doco-cd:

   ```sh
   ansible-playbook -i fluxer.vps.greyrock.io, ansible/fluxer/playbook.yaml --tags wireguard,docker,backup
   ```

8. Restore Fluxer's data into a new `fluxer-data` volume, with the restore command from
   [Restore](../../docker/fluxer/README.md#restore). No Fluxer container exists yet, so use the
   image from `docker/fluxer/03-fluxer/docker-compose.yaml` in place of
   `$(sudo docker inspect -f "{{.Config.Image}}" fluxer)`. Then delete the staged archive:

   ```sh
   sudo find /var/lib/docker/volumes/fluxer-data/_data/backups -type f -delete
   ```

9. Run the full playbook. It starts doco-cd, which deploys the stacks, Fluxer on the restored
   volume.

   ```sh
   ansible-playbook -i fluxer.vps.greyrock.io, ansible/fluxer/playbook.yaml
   ```

## Checks

After a reinstall or a change to the stacks:

- `https://fluxer.cadshosting.com/_health` and `/api/v1/_health` answer 200 with a valid
  certificate, and gatus-cadshosting is green.
- A login shows existing messages and uploads.
- The voice ports answer: 7881/tcp and 7882/udp.
- CrowdSec reads logs, not only runs. Every source (sshd, Caddy) shows lines read:
  `sudo docker exec crowdsec cscli metrics show acquisition`. On the LAPI, machine `fluxer` and
  bouncer `fluxer` show a recent heartbeat.
- `sudo docker exec crowdsec cscli scenarios list | grep gafam` shows `custom/gafam-asn`.
- `sudo wg show wg-home` shows a recent handshake, and Prometheus scrapes
  `fluxer.internal.greyrock.io:9100` (`up` is 1).
- A backup by hand reaches R2, and the Gatus `fluxer backup` heartbeat turns green.
- `sudo ipset list countries-blocked | head` shows networks.

## Design notes

- Docker comes from the Fedora `moby-engine` package. A systemd drop-in starts dockerd without
  `--selinux-enabled`, because CrowdSec reads `/var/log` and the journal through bind mounts.
  CrowdSec's journal source needs the `-debian` image, the host's `/etc/machine-id` and its
  acquisition files directly in `acquis.d`; without any one it reads nothing, without an error.
  A second drop-in starts Docker after `wg-home`, because node-exporter binds only the tunnel
  address.
- The CrowdSec firewall bouncer runs as a container from `docker/fluxer/04-crowdsec-bouncer`,
  with host networking and `NET_ADMIN`, as on public-edge. Its key is registered on the
  cluster's LAPI, not here.
- `wg-home` (`10.254.46.2/32`) dials office-gw's `wg-fluxer` on port 51833 at
  `home-wan.greyrock.io`. Only the router and kerfuffle are routed through it. It is in
  firewalld's `wg-home` zone, which accepts only node-exporter (9100) from kerfuffle; office-gw
  drops anything new that fluxer starts towards home.
- DNS is Quad9, set in the static network configuration. Nothing on the host depends on home DNS.
- A systemd timer refreshes the GeoIP country blocks at boot and every Sunday.
- The host follows the `quay.io/fedora/fedora-iot:44` tag. rpm-ostreed stages updates daily,
  `update-reboot.timer` reboots into a staged update every Sunday at about 05:00 (host time,
  UTC), and greenboot rolls back a deployment that fails its health checks. `bootc upgrade`
  does not work here, because the host has layered packages.
- To go to a new Fedora release, run
  `sudo rpm-ostree rebase ostree-unverified-registry:quay.io/fedora/fedora-iot:<release>` and
  reboot.
