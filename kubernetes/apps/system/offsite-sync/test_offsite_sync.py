#!/usr/bin/env python3
"""Runs the offsite-sync job's own script against local folders in place of RustFS and B2. Needs rclone.

OFFSITE_SYNC_SHELL replaces `sh`, for example with "busybox sh", the shell of the job's image.
"""

import datetime
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import tempfile
import textwrap
import unittest

HELMRELEASE = (pathlib.Path(__file__).parent / "app/helmrelease.yaml").read_text()
SCRIPT = textwrap.dedent(re.search(r"            args:\n              - \|\n(.*?)\n            env:\n", HELMRELEASE, re.S)[1])
MIN_SOURCE_PERCENT = re.search(r'MIN_SOURCE_PERCENT: "(\d+)"', HELMRELEASE)[1]
SHELL = shlex.split(os.environ.get("OFFSITE_SYNC_SHELL", "sh"))


def fill(folder, count):
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(count):
        (folder / f"object-{i}").write_text(str(i))


def files(folder):
    return sum(1 for f in folder.rglob("*") if f.is_file())


class Test(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.cnpg = self.root / "rustfs/cnpg"
        self.nextcloud = self.root / "rustfs/nextcloud"
        self.cnpg_copy = self.root / "b2/home-ops-cnpg-backups"
        self.nextcloud_copy = self.root / "b2/home-ops-nextcloud-backups"
        self.env = {
            "PATH": os.environ["PATH"],
            "HOME": tmp.name,
            "RCLONE_CONFIG": "/dev/null",
            "MIN_SOURCE_PERCENT": MIN_SOURCE_PERCENT,
            "NEXTCLOUD_CRYPT_PASSWORD": "test",
            "NEXTCLOUD_CRYPT_PASSWORD2": "test2",
            "RCLONE_CONFIG_NCCRYPT_TYPE": "crypt",
            "RCLONE_CONFIG_NCCRYPT_REMOTE": "b2nextcloud:home-ops-nextcloud-backups",
            # Readable folder names; the job encrypts them too.
            "RCLONE_CONFIG_NCCRYPT_DIRECTORY_NAME_ENCRYPTION": "false",
        }
        for remote, folder in {"RUSTFSCNPG": "rustfs", "RUSTFSNEXTCLOUD": "rustfs", "B2CNPG": "b2", "B2NEXTCLOUD": "b2"}.items():
            self.env[f"RCLONE_CONFIG_{remote}_TYPE"] = "alias"
            self.env[f"RCLONE_CONFIG_{remote}_REMOTE"] = str(self.root / folder)
        fill(self.cnpg, 10)
        fill(self.nextcloud, 10)
        # A bucket always exists; a local folder has to be made.
        self.cnpg_copy.mkdir(parents=True)
        (self.nextcloud_copy / "current").mkdir(parents=True)
        self.assertEqual(self.run_job().returncode, 0)

    def test_every_remote_has_its_settings(self):
        # The other tests give the remotes local folders, so they don't notice a remote whose settings have another name.
        remotes = set(re.findall(r"\b([a-z0-9]+):[a-z]", SCRIPT)) - {"nccrypt"} | {"b2nextcloud"}
        self.assertEqual(remotes, {"rustfscnpg", "rustfsnextcloud", "b2cnpg", "b2nextcloud"})
        for remote in remotes:
            for setting in ("TYPE", "ENDPOINT", "ACCESS_KEY_ID", "SECRET_ACCESS_KEY"):
                self.assertRegex(HELMRELEASE, rf"\bRCLONE_CONFIG_{remote.upper()}_{setting}\b")

    def run_job(self):
        return subprocess.run([*SHELL, "-c", SCRIPT], env=self.env, capture_output=True, text=True)

    def before_nextcloud_sync(self, command):
        """Makes `rclone` run a shell command right before the job's Nextcloud sync."""
        wrapper = self.root / "bin/rclone"
        wrapper.parent.mkdir()
        rclone = shlex.quote(shutil.which("rclone"))
        wrapper.write_text(f'#!/bin/sh\ncase "$1 $2" in "sync rustfsnextcloud:"*) {command} ;; esac\nexec {rclone} "$@"\n')
        wrapper.chmod(0o755)
        self.env["PATH"] = f"{wrapper.parent}:{self.env['PATH']}"

    def remove(self, folder, count):
        for f in sorted(folder.iterdir())[:count]:
            f.unlink()

    def test_mirrors_additions_and_deletions(self):
        self.assertEqual((files(self.cnpg_copy), files(self.nextcloud_copy)), (10, 10))
        fill(self.cnpg, 12)
        self.remove(self.nextcloud, 3)
        self.assertEqual(self.run_job().returncode, 0)
        self.assertEqual(files(self.cnpg_copy), 12)
        self.assertEqual(files(self.nextcloud_copy / "current"), 7)
        self.assertEqual(files(self.nextcloud_copy / "deleted"), 3)

    def test_empty_source_keeps_its_copy_and_fails(self):
        for source, copy in ((self.cnpg, self.cnpg_copy), (self.nextcloud, self.nextcloud_copy / "current")):
            with self.subTest(source=source.name):
                self.remove(source, 10)
                result = self.run_job()
                self.assertEqual(result.returncode, 1)
                self.assertIn("ERROR: skipped", result.stdout)
                self.assertEqual(files(copy), 10)
                fill(source, 10)

    def test_threshold(self):
        self.env["MIN_SOURCE_PERCENT"] = "50"
        self.remove(self.cnpg, 5)
        self.assertEqual(self.run_job().returncode, 0)
        self.assertEqual(files(self.cnpg_copy), 5)
        self.remove(self.cnpg, 3)
        self.assertEqual(self.run_job().returncode, 1)
        self.assertEqual(files(self.cnpg_copy), 5)

    def test_source_wiped_after_the_count(self):
        self.env["MIN_SOURCE_PERCENT"] = "50"
        self.before_nextcloud_sync(f"rm -f {shlex.quote(str(self.nextcloud))}/*")
        self.assertEqual(self.run_job().returncode, 1)
        self.assertEqual(files(self.nextcloud_copy / "current"), 5)
        self.assertEqual(files(self.nextcloud_copy / "deleted"), 5)

    def test_unreadable_side_is_skipped(self):
        self.cnpg.rename(self.root / "gone")
        self.nextcloud_copy.rename(self.root / "gone-copy")
        result = self.run_job()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.count("ERROR: skipped"), 2)
        self.assertEqual(files(self.cnpg_copy), 10)

    def test_a_skipped_mirror_does_not_stop_the_other(self):
        self.remove(self.cnpg, 10)
        fill(self.nextcloud, 12)
        self.assertEqual(self.run_job().returncode, 1)
        self.assertEqual(files(self.nextcloud_copy / "current"), 12)

    def test_deleted_files_expire_only_after_a_good_run(self):
        today = datetime.date.today()
        old, recent = (self.nextcloud_copy / "deleted" / str(today - datetime.timedelta(days=d)) for d in (40, 10))
        # Files that a real run put there, so that their names decrypt.
        for folder in (recent, old):
            self.remove(self.nextcloud, 1)
            self.assertEqual(self.run_job().returncode, 0)
            next((self.nextcloud_copy / "deleted").glob(f"{today}*")).rename(folder)
        self.remove(self.nextcloud, 10)
        self.assertEqual(self.run_job().returncode, 1)
        self.assertTrue(old.exists())
        fill(self.nextcloud, 10)
        path = self.env["PATH"]
        self.before_nextcloud_sync("exit 1")
        self.assertEqual(self.run_job().returncode, 1)
        self.assertTrue(old.exists())
        self.env["PATH"] = path
        self.assertEqual(self.run_job().returncode, 0)
        self.assertFalse(old.exists())
        self.assertTrue(recent.exists())


if __name__ == "__main__":
    unittest.main()
