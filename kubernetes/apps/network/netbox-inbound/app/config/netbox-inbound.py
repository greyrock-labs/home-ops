#!/usr/bin/env python3
"""Bring NetBox up to date with what the network devices actually run.

Reads the routers and switches over SSH (RouterOS as JSON from :serialize,
FastIron from its running config, after `enable` for skip-page-display) and
the APs from the Unleashed controller, then writes the facts the devices own into NetBox:

  devices     serial, custom field `firmware`; on RouterOS also `minimum_firmware`,
              `flash_mib` and `flash_free_mib`
  interfaces  enabled, description (only when the device has one), 802.1Q
              mode with untagged and tagged VLANs; missing interfaces are created
  addresses   static addresses on device interfaces: interface assignment and
              prefix length; missing ones are created
  wireless    one wireless LAN per Unleashed WLAN, matched by SSID: VLAN,
              status, auth type and cipher, description; never the passphrase

Never touched: dns_name, DHCP reservation tags and comments, cables, and any
field not listed above. The device list comes from NetBox: platform
`RouterOS 7`, `FastIron 10.0` or `Unleashed`, reached at its primary IPv4.

Ownership is the `netbox-inbound` tag. A normal run updates tagged objects and
creates (and tags) missing ones; it leaves an untagged existing object alone.
`--adopt` also takes over untagged objects that match a device fact and
overwrites their owned fields. DRY_RUN=1 (or --dry-run) prints the changes
without writing. Nothing is ever deleted.
"""
import ipaddress
import json
import os
import re
import select
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import http.cookiejar

ADOPT = "--adopt" in sys.argv
DRY_RUN = "--dry-run" in sys.argv or os.environ.get("DRY_RUN", "") not in ("", "0")
NETBOX_URL = os.environ.get("NETBOX_URL", "http://netbox.network.svc.cluster.local").rstrip("/")
NETBOX_TOKEN = re.sub(r"^(Bearer|Token)\s+", "", os.environ["NETBOX_TOKEN"].strip())
KNOWN_HOSTS = os.environ.get("KNOWN_HOSTS", "/config/known_hosts")
WORK = os.environ.get("WORK_DIR", "/tmp")
TAG = "netbox-inbound"
UNLEASHED_URL = os.environ.get("UNLEASHED_URL", "https://unleashed.internal.greyrock.io")

errors = 0


def log(msg):
    print(msg, flush=True)


def fail(msg):
    global errors
    errors += 1
    log(f"ERROR {msg}")


# --------------------------------------------------------------------------- NetBox


