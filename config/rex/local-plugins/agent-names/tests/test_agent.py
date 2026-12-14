import json
import os
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from test_agent_names import ROOT, an
import rex_agents as ra
from test_cli import FakeRexEnv

# Like test_cli's fake rex, plus `block call` (replies from $FAKE_REX_LABELS.calls,
# {block_id: {method: reply}}; a missing reply fails), `run` and `capture` (prints .screen).
# Logs every call to .log.
FAKE_REX = """#!{python}
import json, os, sys
sys.path.insert(0, {tests!r})
from test_agent_names import session_blocks
path = os.environ["FAKE_REX_LABELS"]
labels = json.load(open(path))
calls = json.load(open(path + ".calls")) if os.path.exists(path + ".calls") else {{}}
args = sys.argv[1:]
print(json.dumps(args), file=open(path + ".log", "a"))
if args[:1] == ["ls"]:
    print(json.dumps({{"sessions": [{{"session_id": "s1"}}, {{"session_id": "s2"}}]}}))
elif args[:2] == ["block", "ls"]:
    blocks = session_blocks(labels, args[3]).items()
    print(json.dumps({{"blocks": [{{"block_id": b, "label": l}} for b, l in blocks]}}))
elif args[:2] == ["block", "rename"]:
    labels[args[2]] = args[3]
    json.dump(labels, open(path, "w"))
elif args[:2] == ["block", "call"] and args[3] == args[5] and args[6] in calls.get(args[3], {{}}):
    print(json.dumps(calls[args[3]][args[6]]))
elif args[:1] == ["capture"] and args[2] in labels and args[2] == args[4]:
    sys.stdout.write(open(path + ".screen").read())
elif args[:1] == ["run"]:
    labels["block:new"] = args[args.index("--label") + 1]
    json.dump(labels, open(path, "w"))
    print(json.dumps({{"block_ids": ["block:new"], "window_id": "window:new"}}))
elif not (args[0] in ("send", "send-key") and args[2] in labels and args[2] == args[4]):
    sys.exit("fake rex: unknown command or block")
"""


SH = ["/bin/zsh", "-l", "-i", "-c", ra.SHELL_AFTER, "/bin/zsh"]


class AgentEnv(FakeRexEnv):
    def __init__(self, test, labels, state=None, calls=None):
        super().__init__(test, labels, FAKE_REX.format(python=sys.executable, tests=str(ROOT / "tests")))
        self.env["SHELL"] = "/bin/zsh"
        Path(f"{self.labels_path}.calls").write_text(json.dumps(calls or {}))
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.env["XDG_STATE_HOME"]}):
            self.path = an.state_path()
            an.save_state(self.path, state or {})

    def state(self):
        return an.load_state(self.path)

    def log(self, cmd=None):
        log = Path(f"{self.labels_path}.log")
        lines = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        return [args for args in lines if cmd is None or args[0] == cmd]

    def agent(self, *args, block=None):
        return self.run("agent", *args, block=block)


