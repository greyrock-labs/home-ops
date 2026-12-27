#!/usr/bin/env python3
"""Offline test of app/config/unleashed-backup.py against a fake controller. Needs openssl."""

import datetime
import http.server
import importlib.util
import io
import os
import pathlib
import struct
import subprocess
import tarfile
import tempfile
import threading
import unittest

HERE = pathlib.Path(__file__).parent
spec = importlib.util.spec_from_file_location("ub", HERE / "app/config/unleashed-backup.py")
ub = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ub)


def archive(member=ub.MEMBER):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, body in ((member, b"<system/>"), ("metadata", b"VERSION=1\n")):
            info = tarfile.TarInfo(name)
            info.size = len(body)
            tar.addfile(info, io.BytesIO(body))
    data = out.getvalue()
    return data + b"\0" * (-len(data) % 16)


def tac(plain):
    xor, flip = struct.unpack("<QQ", b")\x1aB\x05\xbd,\xd6\xf25\xad\xb8\xe0?T\xc58")
    out, previous = b"", 0
    for (value,) in struct.iter_unpack("<Q", plain):
        previous = value ^ previous ^ xor
        xor ^= flip
        out += struct.pack("<Q", previous)
    return out


def rksf(plain, tmp):
    """Wrap plain the way the controller does, with a throwaway RSA key in place of Ruckus's."""
    def openssl(*args, data=None):
        return subprocess.run(["openssl", *args], input=data, capture_output=True, check=True).stdout
    pem, key = os.path.join(tmp, "k.pem"), os.urandom(16)
    openssl("genrsa", "-out", pem, "2048")
    ub.RKSF_MODULUS = int(openssl("rsa", "-in", pem, "-noout", "-modulus").decode().split("=")[1], 16)
    wrapped = openssl("pkeyutl", "-sign", "-inkey", pem, "-pkeyopt", "rsa_padding_mode:pkcs1", data=key)
    body = openssl("enc", "-aes-128-ecb", "-nopad", "-K", key.hex(), data=plain)

    def block(b):
        return b"\x01" + len(b).to_bytes(4, "big") + b
    return (b"RKSF" + b"\0" * 4 + block(wrapped) + block(b"d" * 32) + block(b"s" * 256)
            + b"\x01" + len(plain).to_bytes(4, "big") + body)


class Controller(http.server.BaseHTTPRequestHandler):
    payload, logins, logouts = b"", 0, 0

    def reply(self, code, body=b"", **headers):
        self.send_response(code)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if "logout=1" in self.path:
            Controller.logouts += 1
            self.reply(302)
        elif self.path.startswith("/admin/_savebackup.jsp?time="):
            ok = self.headers.get("X-CSRF-Token") == "tok" and "s=1" in (self.headers.get("Cookie") or "")
            self.reply(200 if ok else 302, Controller.payload if ok else b"")
        else:
            self.reply(200, b"<html>")

    def do_POST(self):
        Controller.logins += 1
        form = self.rfile.read(int(self.headers["Content-Length"])).decode()
        if "password=right" in form:
            self.reply(302, HTTP_X_CSRF_TOKEN="  tok ", **{"Set-Cookie": "s=1"})
        else:
            self.reply(200, b'<html><script>var authrc = "E_Denied";</script>')

    def log_message(self, *a):
        pass


class Test(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name)
        self.addCleanup(setattr, ub, "RKSF_MODULUS", ub.RKSF_MODULUS)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Controller)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        Controller.payload, Controller.logins, Controller.logouts = tac(archive()), 0, 0
        os.environ.update(BACKUP_DIR=tmp.name, KEEP_DAILY="30", KEEP_MONTHLY="12", UNLEASHED_USERNAME="u",
                          UNLEASHED_PASSWORD="right", UNLEASHED_URL=f"http://127.0.0.1:{server.server_port}")
        self.today = self.dir / f"unleashed-{datetime.date.today()}.bak"

    def test_saves_the_file_unchanged(self):
        ub.main()
        ub.main()
        self.assertEqual([self.today], list(self.dir.iterdir()))
        self.assertEqual(Controller.payload, self.today.read_bytes())
        self.assertEqual(0o600, self.today.stat().st_mode & 0o777)
        self.assertEqual((2, 2), (Controller.logins, Controller.logouts))

    def test_rksf(self):
        with tempfile.TemporaryDirectory() as t:
            data = rksf(archive(), t)
        self.assertEqual(2, ub.check(data))
        with self.assertRaisesRegex(ValueError, "truncated"):
            ub.check(data[:-32])

    def test_rejected_login_is_tried_once(self):
        os.environ["UNLEASHED_PASSWORD"] = "wrong"
        with self.assertRaisesRegex(RuntimeError, "login failed.*E_Denied"):
            ub.main()
        self.assertEqual(1, Controller.logins)

    def test_bad_downloads_change_nothing(self):
        old = [self.dir / f"unleashed-2020-{m:02}-{d:02}.bak" for m in range(1, 13) for d in range(1, 11)]
        for p in old:
            p.touch()
        for bad in (b"", b"\n<html>no</html>", os.urandom(4096), b"RKSF", tac(archive())[:64],
                    tac(archive("other"))):
            Controller.payload = bad
            with self.assertRaises(ValueError):
                ub.main()
        self.assertEqual(sorted(old), sorted(self.dir.iterdir()))

    def test_retention(self):
        start = datetime.date(2024, 1, 5)
        names, seen = [], 0
        for i in range(800):
            names.append(f"unleashed-{start + datetime.timedelta(i)}.bak")
            gone = ub.expired(names + ["lost+found", "notes.txt"], 30, 12)
            names = [n for n in names if n not in gone]
            seen = max(seen, len(names))
        self.assertEqual(names[-30:], [f"unleashed-{start + datetime.timedelta(i)}.bak" for i in range(770, 800)])
        months = {n[10:17] for n in names}
        self.assertEqual(12, len(months))
        self.assertTrue(all(f"unleashed-{m}-01.bak" in names for m in months))
        self.assertLessEqual(seen, 42)


if __name__ == "__main__":
    unittest.main()
