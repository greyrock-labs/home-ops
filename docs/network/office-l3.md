# Office L3 routing

`office-crs309` holds the gateways of VLANs 10 and 20 (10.1.10.1, 10.1.20.1), so traffic between internal and servers is routed
in its switch chip. Everything else is on the router, [`gateway`](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/gateway.md): VLANs 30, 50, 60, 99, 4000 and
4001, the WAN, the firewall and the WireGuard tunnels. DHCP and DNS are on dns-01 and dns-02 ([dns-dhcp.md](dns-dhcp.md)).

| Item              | gateway                                | office-crs309                             |
| ----------------- | -------------------------------------- | ----------------------------------------- |
| Transit VLAN 4090 | 10.255.0.1/30, fdc0:ffee:215:fe::1     | 10.255.0.2/30, fdc0:ffee:215:fe::2        |
| VLAN 10/20        | routes via 10.255.0.2                  | 10.1.10.1/24, 10.1.20.1/24, RA            |
| BGP               | AS 64513, from 10.255.0.1              | AS 64516, from 10.1.20.1                  |
| DHCP              | relays for the VLANs it routes         | VLAN 10 relay to 10.1.20.29 and .30       |
| mDNS repeat       | -                                      | vlan10-internal, vlan20-servers           |
| IPv6 public       | gives the switch a /59                 | `office-pd` pool, subnet IDs `a` and `14` |

`gen_crs309.py office` ([tools](tools/README.md)) generates the switch's side.

The /59 is tied to the switch's DUID, so replacing `office-crs309` means changing `mySystem.gateway.switchDuid` in nix-config. The
switch says it with `:put [/ipv6 dhcp-client get [find interface=vlan4090-transit] duid]`.

## Checks

```sh
SW=admin@10.255.255.10   # office-crs309's management loopback
ssh $SW '/interface ethernet switch print; /routing bgp session print; /ip route print where dst-address in 10.1.25.0/24; /ip dhcp-relay print; /ipv6 dhcp-client print detail; /ipv6 pool print'
ping -c3 10.1.10.1; traceroute -n -m3 10.1.20.12; traceroute -n -m3 10.1.25.42
```

Want: `l3-hw-offloading=yes`; every BGP session established; the /32s flagged `H` (hardware); the DHCPv6 client `bound` with a
/59 in `office-pd`; from VLAN 10, one hop to 10.1.20.12 and 10.1.25.42 (10.1.10.1, then the target).

## Notes

- **MAC Winbox and MAC Telnet** to office-crs309 do not work with L3 offload on (98DX8xxx drops them). Use its IP.
- **Firewall:** traffic between VLANs 10 and 20, and from them to the service /32s, does not cross the router, and nothing
  filters it. Everything to or from the other VLANs does, in both directions.
- **DNS to a gateway address:** the switch does not answer DNS on 10.1.10.1 or 10.1.20.1, so a device that asks its gateway
  (such as the Tesla Wall Connector, 10.1.10.39) gets no answer.
- If the switch loses its BGP routes, VLAN 10 loses the /32s: the router forwards nothing back to the network it came from, except
  DNS and time.
- **RouterOS 7 BGP:** an `instance` is mandatory and carries the AS; `as=` on a connection is rejected. The AFI parameter is
  `afi`. `router-id` comes from `/routing id` and is invalid on a connection.
