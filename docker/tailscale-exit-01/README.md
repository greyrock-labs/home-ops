# tailscale-exit-01

rpm-ostree host on the Servers VLAN (`10.1.20.20`) that is the Tailscale subnet router and
exit node: remote devices on the tailnet reach the home networks, and can send all their
traffic out through home.

## Stacks

Deployed by doco-cd from this directory (see [How things operate](../../docs/operations.md#docker-hosts-dockerhost)).

| Stack          | What it does                                                                                     |
| -------------- | ------------------------------------------------------------------------------------------------ |
| `01-exporters` | node-exporter and smartctl-exporter, scraped by the cluster's Prometheus.                         |
| `02-tailscale` | Tailscale on the host network. Advertises the exit node and the home prefixes (VLANs 10, 20, 30, 50, 60, 99 and the load-balancer pool `10.1.25.0/24`), with source NAT. The `state` volume holds the node's identity. |

Tailscale DNS is not accepted on the host (`TS_ACCEPT_DNS=false`).

## Host configuration

`ansible/tailscale-exit-01/playbook.yaml` configures the host: packages through rpm-ostree,
automatic staged updates, NetworkManager, firewalld (public zone, Tailscale transport, node-exporter,
forwarding for the subnet routes), Docker and doco-cd.

```sh
ansible-playbook -i tailscale-exit-01.internal.greyrock.io, ansible/tailscale-exit-01/playbook.yaml
```

It creates `todd` (passwordless sudo, key from 1Password) and disables root and password SSH
logins. On a fresh install with only root, run it the first time as root with the password:

```sh
ansible-playbook -i tailscale-exit-01.internal.greyrock.io, ansible/tailscale-exit-01/playbook.yaml -e bootstrap_user=root -k
```
