# scrypted-worker

Fedora IoT host on the Internal VLAN (VLAN 10) that is Scrypted's detection worker: a Scrypted
cluster client of the cluster server on kerfuffle (the `scrypted` HelmRelease, see
[its README](../../kubernetes/apps/home-automation/scrypted/README.md)). It runs object
detection with OpenVINO on its Intel NPU. A Minisforum M1 Pro-125H (Core Ultra 5 125H, 1 TB
NVMe, `enp86s0`) on office-c08zp `1/1/1`. Its JetKVM is `kvm-scrypted-worker` (`10.1.20.22`,
office-c08pf `2/1/3`).

It has to share the server's network with no NAT or firewall in between, which is why it is on
VLAN 10 with the server's internal address (10.1.10.2).

## Stacks

Deployed by doco-cd from this directory (see [How things operate](../../docs/operations.md#docker-hosts-dockerhost)).

| Stack          | What it does                                                                                     |
| -------------- | ------------------------------------------------------------------------------------------------ |
| `01-exporters` | node-exporter and smartctl-exporter, scraped by the cluster's Prometheus.                         |
| `02-scrypted`  | Scrypted as cluster client `scrypted-worker` (labels `compute`, `transcode`, `@scrypted/openvino`), host network, with `/dev/dri` and `/dev/accel` (the NPU). Its image tag is the server's; Renovate bumps both in one PR. |

Scrypted reads the cluster secret from `/var/opt/scrypted/volume/.env` (its volume), which the
playbook writes from OpenBao (`kv/cluster/scrypted`, key `cluster-secret`) on every run of the
`scrypted` tag. The stacks read no secrets, so doco-cd runs without a secret provider. doco-cd
still has its own API key and webhook secret (`kv/ansible/scrypted-worker/doco-cd`, keys
`api_secret` and `webhook_secret`), which the playbook writes to `/var/opt/doco-cd`. Both are read
with the owner's login (`scripts/openbao/README.md`, "Owner logins").

The volume holds nothing to back up: plugins and their settings live on the server, which forks
them to the worker.

## Host configuration

`ansible/scrypted-worker/playbook.yaml` configures the host: layered packages (Docker, and
the firmware Fedora IoT lacks: `intel-gpu-firmware`, without which i915 declares the GPU
wedged, and `intel-npu-firmware`, without which the NPU has no `/dev/accel`), updates staged
daily and booted by a weekly reboot (Sundays 05:00) with greenboot to roll back,
NetworkManager (DHCP, reserved in NetBox), firewalld, Docker, Scrypted's `.env` and doco-cd in
`/var/opt/doco-cd`.

firewalld's public zone allows SSH and node-exporter. Scrypted peers connect to the worker on
ports it picks at random, so the cluster server's addresses are in the `trusted` zone:
10.1.10.2, which the worker connects to, and kerfuffle's 10.1.20.10, which the server's
connections back to the worker come from (the pod has no route to VLAN 10 on its internal
interface, so they leave through the cluster network). Without the second, plugins forked to
the worker fail with `connect EHOSTUNREACH 10.1.10.16:<port>`.

```sh
ansible-playbook -i scrypted-worker.internal.greyrock.io, ansible/scrypted-worker/playbook.yaml
```

It creates `todd` and `tank` (passwordless sudo, the keys in `ansible/todd.pub` and `ansible/tank.pub`) and disables root and password SSH
logins.

## Checks

```sh
# NPU and GPU device nodes on the host
/usr/bin/ssh scrypted-worker.internal.greyrock.io 'ls -l /dev/accel /dev/dri'

# The worker joined the server
kubectl -n home-automation logs deploy/scrypted --since=10m | grep -A10 'Cluster client authenticated'
```

Plugins → Cluster Processes → Workers lists `scrypted-worker`, and the OpenVINO plugin's
console shows it forked there with the NPU among its devices.

## Reinstall

Warning: a reinstall wipes the disk. Detection is off until `02-scrypted` runs again;
recording continues on kerfuffle.

1. In the firmware, turn off Secure Boot (netboot.xyz is unsigned) and boot from the network:
   UEFI HTTP boot if offered, otherwise PXE. Both reach netboot.xyz from Kea on VLAN 10 (see
   [dns-01's README](../dns-01/README.md#network-boot)). Set the Fedora mirror and start Fedora
   44 Server's text install as in dns-01's README, Reinstall step 2.
2. Start sshd in Anaconda's shell as in dns-01's README, Reinstall step 3. Read the interface
   name (`ip -br link`) and serial (`cat /sys/class/dmi/id/product_serial`) for NetBox and
   `lan_interface`.
3. Over SSH, as root, install Fedora IoT on the disk as in dns-01's README, Reinstall step 4.
   Check what is on the disk first (`lsblk -f`) and use `/dev/nvme0n1`. Deactivate any old LVM volume
   groups on it first (`vgchange -an`), or the wipe finds them busy.
4. Delete the installer's lease and the host's old one for its address on both Kea servers
   (`lease4-del`), then reboot from the installer.
5. On your workstation, remove the old host key and run the bootstrap part of the playbook as
   root. It creates `todd`, layers the packages and reboots once, and sets up the network and
   the firewall.

   ```sh
   ssh-keygen -R scrypted-worker.internal.greyrock.io
   ansible-playbook -i scrypted-worker.internal.greyrock.io, ansible/scrypted-worker/playbook.yaml -e bootstrap_user=root --tags users,system,packages,updates,network,firewall
   ```

6. Run the full playbook. It writes Scrypted's `.env` and starts doco-cd, which deploys the
   stacks.

   ```sh
   ansible-playbook -i scrypted-worker.internal.greyrock.io, ansible/scrypted-worker/playbook.yaml
   ```

7. Run the checks above.
