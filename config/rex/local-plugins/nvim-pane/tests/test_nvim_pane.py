import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import nvim_pane as np


class Paths(unittest.TestCase):
    def test_socket_path_uses_xdg_then_tmpdir(self):
        self.assertEqual(np.socket_path("window:abc", {"XDG_RUNTIME_DIR": "/run/u", "TMPDIR": "/t"}), "/run/u/rex-nvim-pane/window_abc.sock")
        self.assertEqual(np.socket_path("window:abc", {"TMPDIR": "/t/"}), "/t/rex-nvim-pane/window_abc.sock")

    def test_socket_window_inverts(self):
        self.assertEqual(np.socket_window("/x/window_01a-b.sock"), "window:01a-b")

    def test_daemon_env(self):
        env = np.daemon_env("window:w", "block:b", "session:s", {"REX_BLOCK": "block:x", "REX_SESSION": "session:old", "A": "1"})
        self.assertEqual(env, {"A": "1", "REX_SESSION": "session:s", "REX_BLOCK": "block:b", "REX_NVIM_WINDOW": "window:w", "COLORTERM": "truecolor"})


class Git(unittest.TestCase):
    def test_parse_status(self):
        raw = " M b.py\0?? a dir/n.txt\0D  gone\0R  new.py\0old.py\0 D gone2\0A  c\0"
        self.assertEqual(np.parse_status(raw), [("a dir/n.txt", True), ("b.py", False), ("c", False), ("new.py", False)])
        self.assertEqual(np.parse_status(""), [])

    def test_parse_numstat(self):
        raw = "3\t1\ta.py\0-\t-\timg.png\0"
        self.assertEqual(np.parse_numstat(raw), {"a.py": "+3 -1", "img.png": "bin"})

    def test_first_hunk_line(self):
        diff = "diff --git a/f b/f\n@@ -4,0 +5,2 @@ x\n+a\n+b\n@@ -9 +12 @@\n"
        self.assertEqual(np.first_hunk_line(diff), 5)
        self.assertEqual(np.first_hunk_line("@@ -3 +0,0 @@\n"), 1)
        self.assertEqual(np.first_hunk_line(""), 1)


class Robustness(unittest.TestCase):
    def test_vim_string_keeps_non_bmp_chars(self):
        self.assertEqual(np.vim_string('/r/ü😀"\\.txt'), '"/r/ü😀\\"\\\\.txt"')

    def test_numstat_path_with_tab(self):
        self.assertEqual(np.parse_numstat("1\t0\ta\tb.txt\0"), {"a\tb.txt": "+1 -0"})

    def test_format_files_round_trips_tab_and_newline(self):
        items = [{"id": "a\tb\nc", "subtitle": "+1 -0", "line": 3}, {"id": "n", "subtitle": "new", "line": 1}]
        self.assertEqual(np.format_files("/r", items), "/r\0a\tb\nc\0+1 -0\x003\0n\0new\x001\0")

    def test_changed_files_literal_paths_and_odd_names(self):
        with tempfile.TemporaryDirectory() as d:
            def sh(*a):
                subprocess.run(["git", "-C", d, *a], check=True, capture_output=True)
            sh("init", "-q")
            sh("config", "user.email", "t@t")
            sh("config", "user.name", "t")
            names = ["f1.txt", "f[1].txt", ":x.txt", "ü😀.txt", "t\tn.txt"]
            for n in names:
                Path(d, n).write_text("a\nb\n")
            sh("add", "-A")
            sh("commit", "-qm", "x")
            Path(d, "f1.txt").write_text("a\nb\nc\n")
            Path(d, "f[1].txt").write_text("changed\nb\n")
            Path(d, ":x.txt").write_text("a\nchanged\n")
            Path(d, "ü😀.txt").write_text("a\nb\nc\n")
            Path(d, "t\tn.txt").write_text("a\nb\nc\n")
            items = {i["id"]: i for i in np.changed_files(d)}
            self.assertEqual(items["f[1].txt"]["line"], 1)
            self.assertEqual(items["f1.txt"]["line"], 3)
            self.assertEqual(items[":x.txt"]["line"], 2)
            self.assertEqual(items["ü😀.txt"]["line"], 3)
            self.assertEqual(items["t\tn.txt"]["subtitle"], "+1 -0")

    def test_run_decodes_non_utf8_losslessly(self):
        out = np.run(["printf", r"a\377b"]).stdout
        self.assertEqual(out.encode(errors="surrogateescape"), b"a\xffb")

    def test_gc_skips_young_sockets(self):
        with tempfile.TemporaryDirectory() as d:
            env = {"XDG_RUNTIME_DIR": d}
            young, old = Path(np.socket_path("window:y", env)), Path(np.socket_path("window:o", env))
            young.parent.mkdir()
            for s in (young, old):
                s.touch()
            os.utime(old, (time.time() - 60,) * 2)
            quit_calls = []
            saved = (np.socket_dir, np.live_windows, np.run)
            np.socket_dir = lambda env=os.environ: young.parent
            np.live_windows = lambda: {"window:other"}
            np.run = lambda cmd, **kw: quit_calls.append(cmd[2])
            try:
                np.gc()
            finally:
                np.socket_dir, np.live_windows, np.run = saved
            self.assertEqual(quit_calls, [str(old)])
            self.assertTrue(young.exists())


class Rex(unittest.TestCase):
    def test_root_cwd_tolerates_nulls(self):
        self.assertEqual(np.process_cwd({"foreground": {"cwd": "/p"}}), "/p")
        self.assertIsNone(np.process_cwd({"foreground": None}))
        self.assertIsNone(np.process_cwd({}))

    def test_pane_block_is_per_window(self):
        bs = [
            {"block_id": "b1", "window_id": "w1", "label": "nvim-pane"},
            {"block_id": "b2", "window_id": "w2", "label": "nvim-pane"},
            {"block_id": "b3", "window_id": "w2", "label": "x"},
        ]
        self.assertEqual(np.pane_block(bs, "w2"), "b2")
        self.assertIsNone(np.pane_block(bs[2:], "w2"))


if __name__ == "__main__":
    unittest.main()
