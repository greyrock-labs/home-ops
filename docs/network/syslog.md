# Syslog

Network gear logs to VictoriaLogs over UDP syslog at `10.1.25.44:514`, a Cilium
LoadBalancer in front of the `syslog-udp` listener on `:5140`
(`kubernetes/apps/observability/victoria-logs/`). Every record carries
`log_source=syslog`. The server's `CiliumNetworkPolicy` admits syslog only from
`10.0.0.0/8`; a sender outside that range is dropped silently. Port 6666 of the same address is for the
NixOS router's kernel messages ([Monitoring](../monitoring/README.md#logs)).

Senders: the RB5009 and all three CRS309s directly, the Unleashed APs, and the six ICX by
way of Unleashed (its syslog server setting points at `10.1.25.44`).

## MikroTik senders

Each sends from its management address, its primary IPv4 in NetBox (`office-crs309`'s is
its loopback):

```
/system logging action add name=victorialogs target=remote remote=10.1.25.44 remote-port=514 src-address=<own source IP> remote-log-format=syslog syslog-facility=local0
/system logging add topics=dhcp,!debug action=victorialogs
/system logging add topics=error action=victorialogs
/system logging add topics=warning action=victorialogs
/system logging add topics=critical action=victorialogs
```

Gotchas:

- **`remote-log-format=syslog` is the one that matters.** WinBox labels it "BSD syslog" in
  the Remote Log Format dropdown; the values are `cef`/`default`/`syslog`. Left at
  `default`, RouterOS sends no PRI and no hostname, and the record lands with null
  facility, severity and app_name.
- `syslog-time-format=bsd-syslog` is a different property (Timestamp Format) and does not
  fix that. `bsd-syslog=yes` is not a valid property in RouterOS 7.
- **Without `src-address` the router identifies itself as `10.255.0.1`**, its transit
  address, because routing picks that interface toward the cluster (the service /32s are
  reached via `office-crs309`). Pin it to the management address.
- The action name is deliberately identical on all four devices, so the configs match;
  `hostname` is what identifies the sender. That action name also becomes `app_name` for
  anything that isn't a firewall rule.

Unlike the Ruckus gear, these parse fully: `hostname` is the device identity, `facility`
is 16 (local0), and severity comes from the topic.

`!debug` on the dhcp rule drops the per-field packet dumps (every DHCPv4 request/ack and
the 2.5-minute office PD renew), about 40k records a day. Lease `assigned`/`deassigned` and
the WAN client's `got`/`lost IP address` lines are info and still arrive.

### Firewall logging

`office-gw` only, with `/system logging add topics=firewall action=victorialogs`. Rules
carry `log=yes` and a `log-prefix`, and **the prefix arrives as `app_name`**:

| Chain        | Rule                                  | Prefix         |
| ------------ | ------------------------------------- | -------------- |
| input        | drop invalid                          | `in-invalid`   |
| forward      | cameras: no forwarding out of vlan 60 | `cam-block`    |
| forward      | guest: no lan                         | `guest-lan`    |
| forward      | guest: no cameras                     | `guest-cam`    |
| forward      | drop invalid                          | `fwd-invalid`  |
| input (v6)   | drop invalid                          | `in6-invalid`  |
| forward (v6) | drop invalid                          | `fwd6-invalid` |
| forward (v6) | drop packets with bad src ipv6        | `bad6-src`     |
| forward (v6) | drop packets with bad dst ipv6        | `bad6-dst`     |
| forward (v6) | rfc4890 drop hop-limit=1              | `rfc4890`      |
| forward (v6) | guest: no lan                         | `guest6-lan`   |
| forward (v6) | guest: no cameras                     | `guest6-cam`   |

The WAN-facing drops are deliberately **not** logged - v4 `drop all not coming from LAN`
and `drop all from WAN not DSTNATed`, and both v6 `drop everything else not coming from
LAN` rules. That is internet background noise.

### Telling MikroTik from Ruckus

**`hostname:*` does not do it.** VictoriaLogs falls back to the source IP when a sender
omits the hostname, so the APs match it too, as `hostname="10.1.99.13"` and so on. Filter
on the names, or exclude the addresses:

```
_time:24h log_source:syslog -hostname:~"^[0-9]"          (MikroTik only)
_time:24h log_source:syslog hostname:"office-gw"
_time:24h log_source:syslog hostname:"office-gw" app_name:"cam-block"
```

`facility` does not separate them either - the APs also send local0.

## What the senders actually put on the wire

Captured with `talosctl pcap` on k8s-01. None of it is clean RFC3164:

- **No sender includes a HOSTNAME field.** Every packet is `<PRI>timestamp tag: msg`.
  Nothing can be parsed into `hostname`.
- **ICX lines are relayed by the Unleashed master AP, not sent by the switches.** The
  master wraps each switch line in its own header, giving a double timestamp:
  `<239>Sep 22 10:55:43  Sep 22 10:55:48 <switch-name> MGMT Agent: ...` The parser then
  reads `Sep` as `app_name` and yields a bogus `facility=29`. The switch name only exists
  in the message text.
- **Clocks disagree.** Some APs stamp UTC, some local time, and RFC3164 carries no zone.
- **Some APs append `\n\x00`**, and the newline split produces a separate NUL-only record
  with no facility. Others append a bare `\x00`. Some put a space after `<PRI>`.

## Listener settings

Because of the above, the listener is configured to rely on the network rather than the
header:

- `useRemoteIP` records the sender in `remote_ip`, and `streamFields: ["remote_ip"]`
  makes each sender its own stream. This is the only reliable identity.
- `useLocalTimestamp` sets `_time` to receive time; the header's value is kept in
  `timestamp`. Without it, a UTC-stamping AP parsed as `America/New_York` lands four hours
  off.
- `externalTrafficPolicy: Local` on the Service keeps the source address from being
  SNATed if the LB IP is ever announced from a node without the pod.

Consequences to keep in mind when querying:

- Relayed ICX lines carry the **master AP's** `remote_ip` (`unleashed-master`). Filter switches by message text, e.g.
  `_msg:~"garage-c08zp"`. Giving each switch its own `remote_ip` would mean pointing its
  `logging host` directly at `10.1.25.44`, which Unleashed may overwrite.
- NUL records have no ingest-side filter; exclude them with `facility:*`.

## What is useful in it

Most volume is debug-level radio and housekeeping noise: `chanflybg`, `kernel` wlan scans,
`collectd`, inter-AP `matrix`/`mosquitto`, and `APMgr` heartbeats.

The useful part is Wi-Fi client events from `hostapd` and `stamgr` - disassociate,
associate, key install, VLAN assignment and `AUTHORIZED`, each with the client MAC. A
power-cycled client produces no event when it drops (no deauth is sent); the reconnect is
what appears, starting with the AP clearing its stale entry.

The switches send almost nothing. A once-a-minute `Registrar Query Failure` line means the
RUCKUS One registrar is on; set `manager disable` on that ICX (see
[switch-baseline.md](switch-baseline.md)).

## Storage

Syslog shares the instance's 14-day retention and 20Gi volume with cluster logs. It runs
about 50 MB raw a day, roughly 175 MB on disk over 14 days - under 1% of the volume.

To recheck:

```
_time:24h log_source:syslog | stats count() n, sum_len(_msg) bytes
```

plus `vl_data_size_bytes` and `vl_free_disk_space_bytes` from `/metrics`.