def nb(method, path, body=None):
    auth = "Bearer" if NETBOX_TOKEN.startswith("nbt_") else "Token"  # v2 tokens, else legacy v1
    req = urllib.request.Request(
        f"{NETBOX_URL}/api/{path.lstrip('/')}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"{auth} {NETBOX_TOKEN}", "Accept": "application/json",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"NetBox {method} {path}: HTTP {e.code} {e.read().decode()[:300]}")


def nb_all(path):
    out, url = [], path + ("&" if "?" in path else "?") + "limit=1000"
    while url:
        page = nb("GET", url)
        out += page["results"]
        url = page["next"].split("/api/", 1)[1] if page["next"] else None
    return out


def ensure_tag():
    if not nb_all(f"extras/tags/?slug={TAG}") and not DRY_RUN:
        nb("POST", "extras/tags/", {"name": TAG, "slug": TAG, "color": "607d8b",
                                     "description": "Maintained from the devices by netbox-inbound"})
        log(f"created tag {TAG}")


DEVICE_FIELDS = {
    "firmware": {"label": "Firmware", "type": "text",
                 "description": "Running software version, from the device (netbox-inbound)"},
    "minimum_firmware": {"label": "Minimum firmware", "type": "text",
                         "description": "Oldest RouterOS this board accepts (routerboard minimum-firmware; netbox-inbound)"},
    "flash_mib": {"label": "Flash (MiB)", "type": "integer",
                  "description": "Flash size, from the device (netbox-inbound)"},
    "flash_free_mib": {"label": "Flash free (MiB)", "type": "decimal",
                       "description": "Free flash, from the device (netbox-inbound)"},
}


def ensure_device_fields():
    for name, spec in DEVICE_FIELDS.items():
        if not nb_all(f"extras/custom-fields/?name={name}") and not DRY_RUN:
            nb("POST", "extras/custom-fields/", {"name": name, "object_types": ["dcim.device"], **spec})
            log(f"created custom field {name}")


def tag_ids(obj, add=False):
    ids = [t["id"] for t in obj.get("tags", [])]
    if add:
        ids.append(TAG_ID)
    return [{"id": i} for i in ids]


def owned(obj):
    return any(t["slug"] == TAG for t in obj.get("tags", []))


# --------------------------------------------------------------------------- SSH


def askpass_script():
    path = os.path.join(WORK, "askpass.sh")
    with open(path, "w") as f:
        f.write('#!/bin/sh\nprintf "%s\\n" "$NETBOX_INBOUND_SSH_PASSWORD"\n')
    os.chmod(path, 0o700)
    return path


def ssh_args(host, user, tty=False):
    return ["ssh", "-F", "/dev/null", "-l", user,
            "-o", "PreferredAuthentications=password,keyboard-interactive",
            "-o", "PubkeyAuthentication=no", "-o", "NumberOfPasswordPrompts=1",
            "-o", f"UserKnownHostsFile={KNOWN_HOSTS}", "-o", "StrictHostKeyChecking=yes",
            "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=10"] + (["-tt"] if tty else []) + [host]


def ssh_env(password):
    return dict(os.environ, HOME=WORK, SSH_ASKPASS=ASKPASS, SSH_ASKPASS_REQUIRE="force", DISPLAY="none",
                NETBOX_INBOUND_SSH_PASSWORD=password)


def ssh_run(host, user, password, command):
    p = subprocess.run(ssh_args(host, user) + [command], capture_output=True, text=True,
                       env=ssh_env(password), timeout=90)
    if p.returncode != 0:
        raise RuntimeError(f"ssh {host}: exit {p.returncode}: {p.stderr.strip()[:200]}")
    return p.stdout


def ssh_shell(host, user, password, commands):
    """Run commands in an interactive CLI (FastIron) and return {command: output}.

    The read-only user lands at `>`, where the pager cannot be turned off;
    `enable` (no password on these switches) reaches `#`, where
    skip-page-display can.
    """
    p = subprocess.Popen(ssh_args(host, user, tty=True), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, env=ssh_env(password))
    fd = p.stdout.fileno()

    def read_until_prompt(timeout=30):
        buf, end = b"", time.time() + timeout
        while time.time() < end:
            r, _, _ = select.select([fd], [], [], 0.5)
            if not r:
                if p.poll() is not None:
                    break
                continue
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            buf += chunk
            text = buf.decode(errors="replace").replace("\r", "")
            if re.search(r"\n[\w@.-]+[>#]\s*$", text[-300:]):
                return text
        raise RuntimeError(f"ssh {host}: no prompt (exit {p.poll()}): {buf[-200:].decode(errors='replace')!r}")

    try:
        read_until_prompt()
        for cmd in ("enable", "skip-page-display"):
            p.stdin.write((cmd + "\n").encode())
            p.stdin.flush()
            read_until_prompt()
        out = {}
        for cmd in commands:
            p.stdin.write((cmd + "\n").encode())
            p.stdin.flush()
            text = read_until_prompt()
            out[cmd] = "\n".join(text.split("\n")[1:-1])  # drop the echoed command and the prompt
        p.stdin.write(b"exit\n")
        p.stdin.flush()
        return out
    finally:
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()


# --------------------------------------------------------------------------- collectors
#
# Each returns {"serial", "firmware", "interfaces": {name: {...}}, "addresses": [(cidr, ifname)]}.
# An interface fact holds enabled, description (None = the device has none),
# mode (None/"access"/"tagged"), untagged (vid or None) and tagged (sorted vids).


def vid_list(values):
    out = set()
    for v in values if isinstance(values, list) else [values]:
        for part in str(v).split(","):
            part = part.strip()
            if not part:
                continue
            if "-" in part:
                a, b = part.split("-", 1)
                out.update(range(int(float(a)), int(float(b)) + 1))
            else:
                out.add(int(float(part)))
    return out


ROS_QUERY = (':put [:serialize to=json value={'
             '"ident"=[/system identity get name];'
             '"version"=[/system resource get version];'
             '"hdd"=[/system resource get total-hdd-space];'
             '"hddfree"=[/system resource get free-hdd-space];'
             '"rb"=[/system routerboard print as-value];'
             '"iface"=[/interface print as-value];'
             '"bport"=[/interface bridge port print as-value];'
             '"bvlan"=[/interface bridge vlan print as-value];'
             '"vlan"=[/interface vlan print as-value];'
             '"ip"=[/ip address print as-value]}]')
ROS_TYPES = ("ether", "bridge", "vlan", "wg", "loopback")


def as_list(v):
    return v if isinstance(v, list) else ([v] if v else [])


def collect_routeros(host, user, password, name):
    d = json.loads(ssh_run(host, user, password, ROS_QUERY))
    if d["ident"] != name:
        raise RuntimeError(f"{host} calls itself {d['ident']!r}, NetBox says {name!r}")
    rb = d["rb"][0] if isinstance(d["rb"], list) else d["rb"]
    bports = {b["interface"]: b for b in as_list(d["bport"]) if not b.get("dynamic")}
    tagged = {}
    for v in as_list(d["bvlan"]):
        if v.get("disabled") or v.get("dynamic"):
            continue
        for port in as_list(v.get("tagged", v.get("current-tagged", []))):
            tagged.setdefault(port, set()).update(vid_list(v["vlan-ids"]))
    vlan_ifaces = {v["name"]: int(v["vlan-id"]) for v in as_list(d["vlan"])}
    ifaces = {}
    for i in as_list(d["iface"]):
        if i.get("type") not in ROS_TYPES or i.get("dynamic"):
            continue
        n = i["name"]
        desc = i.get("comment") or bports.get(n, {}).get("comment") or None
        if n in vlan_ifaces:
            mode, untagged, tags = "access", vlan_ifaces[n], []
        elif n in bports:
            pvid, tags = int(bports[n].get("pvid", 1)), sorted(tagged.get(n, set()))
            mode = "tagged" if tags else ("access" if pvid != 1 else None)
            untagged = pvid if mode else None
        else:
            mode, untagged, tags = None, None, []
        ifaces[n] = {"enabled": not i.get("disabled", False), "description": desc, "mode": mode,
                     "untagged": untagged, "tagged": tags, "kind": i["type"]}
    addrs = [(a["address"], a["interface"]) for a in as_list(d["ip"])
             if not a.get("dynamic") and not a.get("disabled")]
    fields = {"minimum_firmware": rb.get("minimum-firmware"),
              "flash_mib": round(int(d["hdd"]) / 1048576),
              "flash_free_mib": round(int(d["hddfree"]) / 1048576, 1)}
    return {"serial": rb.get("serial-number"), "firmware": d["version"], "fields": fields,
            "interfaces": ifaces, "addresses": addrs}


def fastiron_ports(spec):
    """'ethe 1/1/1 to 1/1/4 ethe 2/1/1' -> ['1/1/1', ..., '1/1/4', '2/1/1']."""
    tokens, out, i = spec.split(), [], 0
    while i < len(tokens):
        if re.fullmatch(r"\d+/\d+/\d+", tokens[i]):
            if i + 2 < len(tokens) and tokens[i + 1] == "to":
                a, b = tokens[i].rsplit("/", 1), tokens[i + 2].rsplit("/", 1)
                out += [f"{a[0]}/{n}" for n in range(int(a[1]), int(b[1]) + 1)]
                i += 3
                continue
            out.append(tokens[i])
        i += 1
    return out


def collect_fastiron(host, user, password, name):
    out = ssh_shell(host, user, password, ["show running-config", "show version", "show interfaces brief"])
    cfg, ver, brief = out["show running-config"], out["show version"], out["show interfaces brief"]
    m = re.search(r"^hostname (\S+)", cfg, re.M)
    if not m or m.group(1) != name:
        raise RuntimeError(f"{host} calls itself {m.group(1) if m else '?'!r}, NetBox says {name!r}")
    serial = re.search(r"Serial\s+#:\s*(\S+)", ver)
    firmware = re.search(r"SW: Version (\S+)", ver)
    ports = [l.split()[0] for l in brief.splitlines() if re.match(r"\d+/\d+/\d+\s", l)]
    untagged, tagged = {}, {}
    for block in re.finditer(r"^vlan (\d+)[^\n]*\n((?: [^\n]*\n)*)", cfg, re.M):
        vid = int(block.group(1))
        for line in block.group(2).splitlines():
            line = line.strip()
            if line.startswith("tagged "):
                for p in fastiron_ports(line[7:]):
                    tagged.setdefault(p, set()).add(vid)
            elif line.startswith("untagged "):
                for p in fastiron_ports(line[9:]):
                    untagged[p] = vid
    ifaces, addrs = {}, []
    blocks = {m.group(1): m.group(2) for m in re.finditer(r"^interface (\S+ \S+)\n((?: [^\n]*\n)*)", cfg, re.M)}
    for p in ports:
        body = blocks.get(f"ethernet {p}", "")
        desc = re.search(r"^ port-name (.+)$", body, re.M)
        tags = sorted(tagged.get(p, set()))
        u = untagged.get(p, 1)
        mode = "tagged" if tags else ("access" if u != 1 else None)
        ifaces[p] = {"enabled": not re.search(r"^ disable$", body, re.M),
                     "description": desc.group(1).strip() if desc else None,
                     "mode": mode, "untagged": u if mode else None, "tagged": tags, "kind": "port"}
    for key, body in blocks.items():
        if not key.startswith("ve "):
            continue
        vid = int(key.split()[1])
        desc = re.search(r"^ port-name (.+)$", body, re.M)
        ifaces[f"ve{vid}"] = {"enabled": not re.search(r"^ disable$", body, re.M),
                              "description": desc.group(1).strip() if desc else None,
                              "mode": "access", "untagged": vid, "tagged": [], "kind": "virtual"}
        for a in re.finditer(r"^ ip address (\S+) (\S+)", body, re.M):
            net = ipaddress.ip_interface(f"{a.group(1)}/{a.group(2)}")
            addrs.append((net.with_prefixlen, f"ve{vid}"))
    return {"serial": serial.group(1) if serial else None, "firmware": firmware.group(1) if firmware else None,
            "interfaces": ifaces, "addresses": addrs}


def collect_unleashed(user, password):
    """({ip: {"serial", "firmware"}}, [wlan]) for the APs and WLANs the controller knows."""
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl.create_default_context()),
                                         urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), NoRedirect)

    def req(url, data=None, headers=None):
        r = urllib.request.Request(url, data=data, headers=headers or {})
        try:
            with opener.open(r, timeout=30) as x:
                return x.status, dict(x.headers), x.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read().decode("utf-8", "replace")

    req(UNLEASHED_URL + "/admin/login.jsp")
    # One attempt only: repeated failures lock the account.
    code, hdrs, page = req(UNLEASHED_URL + "/admin/login.jsp",
                           urllib.parse.urlencode({"username": user, "password": password, "ok": "Log in"}).encode(),
                           {"Content-Type": "application/x-www-form-urlencoded"})
    token = hdrs.get("HTTP_X_CSRF_TOKEN") or hdrs.get("Http_x_csrf_token")
    if code != 302 or not token:
        raise RuntimeError(f"Unleashed login failed (HTTP {code})")
    _, _, xml = req(UNLEASHED_URL + "/admin/_cmdstat.jsp",
                    b"<ajax-request action='getstat' comp='stamgr' enable-gzip='0'><ap LEVEL='1'/></ajax-request>",
                    {"Content-Type": "text/xml", "X-CSRF-Token": token})
    aps = {}
    for m in re.finditer(r"<ap\b([^>]*)>", xml):
        a = dict(re.findall(r'([\w-]+)="([^"]*)"', m.group(1)))
        if a.get("ip"):
            aps[a["ip"]] = {"serial": a.get("serial-number") or a.get("serial"),
                            "firmware": a.get("firmware-version") or a.get("version")}
    # Configuration reads (getconf) are served by _conf.jsp, not _cmdstat.jsp.
    # Only the attributes below are kept; the passphrase is never read out.
    _, _, xml = req(UNLEASHED_URL + "/admin/_conf.jsp",
                    b"<ajax-request action='getconf' updater='wlansvc-list.0.5' comp='wlansvc-list'/>",
                    {"Content-Type": "text/xml", "X-CSRF-Token": token})
    wlans = []
    for m in re.finditer(r"<wlansvc\s([^>]*)>", xml):
        w = dict(re.findall(r'([\w-]+)="([^"]*)"', m.group(1)))
        if w.get("ssid"):
            wlans.append({k: w.get(k) for k in ("ssid", "vlan-id", "authentication", "encryption", "is-guest",
                                                "web-auth", "guest-auth")})
    if not wlans:
        raise RuntimeError("Unleashed returned no WLANs")
    return aps, wlans


