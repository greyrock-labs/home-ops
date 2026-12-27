# Office L3 routing

`office-crs309` holds the VLAN 10 and 20 gateways (10.1.10.1, 10.1.20.1), so traffic between
internal and servers is routed in its switch chip instead of crossing the RB5009. Everything
else is on `office-gw`: VLANs 30/50/60/99/4000/4001, WAN, firewall and the WireGuard tunnels.
DHCP and DNS are on dns-01 and dns-02 ([dns-dhcp.md](../../dns-dhcp.md)).

| Item              | office-gw                                  | office-crs309                             |
| ----------------- | ------------------------------------------ | ----------------------------------------- |
| Transit VLAN 4090 | 10.255.0.1/30, fdc0:ffee:215:fe::1         | 10.255.0.2/30, fdc0:ffee:215:fe::2        |
| VLAN 10/20        | routes via 10.255.0.2                      | 10.1.10.1/24, 10.1.20.1/24, RA            |
| BGP               | AS 64513, sessions from 10.255.0.1         | AS 64516, sessions from 10.1.20.1         |
| DHCP              | relays for the VLANs it routes             | VLAN 10 relay to 10.1.20.29 and .30       |
| mDNS repeat       | -                                          | vlan10-internal, vlan20-servers           |
| IPv6 public       | delegates a /59 to the switch (script)     | `office-pd` pool, subnet IDs `a` and `14` |

`gen_crs309.py office` ([tools](../README.md)) generates the switch's side of all of this. The
numbered `.rsc` files here are one-time imports and are not used to build or restore a device.

## IPv6 delegation

`office-gw` delegates the /59 at subnet IDs `00`-`1f` of the Spectrum /56 to the switch, which
takes VLAN 10's `0a` and VLAN 20's `14` from it. The `sync-office-pd` script
([sync-office-pd.rsc](../../sync-office-pd.rsc)) keeps the binding current, every minute and on
each Spectrum DHCPv6 event. The binding is tied to the switch's DUID, so replacing
`office-crs309` means updating the script. From this directory:

```sh
GW=admin@10.1.99.1; SW=admin@10.255.255.10   # office-crs309 management loopback
ssh $SW ':put [/ipv6 dhcp-client get [find comment~"office-gw"] duid]'
```

Put that DUID in a local copy of the script and load it on the router. The `:if` line creates
the script if the router does not have it; the upload is removed only at the end:

```sh
DUID=0x...   # from above
sed -e "s/FILL-DUID/$DUID/" -e 's/applyChanges false/applyChanges true/' ../../sync-office-pd.rsc > /tmp/sync-office-pd.rsc
scp /tmp/sync-office-pd.rsc $GW: && rm /tmp/sync-office-pd.rsc
ssh $GW ':if ([:len [/system script find name=sync-office-pd]] = 0) do={ /system script add name=sync-office-pd policy=read,write,test }'
ssh $GW '/system script set [find name=sync-office-pd] source=[/file get sync-office-pd.rsc contents]'
ssh $GW '/system script run sync-office-pd; /ipv6 dhcp-server binding print detail'
ssh $SW '/ipv6 dhcp-client print detail; /ipv6 pool print'
ssh $GW '/file remove sync-office-pd.rsc'
```

Want: one binding `<spectrum /56 base>::/59`, the client `bound`, and pool `office-pd` with that
/59. If the script is new on the router, add its triggers too:

```sh
ssh $GW '/system scheduler add name=sync-office-pd interval=1m on-event="/system script run sync-office-pd" policy=read,write,test'
ssh $GW '/ipv6 dhcp-client set [find comment=spectrum] script="/system script run sync-office-pd"'
```

## Checks

```sh
ssh $SW '/interface ethernet switch print; /routing bgp session print; /ip route print where dst-address in 10.1.25.0/24; /ip dhcp-relay print'
ssh $GW '/routing bgp session print; /ip route print where bgp'
ping -c3 10.1.10.1; traceroute -n -m3 10.1.20.12; traceroute -n -m3 10.1.25.42
dig +short k8s.internal.greyrock.io
curl -sI https://grafana.greyrock.io | head -1; ping6 -c3 google.com
kubectl -n default run dnscheck --rm -it --restart=Never --image=alpine -- nslookup dl-cdn.alpinelinux.org
uv run --no-project --with websockets python ../../../homeassistant/matter-check.py --live
```

Want: `l3-hw-offloading=yes`; two BGP sessions on each device; the switch's /32s flagged `H`
(hardware); from VLAN 10, one hop to 10.1.20.12 and 10.1.25.42 (10.1.10.1, then the target);
DNS, Grafana, IPv6, the Alpine lookup and Matter all fine.

## Notes

- **MAC Winbox / MAC Telnet** to office-crs309 do not work with L3 offload on (98DX8xxx drops
  them). Use its IP.
- **Firewall:** traffic between VLAN 10 and 20, and VLAN 10 to the service /32s, does not cross
  the RB5009, and nothing filters it. Everything to or from VLANs 30/50/60/99/guest/work goes
  through the RB5009's rules, symmetrically.
- **DNS to a gateway address:** the switch does not answer DNS on 10.1.10.1 or 10.1.20.1, so a
  device that asks its gateway (e.g. the Tesla Wall Connector, 10.1.10.39) gets no answer.
- If the switch loses its BGP routes, VLAN 10 to the /32s still works through the RB5009
  (asymmetric, slower).
