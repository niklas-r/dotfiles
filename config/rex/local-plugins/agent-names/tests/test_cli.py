import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from test_agent_names import ROOT, an

# A fake `rex` in $REX_BIN_DIR. Block labels live in $FAKE_REX_LABELS ({block_id: label});
# send and send-key append their args to $FAKE_REX_LABELS.sent.
FAKE_REX = """#!{python}
import json, os, sys
sys.path.insert(0, {tests!r})
from test_agent_names import session_blocks
path = os.environ["FAKE_REX_LABELS"]
labels = json.load(open(path))
args = sys.argv[1:]
if args[:1] == ["ls"]:
    print(json.dumps({{"sessions": [{{"session_id": "s1"}}, {{"session_id": "s2"}}]}}))
elif args[:2] == ["block", "ls"]:
    blocks = session_blocks(labels, args[3]).items()
    print(json.dumps({{"blocks": [{{"block_id": b, "label": l}} for b, l in blocks]}}))
elif args[:2] == ["block", "rename"]:
    labels[args[2]] = args[3]
    json.dump(labels, open(path, "w"))
elif args[0] in ("send", "send-key") and args[2] in labels and args[2] == args[4]:
    print(json.dumps(args), file=open(path + ".sent", "a"))
else:
    sys.exit("fake rex: unknown command or block")
"""


class FakeRexEnv:
    """Temp dir with a fake rex on PATH and an isolated XDG_STATE_HOME."""

    def __init__(self, test, labels, body=None):
        self.dir = Path(tempfile.mkdtemp())
        test.addCleanup(lambda: subprocess.run(["rm", "-rf", str(self.dir)]))
        fake = self.dir / "rex"
        fake.write_text(body or FAKE_REX.format(python=sys.executable, tests=str(ROOT / "tests")))
        fake.chmod(0o755)
        self.labels_path = self.dir / "labels.json"
        self.labels_path.write_text(json.dumps(labels))
        self.env = dict(os.environ, REX_BIN_DIR=str(self.dir), FAKE_REX_LABELS=str(self.labels_path),
                        XDG_STATE_HOME=str(self.dir / "state"))
        self.env.pop("REX_BLOCK", None)

    def labels(self):
        return json.loads(self.labels_path.read_text())

    def run(self, script, *args, block=None):
        env = dict(self.env, **({"REX_BLOCK": block} if block else {}))
        return subprocess.run([sys.executable, str(ROOT / "bin" / script), *args],
                              capture_output=True, text=True, env=env, timeout=30)


class LockTest(unittest.TestCase):
    def test_concurrent_writers_lose_no_updates(self):
        script = (
            "import sys; sys.path.insert(0, sys.argv[1]); import agent_names as an\n"
            "for i in range(40):\n"
            "    with an.state_lock(sys.argv[2]):\n"
            "        s = an.load_state(sys.argv[2]); s[f'{sys.argv[3]}:{i}'] = 'x'\n"
            "        an.save_state(sys.argv[2], s)\n"
        )
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "assignments.json")
            procs = [subprocess.Popen([sys.executable, "-c", script, str(ROOT), path, tag])
                     for tag in ("a", "b", "c")]
            for p in procs:
                self.assertEqual(p.wait(timeout=60), 0)
            self.assertEqual(len(an.load_state(path)), 120)

    def test_reroll_waits_for_lock_and_keeps_concurrent_update(self):
        fake = FakeRexEnv(self, {"block:1": "jerry", "block:2": "shell"})
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": fake.env["XDG_STATE_HOME"]}):
            path = an.state_path()
            an.save_state(path, {"block:1": "jerry"})
            with an.state_lock(path):
                proc = subprocess.Popen([sys.executable, str(ROOT / "bin" / "reroll"), "block:1"],
                                        env=fake.env, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, text=True)
                time.sleep(1)
                self.assertIsNone(proc.poll(), "reroll did not wait for the lock")
                an.save_state(path, dict(an.load_state(path), **{"block:2": "skye"}))
            out, err = proc.communicate(timeout=30)
            self.assertEqual(proc.returncode, 0, err)
            state = an.load_state(path)
        self.assertEqual(state["block:2"], "skye")
        self.assertNotIn(state["block:1"], {"jerry", "skye"})
        self.assertEqual(fake.labels()["block:1"], state["block:1"])
        self.assertEqual(out.strip(), state["block:1"])

    def test_reroll_without_block_fails(self):
        proc = FakeRexEnv(self, {}).run("reroll")
        self.assertNotEqual(proc.returncode, 0)