# --------------------------------------------------------------------------- reconcile


VID_BY_ID = {}


def show(patch):
    """A patch for the log, with VLANs as their numbers rather than NetBox ids."""
    out = []
    for k, v in patch.items():
        if k == "tagged_vlans":
            v = [VID_BY_ID.get(i, i) for i in v]
        elif k == "untagged_vlan" and v is not None:
            v = VID_BY_ID.get(v, v)
        out.append(f"{k}->{v!r}")
    return ", ".join(out)


def change(label, obj, owned_now, patch, path):
    """Apply `patch` to obj if it is ours or we are adopting; log either way."""
    if not patch and (owned_now or not ADOPT):
        return
    if not owned_now and not ADOPT:
        log(f"  skip (not owned; --adopt takes it) {label}: {show(patch)}")
        return
    body = dict(patch)
    if not owned_now:
        body["tags"] = tag_ids(obj, add=True)
    log(f"  {'would ' if DRY_RUN else ''}{'adopt ' if not owned_now else ''}update {label}: "
        + (show(patch) or "(tag only)"))
    if not DRY_RUN:
        nb("PATCH", path, body)


def sync_device(dev, facts, vlan_ids, sibling_types):
    name = dev["name"]
    patch = {}
    if facts.get("serial") and dev.get("serial") != facts["serial"]:
        patch["serial"] = facts["serial"]
    have_cf = dev.get("custom_fields") or {}
    want_cf = {"firmware": facts.get("firmware"), **facts.get("fields", {})}
    cf = {k: v for k, v in want_cf.items() if v is not None and have_cf.get(k) != v}
    if cf:
        patch["custom_fields"] = cf
    change(f"{name}", dev, owned(dev), patch, f"dcim/devices/{dev['id']}/")

    existing = {i["name"]: i for i in nb_all(f"dcim/interfaces/?device_id={dev['id']}")}
    for ifname, f in sorted(facts.get("interfaces", {}).items()):
        want = {"enabled": f["enabled"], "mode": f["mode"]}
        if f["description"] is not None:
            want["description"] = f["description"]
        bad = [v for v in [f["untagged"]] + f["tagged"] if v is not None and v not in vlan_ids]
        if bad:
            fail(f"{name} {ifname}: VLAN(s) {bad} not in NetBox; VLANs left alone")
        else:
            want["untagged_vlan"] = vlan_ids[f["untagged"]] if f["untagged"] is not None else None
            want["tagged_vlans"] = sorted(vlan_ids[v] for v in f["tagged"])
        cur = existing.get(ifname)
        if cur is None:
            itype = sibling_types.get((dev["device_type"]["id"], ifname)) or guess_type(ifname, f["kind"])
            body = {"device": dev["id"], "name": ifname, "type": itype, "tags": [{"id": TAG_ID}], **want}
            log(f"  {'would ' if DRY_RUN else ''}create interface {name} {ifname} ({itype}): {show(want)}")
            if not DRY_RUN:
                nb("POST", "dcim/interfaces/", body)
            continue
        have = {"enabled": cur["enabled"], "mode": (cur.get("mode") or {}).get("value"),
                "description": cur.get("description") or "",
                "untagged_vlan": (cur.get("untagged_vlan") or {}).get("id"),
                "tagged_vlans": sorted(v["id"] for v in cur.get("tagged_vlans") or [])}
        patch = {k: v for k, v in want.items() if have.get(k) != v}
        if "mode" in patch and patch["mode"] is None:
            patch.setdefault("tagged_vlans", [])
        change(f"interface {name} {ifname}", cur, owned(cur), patch, f"dcim/interfaces/{cur['id']}/")
    for ifname in sorted(set(existing) - set(facts.get("interfaces", {}))):
        if facts.get("interfaces"):
            log(f"  note: {name} {ifname} is in NetBox but not on the device (left alone)")
    for cidr, ifname in facts.get("addresses", []):
        sync_address(name, cidr, existing.get(ifname) or next(
            (i for i in nb_all(f"dcim/interfaces/?device_id={dev['id']}&name={urllib.parse.quote(ifname)}")), None))