class ListGetTest(unittest.TestCase):
    calls = {
        "block:1": {"process": {"foreground": {"cwd": "/w/a", "name": "claude"}},
                    "program_status": {"records": [{"state": "idle", "app": "claude-code"},
                                                   {"state": "working", "app": "other"}]}},
        "block:2": {"pwd": {"pwd": "file://host/w/my%20dir"}, "program_status": {"records": []}},
    }

    def env(self):
        return AgentEnv(self, {"block:1": "jerry", "block:2": "skye", "block:3": "shell",
                               "block:4": "reviewer", "block:5": "other", "block:6": ""},
                        state={"block:4": "reviewer", "block:6": "nova", "block:gone": "old"}, calls=self.calls)

    def test_list_maps_fields_with_null_fallbacks(self):
        proc = self.env().agent("list", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout), [
            {"name": "jerry", "block_id": "block:1", "cwd": "/w/a", "program": "claude",
             "app": "claude-code", "state": "idle", "released": False},
            {"name": "nova", "block_id": "block:6", "cwd": None, "program": None,
             "app": None, "state": None, "released": True},
            {"name": "reviewer", "block_id": "block:4", "cwd": None, "program": None,
             "app": None, "state": None, "released": False},
            {"name": "skye", "block_id": "block:2", "cwd": "/w/my dir", "program": None,
             "app": None, "state": None, "released": False},
        ])

    def test_root_record_wins_over_subagent_records(self):
        calls = {"block:1": {"program_status": {"records": [{"id": "sub", "state": "working", "app": "claude-code"},
                                                            {"state": "idle", "app": "claude-code"}]}}}
        env = AgentEnv(self, {"block:1": "jerry"}, calls=calls)
        self.assertEqual(json.loads(env.agent("get", "jerry", "--json").stdout)["state"], "idle")

    def test_get_any_finds_a_non_agent_label(self):
        env = self.env()
        self.assertEqual(env.agent("get", "shell", "--json").returncode, 1)
        proc = env.agent("get", "shell", "--json", "--any")
        self.assertEqual((proc.returncode, json.loads(proc.stdout)["block_id"]), (0, "block:3"), proc.stderr)
        self.assertEqual(env.agent("get", "nobody", "--json", "--any").returncode, 1)
        self.assertEqual(env.agent("get", "old", "--json", "--any").returncode, 1)  # its block is gone

    def test_released_block_is_found_under_its_assigned_name(self):
        env = self.env()
        for args in (["get", "nova", "--json"], ["get", "nova", "--json", "--any"]):
            proc = env.agent(*args)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual({k: json.loads(proc.stdout)[k] for k in ("block_id", "released")},
                             {"block_id": "block:6", "released": True}, args)

    def test_name_taken_by_label_or_live_assignment(self):
        labels, state = {"b1": "jerry", "b2": ""}, {"b2": "nova", "b9": "old"}
        self.assertEqual([ra.name_taken(n, labels, state) for n in ("jerry", "nova", "old", "skye")],
                         ["b1", "b2", None, None])

    def test_get_returns_one_agent(self):
        proc = self.env().agent("get", "jerry", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["cwd"], "/w/a")

    def test_get_missing_exits_1(self):
        for name in ("rex", "shell"):
            proc = self.env().agent("get", name, "--json")
            self.assertEqual((proc.returncode, proc.stdout), (1, ""), name)
            self.assertIn(f"no live agent named {name}", proc.stderr)


class MeSendRunTest(unittest.TestCase):
    def test_me_outside_rex_exits_2(self):
        proc = AgentEnv(self, {"block:1": "jerry"}).agent("me")
        self.assertEqual((proc.returncode, proc.stdout), (2, ""))
        self.assertIn("REX_BLOCK", proc.stderr)

    def test_me_names_the_block(self):
        env = AgentEnv(self, {"block:1": "claude"})
        proc = env.agent("me", block="block:1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), env.labels()["block:1"])
        self.assertEqual(env.state(), {"block:1": proc.stdout.strip()})

    def test_send_delegates(self):
        env = AgentEnv(self, {"block:1": "jerry", "block:2": "skye"}, state={"block:2": "skye"})
        proc = env.agent("send", "skye", "hello", "world")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(env.log("send") + env.log("send-key"),
                         [["send", "-s", "block:2", "-b", "block:2", "--", "hello world"],
                          ["send-key", "-s", "block:2", "-b", "block:2", "enter"]])

    def test_send_unknown_name_exits_1(self):
        proc = AgentEnv(self, {"block:1": "jerry"}).agent("send", "skye", "hi")
        self.assertEqual(proc.returncode, 1)

    def test_run_types_shell_quoted_command(self):
        env = AgentEnv(self, {"block:2": "skye"}, state={"block:2": "skye"})
        proc = env.agent("run", "skye", "--", "cd", "/w/my dir")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(env.log("send"), [["send", "-s", "block:2", "-b", "block:2", "--", "cd '/w/my dir'"]])


class WaitReadTest(unittest.TestCase):
    def env(self, state):
        calls = {"block:1": {"program_status": {"records": [{"state": state, "app": "claude-code"}]}}}
        return AgentEnv(self, {"block:1": "jerry"}, state={"block:1": "jerry"}, calls=calls)

    def test_wait_returns_once_state_matches(self):
        env = self.env("working")
        calls = {"block:1": {"program_status": {"records": [{"state": "done", "app": "claude-code"}]}}}
        later = threading.Timer(1, lambda: Path(f"{env.labels_path}.calls").write_text(json.dumps(calls)))
        later.start()
        self.addCleanup(later.cancel)
        start = time.monotonic()
        proc = env.agent("wait", "jerry", "--until", "idle", "--until", "done", "--timeout", "20")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["state"], "done")
        self.assertLess(time.monotonic() - start, 10)

    def test_wait_timeout_or_missing_agent_exits_1(self):
        for args in (["jerry", "--until", "idle", "--timeout", "0"], ["skye", "--until", "working"]):
            proc = self.env("working").agent("wait", *args)
            self.assertEqual((proc.returncode, proc.stdout), (1, ""), args)

    def test_help_shows_repeated_until(self):
        proc = self.env("idle").agent("--help")
        self.assertIn("--until STATE [--until STATE ...]", proc.stdout)
        self.assertNotIn("STATE...", proc.stdout)

    def test_read_prints_last_lines(self):
        env = self.env("idle")
        Path(f"{env.labels_path}.screen").write_text("one\ntwo\nthree\n")
        proc = env.agent("read", "jerry", "--lines", "2")
        self.assertEqual((proc.returncode, proc.stdout), (0, "two\nthree\n"), proc.stderr)
        self.assertEqual(env.log("capture"), [["capture", "-s", "block:1", "-b", "block:1", "--trim", "--unwrap"]])
        self.assertEqual(env.agent("read", "skye").returncode, 1)


