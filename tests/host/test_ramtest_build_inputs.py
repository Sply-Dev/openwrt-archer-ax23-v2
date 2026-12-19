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


class Provenance(unittest.TestCase):
    """A required file must exist at HEAD; untracked, ignored or staged-only files have no commit."""

    EXTRA = "package/kernel/mac80211/files/extra-required"
    setUp = Packages.setUp

    def listed(self, content=b"x\n"):
        lst = self.repo / "tools/ramtest/required-sources.txt"
        lst.write_text(lst.read_text() + f"{self.EXTRA}   etc/extra\n")
        (self.repo / self.EXTRA).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / self.EXTRA).write_bytes(content)
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "list", cwd=self.repo)  # list itself is tracked
        (self.core / self.EXTRA).parent.mkdir(parents=True, exist_ok=True)
        (self.core / self.EXTRA).write_bytes(content)
        (self.core / REL).write_bytes(NEW)
        (self.root / "etc").mkdir(parents=True, exist_ok=True)
        (self.root / "etc/extra").write_bytes(content)
        (self.root / INST).write_bytes(NEW)

    def check_refused(self):
        for cmd in (("packages", self.core), ("rootfs", self.root)):
            rc, out = run(self.tool, *cmd)
            self.assertEqual(rc, 4, out)
            self.assertIn("not committed at HEAD", out)
            self.assertIn(self.EXTRA, out)

    def test_untracked_refused(self):
        self.listed()
        self.check_refused()

    def test_staged_only_refused(self):
        self.listed()
        git("add", self.EXTRA, cwd=self.repo)
        self.check_refused()

    def test_ignored_refused(self):
        self.listed()
        (self.repo / ".git/info/exclude").write_text(self.EXTRA + "\n")
        self.check_refused()

    def test_committed_file_names_its_commit(self):
        self.listed()
        git("add", self.EXTRA, cwd=self.repo)
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "extra", cwd=self.repo)
        sha = git("rev-parse", "--short", "HEAD", cwd=self.repo).stdout.decode().strip()
        for cmd in (("packages", self.core), ("rootfs", self.root)):
            rc, out = run(self.tool, *cmd)
            self.assertEqual(rc, 0, out)
            self.assertIn(f"commit {sha}", out)

    def test_not_a_git_checkout_fails_closed(self):
        shutil.rmtree(self.repo / ".git")
        (self.core / REL).write_bytes(NEW)
        self.assertEqual(run(self.tool, "packages", self.core)[0], 4)


class StagedPbufInit(unittest.TestCase):
    PB = "etc/init.d/qca-nss-pbuf"

    def setUp(self):
        Packages.setUp(self)
        (self.root / INST).write_bytes(NEW)
        self.staged = self.t / "staged-init"
        self.staged.write_bytes(b"#!/bin/sh /etc/rc.common\n# patched pbuf\n")
        (self.root / self.PB).parent.mkdir(parents=True)

    def rootfs(self, *extra):
        return run(self.tool, "rootfs", self.root, *extra)

    def test_image_matches_staged(self):
        (self.root / self.PB).write_bytes(self.staged.read_bytes())
        rc, out = self.rootfs(self.staged)
        self.assertEqual(rc, 0, out)
        self.assertIn(self.PB, out)

    def test_image_has_pristine_init_refused(self):
        (self.root / self.PB).write_bytes(b"#!/bin/sh /etc/rc.common\n# pristine\n")
        rc, out = self.rootfs(self.staged)
        self.assertEqual(rc, 4)
        self.assertIn("lacks the intended pbuf init", out)

    def test_image_without_init_refused(self):
        rc, out = self.rootfs(self.staged)
        self.assertEqual(rc, 4)
        self.assertIn("not in the built rootfs", out)

    def test_missing_staged_file_refused(self):
        (self.root / self.PB).write_bytes(b"x")
        rc, out = self.rootfs(self.t / "nope")
        self.assertEqual(rc, 4)
        self.assertIn("not found", out)

    def test_still_reports_required_file_mismatch(self):
        (self.root / self.PB).write_bytes(self.staged.read_bytes())
        (self.root / INST).write_bytes(OLD)
        self.assertEqual(self.rootfs(self.staged)[0], 4)


class SyncFlag(unittest.TestCase):
    """Only AX23_RAMTEST_SYNC=1 may turn on --sync in build-refb-ramtest.sh."""

    SCRIPT = REPO / "tools/ramtest/build-refb-ramtest.sh"

    def flag(self, **env):
        # The helper is a single line; never run more of the build script than that.
        lines = [l for l in self.SCRIPT.read_text().splitlines() if l.startswith("sync_flag() {") and l.endswith("}")]
        self.assertEqual(len(lines), 1)
        fn = lines[0]
        r = subprocess.run(["sh", "-c", fn + "\nprintf '[%s]' $(sync_flag)"], capture_output=True, text=True,
                           env={"PATH": "/usr/bin:/bin", **env})
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_unset(self):
        self.assertEqual(self.flag(), "[]")

    def test_only_exactly_one_enables(self):
        self.assertEqual(self.flag(AX23_RAMTEST_SYNC="1"), "[--sync]")
        for v in ("", "0", "2", "01", "1 ", " 1", "true", "yes", "-1", "1;touch x", "$(id)"):
            self.assertEqual(self.flag(AX23_RAMTEST_SYNC=v), "[]", repr(v))

    def test_script_uses_the_helper_not_the_plus_expansion(self):
        text = self.SCRIPT.read_text()
        self.assertIn("$(sync_flag)", text)
        self.assertNotIn(":+--sync", text)


if __name__ == "__main__":
    unittest.main()
