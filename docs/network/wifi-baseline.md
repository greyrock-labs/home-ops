# Wi-Fi baseline

Ruckus Unleashed, nine APs (each one's firmware is in NetBox). An
R750, `unleashed-master`, is the preferred and dedicated master and broadcasts no Wi-Fi; the
other eight serve the clients. If it fails, another AP takes the role:
`unleashed.internal.greyrock.io` (10.1.99.2) follows whichever AP currently holds it, and each AP also has its own A record under `internal.greyrock.io`. Wi-Fi clients never see that
record: Unleashed intercepts their lookups of `unleashed.internal.greyrock.io` and answers
with the master AP's own address.

Configs are not stored here. This documents the decisions
and the settings that deviate from defaults.

## APs

All nine are on VLAN 99 with static addresses (mask /24, gateway 10.1.99.1, DNS the
DNS servers 10.1.20.23 and 10.1.20.25). Their switch ports carry VLAN 99 untagged and 10, 4000
and 4001 tagged; see [switch-baseline.md](switch-baseline.md). Names, models, addresses,
MACs and switch ports are in [NetBox](https://netbox.greyrock.io) (role Access Point).

Dedicated master is only offered while the master is a high-end model (the R750 and R770, by the
UI's tooltip), and according to a
[Ruckus forum reply](https://community.ruckuswireless.com/t5/Unleashed/Dedicated-Master-removal/m-p/53426)
turning it off takes a factory reset of that AP.

AFC (6 GHz standard power) uses Minimum Floor 0 and Maximum Floor 1: ground floor is 0.
Setting both to 0 disables AFC.

### Radios

5 and 6 GHz channels are on Auto. 2.4 GHz is held on one channel, set on the System Default
AP group:

| 2.4 GHz setting          | Value                                |
| ------------------------ | ------------------------------------ |
| Allowed channels         | 6 only (Channel stays Auto)          |
| Auto-channel method      | Background Scanning (not ChannelFly) |
| Background scan interval | 600 s (5 GHz 60 s, 6 GHz 20 s)       |
| TX power                 | Min                                  |
| Radios serving 2.4 GHz   | all but the master                   |
| Channelization           | 20 MHz                               |

Only Grey Rock IoT is bound to 2.4 GHz.

#### Why 2.4 GHz is held on channel 6

The Kasa (KP125M, 2.4 GHz only) plugs and other IoT clients do not follow an AP's
channel-switch announcement. When an AP changes channel they stay behind: Unleashed still
lists them as connected, they pass no traffic (orange LED on a Kasa), and Matter marks them
unavailable until they reconnect or are power-cycled. Stranded clients retrying and probing
also show up as "busy" airtime on nearby radios.

ChannelFly moves channels often, mostly in the early morning, and each move drops the plugs on
that AP within the next few hours. So 2.4 GHz uses Background Scanning with channel 6 as the
only allowed channel, on every AP but the master, at Min power. Held this way there are no channel changes, no
plug drops and no AP above 7% busy; with ChannelFly the same radios show busy spells of 20–78%.

These do not fix it on their own: a different TX power, a longer background scan interval,
turning 2.4 GHz off on some APs, or removing channel 11 (adjacent to Thread on channel 25).

Not the cause: AP hardware, the switches, directed multicast (threshold 1 = off), PoE and
cabling, or Thread and other interference. A Razer wireless mouse in the game room raises that
AP's busy figure while in use, without causing drops.

If 2.4 GHz misbehaves, check for channel changes first, then use the per-AP
`get airtime wifi0` reading (see [CLI](#cli)).

After an AP reboot, its 2.4 GHz WLAN takes about five minutes to come back, and clients that
moved to another AP in the meantime stay there.

## WLANs

The four WLANs (Grey Rock, Grey Rock IoT, Grey Rock Work, Grey Rock Guest) are in
[NetBox](https://netbox.greyrock.io) under Wireless LANs. `netbox-inbound` keeps their VLAN
and security in step with the controller every hour. Each one's comments hold its bands and
the settings that deviate from defaults, with the reasons; edit those in NetBox, the sync
does not touch comments.

## CLI

`ssh unleashed.internal.greyrock.io` answers with its own `Please login:` prompt; the
username and password are the admin login in the owner's 1Password item "Ruckus Unleashed", the
same login as the web interface; agents have no access to it. Key
auth does not work.
`enable` needs no further password. Read-only commands worth knowing:

| Command                                     | Shows                                                              |
| ------------------------------------------- | ------------------------------------------------------------------ |
| `show ap all`                               | every AP's radios: channel, channelization, Tx power, WLAN service |
| `show ap-group name "System Default"`       | group radio defaults                                               |
| `show wlan name "Grey Rock IoT"`            | WLAN settings, including some the UI does not show                 |
| `show current-active-clients all`           | every client: AP MAC, channel, signal, connect time, IP, hostname  |
| `show performance ap-radio2-4 mac <ap mac>` | per-radio RF pollution, estimated capacity, client count           |

Output pages with `--More--`; script it with `expect` and send a space on each prompt.
`show performance` sometimes returns a radio's MAC with no figures; ask again.

Each AP also answers SSH on its own address with the same login and drops into the AP CLI
(`rkscli:`). On the master, the controller CLI gets there with `ap-mode` (leave with `quit`).
`wifi0` is 2.4 GHz, `wifi1` 5 GHz, `wifi2` 6 GHz.

| AP command          | Shows                                                              |
| ------------------- | ------------------------------------------------------------------ |
| `get channel wifi0` | channel in use                                                     |
| `get airtime wifi0` | channel use %: total, busy (other BSSs and noise), own tx, own rx  |
| `get boarddata`     | serial (first four digits are week and year of manufacture), board |

`tools/unleashed_airtime.sh` reads channel and airtime from every AP at once.

## Wi-Fi Calling profiles

The AP snoops DNS for each profile's hostnames to prioritise carrier ePDG traffic. Each
profile lists only hostnames that resolve:

| Profile     | Hostnames                                                                                                                                                            |
| ----------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| AT&T        | `epdg.epc.att.net`, `epdg.epc.mnc410.mcc310.pub.3gppnetwork.org`, `epdg.epc.mnc280.mcc310.pub.3gppnetwork.org`, `sentitlement2.mobile.att.net`, `vvm.mobile.att.net` |
| Verizon     | `wo.vzwwo.com`, `233.sub-141-207-229.myvzw.com`                                                                                                                      |
| T-Mobile    | `ss.epdg.epc.geo.mnc260.mcc310.pub.3gppnetwork.org`, `epdg.epc.mnc260.mcc310.pub.3gppnetwork.org`, `crl.t-mobile.com`                                                |
| US Cellular | `epdg.epc.mnc580.mcc311.pub.3gppnetwork.org`                                                                                                                         |
| Others      | `epdg.epc.mnc006.mcc454…`, `epdg.epc.mnc001.mcc505…`, `epdg.epc.mnc002.mcc505…`, `epdg.epc.mnc720.mcc302…` (all `.pub.3gppnetwork.org`)                              |

There is no Sprint profile; its names do not resolve. The IP
column is left blank: the ePDG names rotate between addresses, so a fixed IP is stale
part of the time.

The master AP logs `stamgr ... sta is not found by dst mac <router MAC> ... FQDN-IP
wificalling, fail!` at severity error when one of these lookups is answered to the
router rather than to a wireless client.

## Client names

Unleashed shows whatever a device calls itself, which for IoT gear means many clients
sharing one model name. Clients are renamed to the description of their NetBox
reservation (the IP address with that MAC in its comments). A rename
sticks after the client disconnects, and the controller holds up to 520 of them.

Renaming in bulk through the UI is slow; the same call the Save button makes can be
replayed against `/admin/_cmdstat.jsp` from a logged-in session:

```xml
<ajax-request action='docmd' xcmd='rename' updater='stamgr.<ts>.<rand>' comp='stamgr'>
  <xcmd cmd='rename' tag='client' client='<mac>' rename='<name>'/>
</ajax-request>
```

Names must be XML-escaped (`&apos;` for apostrophes). Verify afterwards with a `getstat`
request for `<client LEVEL='1' client-type='3'/>`, which returns each client's `hostname`.

## Certificate

`wifi-cert-updater-ruckus` (`kubernetes/apps/network/wifi-cert-updater-ruckus/`) pushes the
`*.internal.greyrock.io` certificate nightly at 03:00 and reboots the controller only when
the served certificate changed. It logs in as `certupdater`, an Unleashed user with an
Admin-level role, using OpenBao `kv/cluster/cert-updater`; repeated failed logins lock the
account (`API_CommonUserAdminLock`). See
[docs/wifi-cert-updater-ruckus/design.md](../wifi-cert-updater-ruckus/design.md).

## Backup

`unleashed-backup` (`kubernetes/apps/network/unleashed-backup/`) saves the controller's own backup file nightly at
02:30, keeping 30 daily and 12 monthly copies. How to restore one is in its
[README](../../kubernetes/apps/network/unleashed-backup/README.md#restoring).

## Logging

The APs and the six ICX switches log to the controller (`logging host 10.1.99.2`), which
forwards to VictoriaLogs at `10.1.25.44`; see [syslog.md](syslog.md). Client MACs in AP logs are lower case
(`3c:6a:d2:97:70:5c`), while the router's DHCP log uses upper case.