def sync_address(devname, cidr, iface):
    if iface is None:
        fail(f"{devname}: address {cidr} on an interface NetBox does not have")
        return
    host = cidr.split("/")[0]
    matches = nb_all(f"ipam/ip-addresses/?address={host}")
    want = {"address": cidr, "assigned_object_type": "dcim.interface", "assigned_object_id": iface["id"]}
    if not matches:
        log(f"  {'would ' if DRY_RUN else ''}create address {cidr} on {devname} {iface['name']}")
        if not DRY_RUN:
            nb("POST", "ipam/ip-addresses/", {**want, "status": "active", "tags": [{"id": TAG_ID}]})
        return
    ip = matches[0]
    patch = {}
    if ip["address"] != cidr:
        patch["address"] = cidr
    if ip.get("assigned_object_type") != "dcim.interface" or ip.get("assigned_object_id") != iface["id"]:
        patch.update(assigned_object_type="dcim.interface", assigned_object_id=iface["id"])
    change(f"address {cidr} ({devname} {iface['name']})", ip, owned(ip), patch, f"ipam/ip-addresses/{ip['id']}/")


def sync_wlans(wlans, vlan_ids):
    existing = {w["ssid"]: w for w in nb_all("wireless/wireless-lans/")}
    for w in sorted(wlans, key=lambda w: w["ssid"]):
        enc = (w.get("encryption") or "none").lower()
        if enc == "none":
            auth_type, cipher = "open", None
        elif (w.get("authentication") or "open").lower() == "open":
            auth_type, cipher = "wpa-personal", "aes"
        else:
            auth_type, cipher = "wpa-enterprise", "aes"
        desc = "Open" if enc == "none" else enc.upper()
        if w.get("is-guest") == "true":
            desc += ", guest"
        if w.get("web-auth") == "enabled":
            desc += ", guest pass on a web portal" if w.get("guest-auth") == "guestpass" else ", web portal"
        vid = int(w["vlan-id"]) if (w.get("vlan-id") or "").isdigit() else None
        want = {"status": "active", "auth_type": auth_type, "auth_cipher": cipher, "description": desc}
        if vid is not None and vid not in vlan_ids:
            fail(f"wireless LAN {w['ssid']}: VLAN {vid} not in NetBox; VLAN left alone")
        else:
            want["vlan"] = vlan_ids[vid] if vid is not None else None
        cur = existing.get(w["ssid"])
        if cur is None:
            log(f"  {'would ' if DRY_RUN else ''}create wireless LAN {w['ssid']}: vlan {vid}, {auth_type}, {desc}")
            if not DRY_RUN:
                nb("POST", "wireless/wireless-lans/", {"ssid": w["ssid"], "tags": [{"id": TAG_ID}], **want})
            continue
        have = {"status": (cur.get("status") or {}).get("value"), "auth_type": (cur.get("auth_type") or {}).get("value"),
                "auth_cipher": (cur.get("auth_cipher") or {}).get("value"), "description": cur.get("description") or "",
                "vlan": (cur.get("vlan") or {}).get("id")}
        patch = {k: v for k, v in want.items() if have.get(k) != v}
        change(f"wireless LAN {w['ssid']}", cur, owned(cur), patch, f"wireless/wireless-lans/{cur['id']}/")
    for ssid in sorted(set(existing) - {w["ssid"] for w in wlans}):
        log(f"  note: wireless LAN {ssid} is in NetBox but not on the controller (left alone)")


