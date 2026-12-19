#!/usr/bin/env python3
"""Regression tests for tools/ramtest/check_build_inputs.py.

Covers the two Dec 19 build failures: a stale package file in the core tree
(the FIT passed its gate without the pbuf fix) and a DTS that is not the
pinned input (found only after staging started). Synthetic files; the DTS
cases use the committed 91ead84 file when the checkout has it.
"""
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TOOL = REPO / "tools/ramtest/check_build_inputs.py"
DTS = "target/linux/qualcommax/dts/ipq5018-archer-ax23-v2.dts"
REL = "package/nss/nss-tools/files/nss-dwmac-up"
INST = "usr/sbin/nss-dwmac-up"
NEW, OLD = b"#!/bin/sh\n# fixed predicate\n", b"#!/bin/sh\n# stale\n"


def run(tool, *args):
    r = subprocess.run([sys.executable, "-I", str(tool), *map(str, args)], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def git(*a, cwd=None, **kw):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, check=kw.get("check", True))


def pinned_dts():
    r = git("show", f"91ead84:{DTS}", cwd=REPO, check=False)
    return r.stdout if r.returncode == 0 else None


class Dts(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.d = self.t / DTS
        self.d.parent.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.t, True)

    def test_pin_equals_make_candidate(self):
        mk = (REPO / "research/wifi-nss-ref-b/dts-candidate/make-candidate.sh").read_text()
        m = re.search(r'"([0-9a-f]{64})  \$out/ipq5018-archer-ax23-v2\.dts"', mk)
        self.assertIn(f'DTS_SHA = "{m.group(1)}"', TOOL.read_text())

    def test_wrong_dts_refused_without_change(self):
        self.d.write_bytes(b"/* research-staged, not the pinned file */\n")
        rc, out = run(TOOL, "dts", self.t)
        self.assertEqual(rc, 4)
        self.assertIn("pinned", out)
        self.assertIn("Recovery", out)
        self.assertEqual(self.d.read_bytes(), b"/* research-staged, not the pinned file */\n")

    def test_missing_dts_refused(self):
        self.assertEqual(run(TOOL, "dts", self.t)[0], 4)

    def test_pinned_dts_accepted_and_pre_ramtest_wins(self):
        good = pinned_dts()
        if good is None:
            self.skipTest("commit 91ead84 not in this checkout")
        self.d.write_bytes(good)
        self.assertEqual(run(TOOL, "dts", self.t)[0], 0)
        # build starts from .pre-ramtest: a wrong one is refused even if the live DTS is right
        pre = self.d.with_name(self.d.name + ".pre-ramtest")
        pre.write_bytes(b"stale\n")
        self.assertEqual(run(TOOL, "dts", self.t)[0], 4)
        # ...and a right one is accepted even if the live DTS was replaced by an earlier candidate
        pre.write_bytes(good)
        self.d.write_bytes(b"candidate\n")
        self.assertEqual(run(TOOL, "dts", self.t)[0], 0)

    def test_repo_head_dts_is_not_the_pin(self):
        # the staged DTS at research HEAD differs from the pin; this is why the Dec 19 build stopped
        head = REPO / DTS
        if not head.is_file() or pinned_dts() in (None, head.read_bytes()):
            self.skipTest("repo HEAD DTS equals the pin or is absent")
        shutil.copyfile(head, self.d)
        self.assertEqual(run(TOOL, "dts", self.t)[0], 4)


class Packages(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.t, True)
        self.repo, self.core, self.root = self.t / "repo", self.t / "core", self.t / "root"
        tdir = self.repo / "tools/ramtest"
        tdir.mkdir(parents=True)
        shutil.copy(TOOL, tdir)
        (tdir / "required-sources.txt").write_text(f"# test list\n{REL}   {INST}\n")
        (self.repo / REL).parent.mkdir(parents=True)
        (self.repo / REL).write_bytes(NEW)
        git("init", "-q", cwd=self.repo)
        git("-c", "user.name=t", "-c", "user.email=t@t", "add", "-A", cwd=self.repo)
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x", cwd=self.repo)
        self.tool = tdir / "check_build_inputs.py"
        (self.core / REL).parent.mkdir(parents=True)
        (self.root / INST).parent.mkdir(parents=True)

    def test_matching_core_ok(self):
        (self.core / REL).write_bytes(NEW)
        self.assertEqual(run(self.tool, "packages", self.core)[0], 0)

    def test_stale_core_detected_and_untouched(self):
        (self.core / REL).write_bytes(OLD)
        rc, out = run(self.tool, "packages", self.core)
        self.assertEqual(rc, 4)
        self.assertIn("STALE", out)
        self.assertIn(REL, out)
        self.assertEqual((self.core / REL).read_bytes(), OLD)  # never overwritten without --sync

    def test_missing_core_file_detected(self):
        self.assertEqual(run(self.tool, "packages", self.core)[0], 4)

    def test_sync_copies_only_listed_file_and_keeps_backup(self):
        (self.core / REL).write_bytes(OLD)
        other = self.core / "package/nss/nss-tools/files/other"
        other.write_bytes(b"keep")
        rc, out = run(self.tool, "packages", self.core, "--sync")
        self.assertEqual(rc, 0, out)
        self.assertEqual((self.core / REL).read_bytes(), NEW)
        self.assertEqual(other.read_bytes(), b"keep")
        backups = list((self.core / REL).parent.glob("nss-dwmac-up.pre-sync.*"))
        self.assertEqual([b.read_bytes() for b in backups], [OLD])
        self.assertEqual(run(self.tool, "packages", self.core)[0], 0)

    def test_dirty_repo_file_refused(self):
        (self.core / REL).write_bytes(NEW)
        (self.repo / REL).write_bytes(NEW + b"# edit\n")
        rc, out = run(self.tool, "packages", self.core)
        self.assertEqual(rc, 4)
        self.assertIn("uncommitted", out)

    def test_rootfs_stale_detected(self):
        (self.root / INST).write_bytes(OLD)
        rc, out = run(self.tool, "rootfs", self.root)
        self.assertEqual(rc, 4)
        self.assertIn("lacks the intended change", out)

    def test_rootfs_match_and_missing(self):
        self.assertEqual(run(self.tool, "rootfs", self.root)[0], 4)  # not installed
        (self.root / INST).write_bytes(NEW)
        self.assertEqual(run(self.tool, "rootfs", self.root)[0], 0)

    def test_usage(self):
        self.assertEqual(run(self.tool)[0], 64)
        self.assertEqual(run(self.tool, "packages", self.core, "--force")[0], 64)


if __name__ == "__main__":
    unittest.main()
