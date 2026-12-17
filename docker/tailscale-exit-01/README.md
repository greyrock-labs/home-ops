# tailscale-exit-01

Fedora IoT host on the Servers VLAN (`10.1.20.20`) that is the Tailscale subnet router and
exit node: remote devices on the tailnet reach the home networks, and can send all their
traffic out through home. A Supermicro A2SDi-4C-HLN4F with one 1 TB NVMe; only `eno1` is
cabled. Its BMC is `kvm-tailscale-exit-01` (`10.1.20.21`).

## Stacks

Deployed by doco-cd from this directory (see [How things operate](../../docs/operations.md#docker-hosts-dockerhost)).

| Stack          | What it does                                                                                     |
| -------------- | ------------------------------------------------------------------------------------------------ |
| `01-exporters` | node-exporter and smartctl-exporter, scraped by the cluster's Prometheus.                         |
| `02-tailscale` | Tailscale on the host network. Advertises the exit node and the home prefixes (VLANs 10, 20, 30, 50, 60, 99 and the load-balancer pool `10.1.25.0/24`), with source NAT. The `state` volume (`02-tailscale_state`) holds the node's identity. |

Tailscale DNS is not accepted on the host (`TS_ACCEPT_DNS=false`). The stacks read no secrets,
so doco-cd runs without a secret provider. doco-cd still has its own API key and webhook
secret (`kv/ansible/tailscale-exit-01/doco-cd`, keys `api_secret` and `webhook_secret`), which
the playbook reads from OpenBao with the owner's login (`scripts/openbao/README.md`, "Owner
logins") on every run of the `doco-cd` tag and writes to `/var/opt/doco-cd`.

## Host configuration

`ansible/tailscale-exit-01/playbook.yaml` configures the host: layered packages (Docker),
updates staged daily and booted by a weekly reboot (Sundays 04:00) with greenboot to roll
back, NetworkManager (DHCP, reserved in NetBox), firewalld (public zone, Tailscale transport,
node-exporter, forwarding for the subnet routes), Docker and doco-cd in `/var/opt/doco-cd`.

```sh
ansible-playbook -i tailscale-exit-01.internal.greyrock.io, ansible/tailscale-exit-01/playbook.yaml
```

It creates `todd` and `tank` (passwordless sudo, the keys in `ansible/todd.pub` and `ansible/tank.pub`), disables root and password SSH
logins and allows only post-quantum SSH key exchange.

## Reinstall

Warning: a reinstall wipes the disk. Remote devices lose the home routes and the exit node
until `02-tailscale` runs again.

The node keeps its identity (name, tailnet address, approved routes and exit node) through its
state file, which is carried over by hand and never logged in again. Nothing else on the host
needs a backup.

1. Copy the state to another home host (here dns-02), never to a workstation, and compare the
   checksums. Use `/usr/bin/ssh` for the pipe.

   ```sh
   /usr/bin/ssh tailscale-exit-01.internal.greyrock.io 'sudo cat /var/lib/docker/volumes/02-tailscale_state/_data/tailscaled.state' | /usr/bin/ssh dns-02.internal.greyrock.io 'sudo install -m 0600 /dev/stdin /root/tailscaled.state'
   /usr/bin/ssh tailscale-exit-01.internal.greyrock.io 'sudo sha256sum /var/lib/docker/volumes/02-tailscale_state/_data/tailscaled.state'
   /usr/bin/ssh dns-02.internal.greyrock.io 'sudo sha256sum /root/tailscaled.state'
   ```

2. Boot netboot.xyz from the BMC console over PXE (F11, the `UEFI: PXE IP4` entry for `eno1`).
   The board has no UEFI HTTP boot; dns-01's `08-netbootxyz` serves the boot file over TFTP (see
   [dns-01's README](../dns-01/README.md#network-boot)), so dns-01 must be up. Set netboot.xyz's
   Fedora mirror in its iPXE shell and start Fedora 44 Server's text install as in dns-01's
   README, Reinstall step 2.
3. In Anaconda's shell (Ctrl+B, then 2), start sshd with your key. The BMC console cannot paste,
   so serve a short script from the workstation (`python3 -m http.server` in a directory holding
   it) that writes `/root/.ssh/authorized_keys` and starts sshd as in dns-01's README, Reinstall
   step 3, and type only `curl http://<workstation>:8000/s | sh`.
4. Over SSH, as root, install Fedora IoT on the NVMe as in dns-01's README, Reinstall step 4,
   with `/dev/nvme0n1` as the disk. Check what is on the disk first (`lsblk -f`).
5. Delete the installer's lease and the host's old one for `10.1.20.20` on both Kea servers
   (`lease4-del`), then reboot from the installer.
6. On your workstation, remove the old host key and run the bootstrap part of the playbook as
   root. It creates `todd`, layers the packages and reboots once, and sets up the network and
   the firewall.

   ```sh
   ssh-keygen -R tailscale-exit-01.internal.greyrock.io
   ansible-playbook -i tailscale-exit-01.internal.greyrock.io, ansible/tailscale-exit-01/playbook.yaml -e bootstrap_user=root --tags users,system,packages,updates,network,firewall
   ```

7. Put the state in the volume before doco-cd starts Tailscale, with the labels Compose sets,
   give it the volume's SELinux label (written by `install`, it gets `container_var_lib_t`, and
   tailscaled fails with `permission denied` on it), then delete the copy:

   ```sh
   /usr/bin/ssh tailscale-exit-01.internal.greyrock.io 'sudo docker volume create --label com.docker.compose.project=02-tailscale --label com.docker.compose.volume=state 02-tailscale_state'
   /usr/bin/ssh dns-02.internal.greyrock.io 'sudo cat /root/tailscaled.state' | /usr/bin/ssh tailscale-exit-01.internal.greyrock.io 'sudo install -m 0600 /dev/stdin /var/lib/docker/volumes/02-tailscale_state/_data/tailscaled.state'
   /usr/bin/ssh tailscale-exit-01.internal.greyrock.io 'd=/var/lib/docker/volumes/02-tailscale_state/_data; sudo chcon --reference=$d $d/tailscaled.state; sudo sha256sum $d/tailscaled.state'
   /usr/bin/ssh dns-02.internal.greyrock.io 'sudo rm /root/tailscaled.state'
   ```

8. Run the full playbook. It starts doco-cd, which deploys the stacks.

   ```sh
   ansible-playbook -i tailscale-exit-01.internal.greyrock.io, ansible/tailscale-exit-01/playbook.yaml
   ```

9. Check: `sudo docker exec tailscale tailscale status` shows the node with its old tailnet
   address, the admin console shows its routes and exit node approved, and a remote device
   reaches a home address and uses the exit node.