class SpawnTest(unittest.TestCase):
    def test_records_name_labels_block_and_starts_claude_with_prompt(self):
        env = AgentEnv(self, {"block:1": "jerry"}, state={"block:1": "jerry", "block:gone": "skye"})
        prompt = """Run /x in "my dir" with 'q' and $(touch pwned) `id` $HOME"""
        proc = env.agent("spawn", "--name", "reviewer", "--cwd", "/w/a", "--prompt", prompt)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout), {"name": "reviewer", "block_id": "block:new"})
        self.assertEqual(env.log("run"), [["run", "--cwd", "/w/a", "--label", "reviewer", "--focus=false",
                                           "--json", "--shell=none", "--", *SH, "claude", prompt]])
        self.assertEqual(env.state(), {"block:1": "jerry", "block:new": "reviewer"})
        self.assertEqual(json.loads(env.agent("get", "reviewer", "--json").stdout)["block_id"], "block:new")

    def test_later_assign_keeps_the_spawned_name(self):
        for name in ("reviewer", "skye"):
            env = AgentEnv(self, {"block:1": "jerry"})
            self.assertEqual(env.agent("spawn", "--name", name, "--cwd", "/w").returncode, 0)
            proc = env.run("whoami", block="block:new")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn(f"label: {name})", proc.stdout)
            self.assertEqual((env.labels()["block:new"], env.state()["block:new"]), (name, name))

    def test_session_focus_and_command(self):
        env = AgentEnv(self, {})
        proc = env.agent("spawn", "--name", "skye", "--cwd", "/w", "--session", "s2", "--focus",
                         "--", "opencode", "--model", "x")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(env.log("run"), [["run", "--cwd", "/w", "--label", "skye", "--focus=true", "--json",
                                           "--shell=none", "-s", "s2", "--", *SH, "opencode", "--model", "x"]])

    def test_wrapper_passes_prompt_literally_then_stays_in_the_shell(self):
        """Run the wrapper for real with sh: the prompt is one literal arg, then `exec sh -l -i` reads stdin."""
        prompt = """a "b" 'c' $(echo pwned) `echo x` $HOME ; exit 3"""
        with mock.patch.dict(os.environ, {"SHELL": "/bin/sh"}):
            argv = ra.shell_wrapped(["printf", "[%s]\\n", prompt])
        argv = [a for a in argv if a != "-i"]  # no tty here
        proc = subprocess.run(argv, input="echo after-exit $0\n", capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.stdout.splitlines(), [f"[{prompt}]", "after-exit /bin/sh"], proc.stderr)

    def test_rex_run_gets_the_longer_spawn_timeout(self):
        timeouts = {}

        def rex(*args, timeout):
            timeouts[args[0] if args[0] != "block" else args[1]] = timeout
            if args[0] == "ls":
                return {"sessions": [{"session_id": "s1"}]}
            if args[0] == "run":
                return {"block_ids": ["block:new"]}
            return {"blocks": []}

        env = AgentEnv(self, {})
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": env.env["XDG_STATE_HOME"]}), \
                mock.patch.object(an, "rex", side_effect=rex):
            self.assertEqual(ra.spawn("skye", "/w", ["claude"]), "block:new")
        self.assertEqual(timeouts, {"ls": an.CALL_TIMEOUT, "run": 15})

    def test_rejects_taken_or_invalid_name(self):
        for name in ("jerry", "held", "nova", "Bad Name", "-x"):
            env = AgentEnv(self, {"block:1": "jerry", "block:2": "shell", "block:3": ""},
                           state={"block:2": "held", "block:3": "nova"})
            proc = env.agent("spawn", "--name", name, "--cwd", "/w")
            self.assertEqual(proc.returncode, 2, name)
            self.assertEqual(env.log("run"), [], name)
            self.assertEqual(env.state(), {"block:2": "held", "block:3": "nova"}, name)


if __name__ == "__main__":
    unittest.main()
