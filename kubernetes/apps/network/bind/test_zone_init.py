#!/usr/bin/env python3
"""Test primary/resources/zone-init.sh: which copy of greyrock.io bind-primary starts from.

dig is a stand-in that prints the copy a case prepared. named-checkzone and named-compilezone are stand-ins too, so this runs
anywhere. With BIND_IMAGE set to BIND's image the script runs in it, with its shell and its real named- tools:
  BIND_IMAGE=docker.io/internetsystemsconsortium/bind9:9.20 kubernetes/apps/network/bind/test_zone_init.py
"""
import os
import pathlib
import subprocess
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parent / "primary/resources/zone-init.sh"
IMAGE = os.environ.get("BIND_IMAGE")
ZONE = "greyrock.io.zone"

# The copy for address A is the file dig/A; without one nobody answers.
DIG = """#!/bin/sh
echo "$*" >> "$DIG_DIR/calls"
f="$DIG_DIR/${1#@}"
[ -f "$f" ] || { echo ";; no servers could be reached"; exit 9; }
cat "$f"
"""
# A zone file with "broken" in it does not load. A journal holds the serial it leads to, or "broken"; BIND's own is binary.
CHECKZONE = """#!/bin/sh
for f; do :; done
! grep -q broken "$f"
"""
COMPILEZONE = """#!/bin/sh
journal=
while [ $# -gt 2 ]; do case $1 in -j) journal=1;; -o) out=$2; shift;; -i|-s) shift;; esac; shift; done
if grep -q broken "$2"; then exit 1; fi
if [ -n "$journal" ]; then
  if grep -q broken "$2.jnl"; then exit 1; fi
  sed "s/host\\. [0-9]*/host. $(cat "$2.jnl")/" "$2" > "$out"
else cp "$2" "$out"; fi
"""
# Makes a real journal: one update per serial, then BIND is killed before it writes the zone file.
JOURNAL = """
echo 'options { directory "/tmp"; pid-file none; listen-on { 127.0.0.1; }; listen-on-v6 { none; }; }; controls { };
zone "greyrock.io" { type primary; file "'"$1"'"; allow-update { 127.0.0.1; }; };' > /tmp/named.conf
named -g -c /tmp/named.conf 2> /tmp/log & pid=$!
n=0; until dig @127.0.0.1 +short +time=1 +tries=1 greyrock.io SOA | grep -q '^ns'; do
  n=$((n + 1)); [ $n -lt 30 ] || { cat /tmp/log; exit 1; }; sleep 0.2
done
n=0; while [ $n -lt "$2" ]; do
  printf 'server 127.0.0.1\\nupdate add u%s.greyrock.io 300 A 10.0.0.2\\nsend\\n' $n | nsupdate || exit 1; n=$((n + 1))
done
kill -9 $pid
"""


def soa(serial):
    return f"greyrock.io. 300 IN SOA ns.example. host. {serial} 900 60 2419200 60\n"


def zone(serial, body="a.greyrock.io. 300 IN A 10.0.0.1\n"):
    return soa(serial) + "greyrock.io. 300 IN NS ns.example.\n" + body


