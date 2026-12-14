import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import agent_diff as ad
import runner
import snapshot


class ScopeArgs(unittest.TestCase):
    def test_scopes(self):
        self.assertEqual(ad.scope_args("1", "abc123"), ["abc123"])
        self.assertEqual(ad.scope_args("2", "origin/main"), ["origin/main..."])
        self.assertEqual(ad.scope_args("3", None), ["HEAD"])


class Timestamps(unittest.TestCase):
    def test_parse_etime(self):
        self.assertEqual(ad.parse_etime("   05:03\n"), 303)
        self.assertEqual(ad.parse_etime("02:05:03"), 7503)
        self.assertEqual(ad.parse_etime("3-02:05:03"), 266703)

    def test_before_arg(self):
        self.assertEqual(ad.before_arg(datetime(2026, 11, 6, 10, 0, 1)), "2026-11-06 10:00:01")


class Paths(unittest.TestCase):
    def test_repo_dir_is_foreground_cwd(self):
        self.assertEqual(ad.repo_dir({"foreground": {"cwd": "/a"}, "child": {"pid": 1}}), "/a")
        self.assertIsNone(ad.repo_dir({"foreground": None}))


class SnapshotRef(unittest.TestCase):
    def test_ref_name(self):
        self.assertEqual(snapshot.ref_name("block:01ab-cd", 7), "refs/agent-diff/block_01ab-cd_7")


class OpenDiff(unittest.TestCase):
    """open_diff against a real git repo, with the rex calls mocked."""

    def setUp(self):
        self.repo = tempfile.mkdtemp(suffix=" 100% #1")
        self.addCleanup(shutil.rmtree, self.repo)
        for cmd in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "x"]):
            subprocess.run(["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@t", *cmd],
                           check=True)
        self.calls = []
        real_run = runner.run

        def run(cmd, **kw):
            if cmd[:3] == ["ps", "-o", "etime="]:
                return subprocess.CompletedProcess(cmd, 0, "01:00:00\n", "")  # agent started 1h ago
            if cmd[0] != "rex":
                return real_run(cmd, **kw)
            self.calls.append(cmd)
            out = ({"window_id": "window:9"} if cmd[1:3] == ["window", "new"]
                   else {"foreground": {"pid": 42, "name": "claude", "cwd": self.repo}})
            return subprocess.CompletedProcess(cmd, 0, json.dumps(out), "")

        patch = mock.patch.object(runner, "run", side_effect=run)
        patch.start()
        self.addCleanup(patch.stop)

    def window_cmd(self):
        self.assertEqual(self.calls[0], ["rex", "block", "call", "-b", "block:1", "process"])
        return self.calls[-1]

    def test_uncommitted_opens_diff_window_in_agent_repo(self):
        self.assertEqual(runner.open_diff("3", "block:1", "session:1"), "window:9")
        self.assertEqual(self.window_cmd(), [
            "rex", "window", "new", "-s", "session:1", "diff", "--json", "-c", self.repo, "--",
            "nvim", "-c", "CodeDiff --exit-on-close HEAD"])

    def test_vs_base_uses_default_branch(self):
        runner.open_diff("2", "block:1")
        self.assertTrue(self.window_cmd()[-1].endswith(" main..."))

    def test_session_scope_uses_snapshot_ref(self):
        ref = snapshot.ref_name("block:1", 42)
        self.assertTrue(snapshot.snapshot(self.repo, ref))
        runner.open_diff("1", "block:1")
        self.assertTrue(self.window_cmd()[-1].endswith(" " + ref))

    def test_session_scope_without_snapshot_uses_last_commit_before_agent_start(self):
        def commit(msg, age):
            date = f"@{int(time.time()) - age} +0000"
            subprocess.run(["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit",
                            "-q", "--allow-empty", "-m", msg],
                           env=dict(os.environ, GIT_COMMITTER_DATE=date), check=True)
            return runner.git(self.repo, "rev-parse", "HEAD").stdout.strip()

        before = commit("before", 7200)
        commit("during", 60)
        runner.open_diff("1", "block:1")
        self.assertTrue(self.window_cmd()[-1].endswith(" " + before))

    def test_not_a_repo_fails(self):
        shutil.rmtree(Path(self.repo) / ".git")
        with self.assertRaises(runner.DiffError):
            runner.open_diff("3", "block:1")


class LaunchdPath(unittest.TestCase):
    """Rex runs action commands with whatever PATH the server has."""

    PATH = "/usr/bin:/bin:/usr/sbin:/sbin"

    def fake_bin(self, name):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        exe = tmp / name
        exe.write_text("#!/bin/sh\nexit 0\n")
        exe.chmod(0o755)
        return exe

    def test_rex_found_in_rex_bin_dir(self):
        rex = self.fake_bin("rex")
        self.assertEqual(ad.tool("rex", {"PATH": self.PATH, "REX_BIN_DIR": str(rex.parent)}, extra=()),
                         str(rex))

    def test_rex_app_bin_wins_over_path(self):
        app, on_path = self.fake_bin("rex"), self.fake_bin("rex")
        with mock.patch.object(ad, "REX_APP_BIN", app.parent):
            self.assertEqual(ad.tool("rex", {"PATH": str(on_path.parent)}, extra=()), str(app))

    def test_tool_found_outside_path(self):
        nvim = self.fake_bin("nvim")
        self.assertEqual(ad.tool("nvim", {"PATH": self.PATH}, extra=(str(nvim.parent),)), str(nvim))

    def test_open_rejects_bad_usage(self):
        proc = subprocess.run([sys.executable, str(ROOT / "bin/open"), "9", "block:1"],
                              capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("Usage", proc.stderr)


if __name__ == "__main__":
    unittest.main()
