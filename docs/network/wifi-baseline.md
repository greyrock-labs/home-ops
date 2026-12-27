# Wi-Fi baseline

Ruckus Unleashed, nine APs (each one's firmware is in NetBox). An
R750, `unleashed-master`, is the dedicated master and broadcasts no Wi-Fi; the
other eight serve the clients. In dedicated mode no other AP can become master: while the R750 is
down, the APs wait for it and reconnect when it returns.
`unleashed.internal.greyrock.io` (10.1.99.2) is the management interface on the master, and each AP also has its own A record under `internal.greyrock.io`. Wi-Fi clients never see the
management record: Unleashed intercepts their lookups of `unleashed.internal.greyrock.io` and answers
with the master AP's own address.

Configs are not stored here. This documents the decisions
and the settings that deviate from defaults.

## APs

All nine are managed on VLAN 99, tagged. The R750 has a static address, 10.1.99.15 (mask /24,
gateway 10.1.99.1, DNS 10.1.20.23 and 10.1.20.25), with Access VLAN 99. The other eight use DHCP
with a reservation each, so a reset AP comes back on its own address; their IP setting in Unleashed
stays on DHCP. 10.1.99.16 is kept for a second dedicated master. The switch ports carry VLAN 1
untagged and 10, 99, 4000 and 4001 tagged; see [switch-baseline.md](switch-baseline.md). Names, models, addresses,
MACs and switch ports are in [NetBox](https://netbox.greyrock.io) (role Access Point).

Dedicated master is only offered while the master is a high-end model (the R750 and R770, by the
UI's tooltip), and according to a
[Ruckus forum reply](https://community.ruckuswireless.com/t5/Unleashed/Dedicated-Master-removal/m-p/53426)
turning it off takes a factory reset of that AP.

A preferred master cannot be set in dedicated mode, and none is needed. Before turning dedicated
mode on, make sure the preferred master is empty: a value set earlier stays in the configuration, out
of sight, and can no longer be cleared. If it names another AP, that AP keeps taking the master role
from the R750, and only a factory reset of the master, which also resets every AP connected to it,
clears it.

### How an AP joins

A new or reset AP needs no setup of its own:

1. It boots untagged on VLAN 1 and gets a 10.1.1.x address from Kea, with option 43 naming the two
   master addresses ([dns-dhcp.md](dns-dhcp.md#kea-dhcp)).
2. It joins the R750. The router lets VLAN 1 reach only those two addresses, DNS and NTP
   ([router-baseline.md](router-baseline.md#vlan-1)).
3. The R750 moves it to tagged VLAN 99 (AP management VLAN 99 in the AP policy), it restarts, and it
   gets its reserved address.

That takes about four minutes. Add the reservation first; without one the AP lands in the VLAN 99
pool. Then set its name and GPS in Unleashed. To see whether an AP is a member, open
`https://<ip>/`: a member redirects to `/client.cgi?sysInfo`, the master to `/admin/login.jsp` and
an AP that has not been set up to `/admin/wizard.jsp`.

An R770 can crash and restart by itself a few minutes after joining. The master then logs the
reboot reason `kernel panic` with `mlme_restart_req_timeout`, a fault in the Wi-Fi driver during a
channel change.

AFC (6 GHz standard power) uses Minimum Floor 0 and Maximum Floor 1: ground floor is 0.
Setting both to 0 disables AFC.

### Radios

5 and 6 GHz channels are on Auto. 2.4 GHz is held on one channel, set on the System Default
AP group:

| 2.4 GHz setting          | Value                                |
| ------------------------ | ------------------------------------ |
| Channel                  | 6, fixed                             |
| Allowed channels         | 6 only                               |
| Automatic channel        | off (no ChannelFly)                  |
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
that AP within the next few hours. So 2.4 GHz is fixed on channel 6, the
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

## Email

Unleashed sends its alerts itself, as `admin@greyrock.io` through Cloudflare Email Sending:
`smtp.mx.cloudflare.net`, port 465, TLS on, STARTTLS off, username `api_token`, and the token as
the password.

| Name at the issuer | Issuer | Stored at (OpenBao) | Used by |
| --- | --- | --- | --- |
| `grey-rock-ruckus-unleashed` | Cloudflare | not in OpenBao; entered in Unleashed's email server settings | Unleashed, for sending alerts |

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