class ZoneInit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.vol = self.root / "vol"
        self.dig = self.root / "dig"
        self.config = self.root / "config"
        tools = self.root / "bin"
        for d in (self.vol, self.dig, self.config, tools):
            d.mkdir()
        stand_ins = {"dig": DIG}
        if not IMAGE:
            stand_ins |= {"named-checkzone": CHECKZONE, "named-compilezone": COMPILEZONE}
        for name, text in stand_ins.items():
            (tools / name).write_text(text)
            (tools / name).chmod(0o755)
        (self.config / "copies").write_text("10.0.0.1 53 /keys/a\n10.0.0.2 5301 /keys/b\n")
        (self.config / ZONE).write_text(zone(1, ""))

    def put(self, serial, where="zone", journal=None, text=None):
        d = self.vol / where
        d.mkdir()
        (d / ZONE).write_text(text or zone(serial))
        if journal is None:
            return
        if IMAGE and journal.isdigit():
            cmd = ["podman", "run", "--rm", "--network=none", "-v", f"{self.root}:{self.root}", "--entrypoint", "sh", IMAGE]
            cmd += ["-c", JOURNAL, "sh", str(d / ZONE), str(int(journal) - serial)]
            done = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertEqual(self.serial(where), serial)
        else:
            (d / (ZONE + ".jnl")).write_text(journal)

    def copy(self, address, serial, text=None):
        (self.dig / address).write_text(text or zone(serial) + soa(serial))

    def run_script(self, first=False):
        env = {"BIND_DIR": self.vol, "CONFIG_DIR": self.config, "DIG_DIR": self.dig}
        if first:
            env["FIRST_INSTALL"] = "yes"
        if IMAGE:
            cmd = ["podman", "run", "--rm", "--network=none", "-v", f"{self.root}:{self.root}", "-v", f"{SCRIPT}:/zone-init.sh:ro"]
            cmd += [a for k, v in env.items() for a in ("-e", f"{k}={v}")]
            cmd += ["--entrypoint", "/bin/sh", IMAGE, "-c", f'PATH="{self.root}/bin:$PATH" exec sh /zone-init.sh']
            done = subprocess.run(cmd, capture_output=True, text=True, check=False)
        else:
            env = {**os.environ, **{k: str(v) for k, v in env.items()}, "PATH": f"{self.root}/bin:{os.environ['PATH']}"}
            done = subprocess.run(["sh", str(SCRIPT)], env=env, capture_output=True, text=True, check=False)
        self.log = done.stdout + done.stderr
        return done.returncode

    def serial(self, where="zone"):
        return int((self.vol / where / ZONE).read_text().split()[6])

    def starts_from(self, serial, **kwargs):
        self.assertEqual(self.run_script(**kwargs), 0, self.log)
        self.assertEqual(self.serial(), serial, self.log)
        self.assertEqual({p.name for p in self.vol.iterdir()} - {"zone", "zone.old"}, set())
        # One SOA, and nothing that is not a record.
        self.assertEqual((self.vol / "zone" / ZONE).read_text().count(" SOA "), 1)

    def refuses(self, **kwargs):
        self.assertEqual(self.run_script(**kwargs), 1, self.log)
        self.assertIn("refusing to start empty", self.log)

    def test_restart_with_a_journal(self):
        self.put(5, journal="9")
        self.copy("10.0.0.1", 9)
        self.copy("10.0.0.2", 8)
        self.starts_from(5)
        self.assertIn("volume: serial 9\n", self.log)
        self.assertTrue((self.vol / "zone" / (ZONE + ".jnl")).exists())
        self.assertFalse((self.vol / "zone.old").exists())

    def test_older_volume_takes_the_newest_copy(self):
        self.put(5)
        self.copy("10.0.0.1", 7)
        self.copy("10.0.0.2", 9)
        self.starts_from(9)
        self.assertEqual(self.serial("zone.old"), 5)

    def test_older_journal_goes_with_its_zone(self):
        self.put(5, journal="6")
        self.copy("10.0.0.1", 9)
        self.starts_from(9)
        self.assertIn("volume: serial 6\n", self.log)
        self.assertFalse((self.vol / "zone" / (ZONE + ".jnl")).exists())
        self.assertTrue((self.vol / "zone.old" / (ZONE + ".jnl")).exists())

    def test_empty_volume_takes_a_copy(self):
        self.copy("10.0.0.2", 9)
        self.starts_from(9)
        calls = (self.dig / "calls").read_text()
        self.assertIn("-p 5301", calls)
        self.assertIn("-k /keys/b", calls)

    def test_nobody_reachable_keeps_the_volume(self):
        self.put(5)
        self.starts_from(5)

    def test_nothing_at_all_refuses(self):
        self.refuses()
        self.assertEqual(list(self.vol.iterdir()), [])

    def test_first_install_starts_from_the_seed(self):
        self.starts_from(1, first=True)

    def test_first_install_prefers_a_copy(self):
        self.copy("10.0.0.1", 9)
        self.starts_from(9, first=True)

    def test_damaged_zone_with_a_copy(self):
        self.put(5, text="broken\n")
        self.copy("10.0.0.1", 9)
        self.starts_from(9)
        self.assertEqual((self.vol / "zone.old" / ZONE).read_text(), "broken\n")

    def test_damaged_journal_with_a_copy(self):
        self.put(5, journal="broken")
        self.copy("10.0.0.1", 9)
        self.starts_from(9)
        self.assertIn("volume: serial none, damaged\n", self.log)

    def test_damaged_zone_without_a_copy_refuses(self):
        self.put(5, text="broken\n")
        self.refuses(first=True)
        self.assertEqual((self.vol / "zone" / ZONE).read_text(), "broken\n")

    def test_serial_wraps(self):
        self.put(4294967290)
        self.copy("10.0.0.1", 3)
        self.starts_from(3)

    def test_serial_before_the_wrap_is_older(self):
        self.put(3)
        self.copy("10.0.0.1", 4294967290)
        self.starts_from(3)

    def test_bad_copies_are_no_candidates(self):
        self.put(5)
        self.copy("10.0.0.1", 9, text=soa(9) + "broken\n" + soa(9))
        self.copy("10.0.0.2", 9, text=zone(9))  # cut off: no SOA at the end
        self.starts_from(5)

    def test_interrupted_while_writing(self):
        self.put(5)
        self.put(9, where="zone.tmp")
        self.starts_from(5)

    def test_interrupted_before_the_old_zone_moved(self):
        self.put(5)
        self.put(9, where="zone.new")
        self.starts_from(9)
        self.assertEqual(self.serial("zone.old"), 5)

    def test_interrupted_after_the_old_zone_moved(self):
        self.put(5, where="zone.old")
        self.put(9, where="zone.new")
        self.starts_from(9)
        self.assertEqual(self.serial("zone.old"), 5)


if __name__ == "__main__":
    unittest.main()
