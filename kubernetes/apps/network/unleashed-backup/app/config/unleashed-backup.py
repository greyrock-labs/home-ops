#!/usr/bin/env python3
"""Save the Ruckus Unleashed controller's own backup file and prune old ones.

Logs in to the web interface, downloads the file its backup page saves
(/admin/_savebackup.jsp), and checks that it decrypts to an archive holding the system
configuration before keeping it as BACKUP_DIR/unleashed-<date>.bak. The file is stored exactly
as downloaded, so the web interface can restore it.

Kept: the newest KEEP_DAILY files, plus the oldest file of each of the newest KEEP_MONTHLY
months. Pruning runs only after a good backup, so a broken controller never ages out old copies.
A second run on the same day replaces that day's file. Exits non-zero on any failure.

The two container formats are taken from the aioruckus library (backupsession.py).
"""

import datetime
import http.cookiejar
import io
import os
import pathlib
import re
import ssl
import struct
import subprocess
import sys
import tarfile
import urllib.error
import urllib.parse
import urllib.request

NAME = re.compile(r"unleashed-(\d{4}-\d{2})-\d{2}\.bak")
MEMBER = "etc/airespider/system.xml"
# Ruckus's public RSA modulus: every controller wraps the backup's AES key with it.
RKSF_MODULUS = 23559046888044776627569879690471525499427612616504460325607886880157810091042540109382540840072568820382270758180649018860535002041926018790203547085546162549326945200443019963900872654422143820799219291504478283808912964667353808795633808052022964371726410677357834881346022671448243831605466569511830964339444687659616502868745663064525218488470606514409811838671765944249166136071060850237167429125523755638111097424494275181385870987411479009552515816450089719197508371290305110717762578033949377936003949760003095430389967102852124783026450284389704957901428442687247403657819155956894836033683283023293306459081


def _block(f):
    """The next length field of an RKSF file: a type byte, then four bytes big-endian."""
    head = f.read(5)
    if len(head) != 5:
        raise ValueError("file ends early")
    return int.from_bytes(head[1:], "big")


def _decrypt_rksf(data):
    f = io.BytesIO(data)
    f.seek(8)
    wrapped = f.read(_block(f))
    padded = pow(int.from_bytes(wrapped, "big"), 65537, RKSF_MODULUS).to_bytes(256, "big")
    key = padded[padded.index(b"\x00", 2) + 1:]
    if len(key) not in (16, 24, 32):
        raise ValueError("no AES key in the header")
    for _ in ("digest", "signature"):
        f.seek(_block(f), io.SEEK_CUR)
    length = _block(f)
    body = f.read()
    if len(body) < length:
        raise ValueError(f"truncated: {len(body)} of {length} bytes")
    p = subprocess.run(["openssl", "enc", "-d", f"-aes-{len(key) * 8}-ecb", "-nopad", "-K", key.hex()],
                       input=body, capture_output=True)
    if p.returncode:
        raise ValueError("AES decryption failed")
    return p.stdout[:length]


def _decrypt_tac(data):
    xor, flip = struct.unpack("<QQ", b")\x1aB\x05\xbd,\xd6\xf25\xad\xb8\xe0?T\xc58")
    out, previous = bytearray(), 0
    for (value,) in struct.iter_unpack("<Q", data[:len(data) // 8 * 8]):
        out += struct.pack("<Q", previous ^ xor ^ value)
        xor ^= flip
        previous = value
    return bytes(out)


def check(data):
    """Raise ValueError unless data is a complete backup; return its number of files."""
    if data.lstrip()[:1] == b"<":
        raise ValueError("the controller sent a web page, not a file; does the account have the rw privilege?")
    try:
        plain = _decrypt_rksf(data) if data[:4] == b"RKSF" else _decrypt_tac(data)
        with tarfile.open(fileobj=io.BytesIO(plain)) as tar:
            names = tar.getnames()
            if MEMBER not in names or not tar.extractfile(MEMBER).read().strip():
                raise ValueError(f"no {MEMBER} in it")
    except (tarfile.TarError, EOFError, OSError, struct.error) as e:
        raise ValueError(f"not a readable backup ({len(data)} bytes): {e}") from None
    return len(names)


def download(base, user, password):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl.create_default_context()),
                                         urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), NoRedirect)

    def req(path, data=None, headers=None, timeout=30):
        try:
            with opener.open(urllib.request.Request(base + path, data, headers or {}), timeout=timeout) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    req("/admin/login.jsp")
    # One attempt only: repeated failures lock the account. A 200 means rejected.
    code, headers, page = req("/admin/login.jsp",
                              urllib.parse.urlencode({"username": user, "password": password, "ok": "Log in"}).encode())
    token = (headers.get("HTTP_X_CSRF_TOKEN") or "").strip()
    if code != 302 or not token:
        reason = re.search(rb'var authrc = "([^"]*)"', page)
        raise RuntimeError(f"login failed (HTTP {code}, reason {reason[1].decode() if reason else ''!r})")
    try:
        stamp = datetime.datetime.now().strftime("%m%d%y_%H_%M")
        code, _, data = req(f"/admin/_savebackup.jsp?time={stamp}", headers={"X-CSRF-Token": token}, timeout=120)
    finally:
        try:
            req("/admin/login.jsp?logout=1")
        except OSError:
            pass
    if code != 200:
        raise RuntimeError(f"backup download failed (HTTP {code})")
    return data


def expired(names, daily, monthly):
    """The file names to delete."""
    names = sorted(n for n in names if NAME.fullmatch(n))
    first = {}
    for n in names:
        first.setdefault(NAME.fullmatch(n)[1], n)
    keep = set(names[-daily:]) | {first[m] for m in sorted(first)[-monthly:]}
    return [n for n in names if n not in keep]


def main():
    target = pathlib.Path(os.environ["BACKUP_DIR"])
    daily, monthly = int(os.environ["KEEP_DAILY"]), int(os.environ["KEEP_MONTHLY"])
    if daily < 1 or monthly < 1:
        raise RuntimeError("KEEP_DAILY and KEEP_MONTHLY must be at least 1")
    data = download(os.environ["UNLEASHED_URL"], os.environ["UNLEASHED_USERNAME"], os.environ["UNLEASHED_PASSWORD"])
    files = check(data)

    os.umask(0o077)
    path = target / f"unleashed-{datetime.date.today()}.bak"
    part = path.with_suffix(".part")
    with open(part, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    part.replace(path)
    print(f"saved {path.name}: {len(data)} bytes, {files} files inside")

    for name in expired([p.name for p in target.iterdir()], daily, monthly):
        (target / name).unlink()
        print(f"pruned {name}")
    print(f"{sum(1 for p in target.iterdir() if NAME.fullmatch(p.name))} backups kept")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError) as e:
        sys.exit(f"error: {e}")