class WhoamiTest(unittest.TestCase):
    HANG = f"#!{sys.executable}\nimport time\ntime.sleep(60)\n"

    def test_names_unnamed_block_and_prints_identity(self):
        fake = FakeRexEnv(self, {"block:1": "claude"})
        proc = fake.run("whoami", "--wait", "5", block="block:1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        name = fake.labels()["block:1"]
        self.assertIn(f"(Rex block label: {name}).", proc.stdout)
        self.assertIn(f'{ROOT / "bin" / "agent"} send NAME "..."', proc.stdout)

    def test_named_block_keeps_its_name(self):
        fake = FakeRexEnv(self, {"block:1": "jerry"})
        proc = fake.run("whoami", block="block:1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("You are Jerry (Rex block label: jerry).", proc.stdout)
        self.assertEqual(fake.labels(), {"block:1": "jerry"})

    def test_identity_always_includes_scope_note(self):
        for name in ("jerry", "jerry-2"):
            proc = FakeRexEnv(self, {"block:1": name}).run("whoami", block="block:1")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            lines = proc.stdout.splitlines()
            self.assertTrue(lines[0].startswith("You are "), name)
            self.assertIn("chat replies to the user only", lines[1])
            self.assertIn("must not change your reasoning, accuracy", lines[1])
            self.assertIn("messages to other agents", lines[1])

    def test_release_clears_the_agent_label_silently(self):
        fake = FakeRexEnv(self, {"block:1": "jerry"})
        proc = fake.run("whoami", "--release", "--wait", "5", block="block:1")
        self.assertEqual((proc.returncode, proc.stdout), (0, ""), proc.stderr)
        self.assertEqual(fake.labels(), {"block:1": ""})

    def test_list_shows_named_blocks_and_scope_note(self):
        proc = FakeRexEnv(self, {"block:1": "jerry", "block:2": "shell"}).run("whoami", "--list")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("jerry\tJerry (block:1)", proc.stdout)
        self.assertNotIn("shell", proc.stdout)
        self.assertIn("chat replies to the user only", proc.stdout)

    def test_wait_bounds_hanging_rex_by_wait_time(self):
        for args in (["--wait", "1"], ["--list", "--wait", "1"]):
            start = time.monotonic()
            proc = FakeRexEnv(self, {}, body=self.HANG).run("whoami", *args, block="block:1")
            self.assertLess(time.monotonic() - start, 4, args)
            self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""))

    def test_wait_bounds_held_lock_by_wait_time(self):
        fake = FakeRexEnv(self, {"block:1": "shell"})
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": fake.env["XDG_STATE_HOME"]}):
            with an.state_lock(an.state_path()):
                start = time.monotonic()
                proc = fake.run("whoami", "--wait", "1", block="block:1")
                self.assertLess(time.monotonic() - start, 4)
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""))
        self.assertEqual(fake.labels(), {"block:1": "shell"})

    def test_hanging_rex_without_wait_times_out(self):
        start = time.monotonic()
        proc = FakeRexEnv(self, {}, body=self.HANG).run("whoami", block="block:1")
        self.assertLess(time.monotonic() - start, 10)
        self.assertNotEqual(proc.returncode, 0)

    def test_wait_with_failing_rex_is_silent(self):
        proc = FakeRexEnv(self, {}, body="#!/bin/sh\nexit 1\n").run("whoami", "--wait", "1",
                                                                     block="block:1")
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""))

    def test_wait_outside_block_is_silent(self):
        proc = FakeRexEnv(self, {}).run("whoami", "--wait", "1")
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""))

    def test_outside_block_fails(self):
        proc = FakeRexEnv(self, {}).run("whoami")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("REX_BLOCK", proc.stderr)

    def test_gone_block_fails(self):
        proc = FakeRexEnv(self, {"block:2": "shell"}).run("whoami", block="block:1")
        self.assertNotEqual(proc.returncode, 0)



class SendTest(unittest.TestCase):
    def send(self, state, *args):
        fake = FakeRexEnv(self, {"block:1": "jerry", "block:2": "skye"})
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": fake.env["XDG_STATE_HOME"]}):
            an.save_state(an.state_path(), state)
        proc = fake.run("send", *args, block="block:1")
        sent = Path(f"{fake.labels_path}.sent")
        return proc, [json.loads(line) for line in sent.read_text().splitlines()] if sent.exists() else []

    def test_types_message_into_named_block_by_id(self):
        proc, sent = self.send({"block:2": "skye"}, "skye", "hello", "world")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(sent, [["send", "-s", "block:2", "-b", "block:2", "--", "hello world"],
                                ["send-key", "-s", "block:2", "-b", "block:2", "enter"]])

    def test_unknown_name_fails(self):
        proc, sent = self.send({"block:2": "skye"}, "jerry", "hi")
        self.assertEqual((proc.returncode, sent), (1, []))
        self.assertIn("no agent named jerry", proc.stderr)

    def test_gone_block_fails(self):
        proc, sent = self.send({"block:9": "rex"}, "rex", "hi")
        self.assertEqual((proc.returncode, sent), (1, []))
        self.assertIn("cannot reach rex (block:9)", proc.stderr)

    def test_missing_message_is_usage_error(self):
        proc, _ = self.send({}, "skye")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("Usage", proc.stderr)


if __name__ == "__main__":
    unittest.main()