def guess_type(ifname, kind):
    if kind in ("bridge",):
        return "bridge"
    if kind in ("vlan", "wg", "loopback", "virtual"):
        return "virtual"
    if ifname.startswith("sfp"):
        return "10gbase-x-sfpp"
    return "other"


def creds(prefix):
    return os.environ[f"{prefix}_USERNAME"], os.environ[f"{prefix}_PASSWORD"]


def main():
    global ASKPASS, TAG_ID
    ASKPASS = askpass_script()
    ensure_tag()
    ensure_device_fields()
    tags = nb_all(f"extras/tags/?slug={TAG}")
    TAG_ID = tags[0]["id"] if tags else 0
    vlan_ids = {v["vid"]: v["id"] for v in nb_all("ipam/vlans/")}
    VID_BY_ID.update({i: vid for vid, i in vlan_ids.items()})
    devices = nb_all("dcim/devices/?platform=routeros-7&platform=fastiron-10-0&platform=unleashed")
    sibling_types = {}
    for i in nb_all("dcim/interfaces/?" + "&".join(f"device_id={d['id']}" for d in devices)):
        dt = next(d["device_type"]["id"] for d in devices if d["id"] == i["device"]["id"])
        sibling_types.setdefault((dt, i["name"]), i["type"]["value"])
    log(f"netbox-inbound: {len(devices)} devices{' (dry run)' if DRY_RUN else ''}{' (adopt)' if ADOPT else ''}")

    aps, wlans = None, None
    if any((d.get("platform") or {}).get("name", "").startswith("Unleashed") for d in devices):
        try:
            aps, wlans = collect_unleashed(*creds("UNLEASHED"))
        except Exception as e:
            fail(f"Unleashed: {e}")
    for dev in sorted(devices, key=lambda d: d["name"]):
        platform = (dev.get("platform") or {}).get("name", "")
        ip = (dev.get("primary_ip4") or {}).get("address", "").split("/")[0]
        log(f"{dev['name']} ({platform}, {ip or 'no primary IP'})")
        try:
            if not ip:
                raise RuntimeError("no primary IPv4 in NetBox")
            if platform.startswith("RouterOS"):
                facts = collect_routeros(ip, *creds("ROUTEROS"), dev["name"])
            elif platform.startswith("FastIron"):
                facts = collect_fastiron(ip, *creds("FASTIRON"), dev["name"])
            elif platform.startswith("Unleashed"):
                if aps is None:
                    raise RuntimeError("no data from the controller")
                if ip not in aps:
                    raise RuntimeError("the controller does not list this AP")
                facts = {**aps[ip], "interfaces": {}, "addresses": []}
            else:
                continue
            sync_device(dev, facts, vlan_ids, sibling_types)
        except Exception as e:
            fail(f"{dev['name']}: {e}")
    if wlans:
        log("wireless LANs (Unleashed)")
        try:
            sync_wlans(wlans, vlan_ids)
        except Exception as e:
            fail(f"wireless LANs: {e}")
    log(f"done, {errors} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
