import json
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import agent_names as an


def session_blocks(labels, session):
    """Two fake sessions: blocks alternate between them in id order."""
    return {b: labels[b] for i, b in enumerate(sorted(labels)) if i % 2 == (session == "s2")}


class NamesFileTest(unittest.TestCase):
    def test_names_are_valid_and_unique(self):
        entries = json.loads(an.NAMES_PATH.read_text())
        self.assertGreaterEqual(len(entries), 24)
        lowered = [e["name"].lower() for e in entries]
        self.assertEqual(len(lowered), len(set(lowered)))
        for e in entries:
            self.assertRegex(e["name"].lower(), an.NAME_RE)
            self.assertNotIn("-", e["name"])  # `-` is reserved for the exhaustion suffix
            self.assertTrue(e["flair"].strip())


class PickNameTest(unittest.TestCase):
    names = {"jerry": {}, "skye": {}, "rex": {}}

    def test_never_returns_in_use_name(self):
        for seed in range(200):
            rng = random.Random(seed)
            in_use = set(rng.sample(sorted(self.names), 2))
            self.assertNotIn(an.pick_name(self.names, in_use, rng), in_use)

    def test_exhaustion_adds_suffix(self):
        in_use = {"jerry", "skye", "rex"}
        name = an.pick_name(self.names, in_use, random.Random(1))
        self.assertIn(name, {"jerry-2", "skye-2", "rex-2"})
        self.assertRegex(name, an.NAME_RE)

    def test_exhaustion_skips_taken_suffixes(self):
        in_use = {"jerry", "skye", "rex", "jerry-2", "skye-2", "rex-2"}
        self.assertTrue(an.pick_name(self.names, in_use).endswith("-3"))

    def test_display_for_suffix(self):
        names = {"jerry": {"name": "Jerry", "flair": "gloomy"}}
        self.assertEqual(an.display_for("jerry", names), ("Jerry", "gloomy"))
        self.assertEqual(an.display_for("jerry-2", names), ("Jerry-2", "gloomy"))
        self.assertEqual(an.display_for("custom", names), ("custom", ""))

    def test_is_name(self):
        for label in ("jerry", "jerry-2", "skye-13"):
            self.assertTrue(an.is_name(label, self.names), label)
        for label in ("shell", "claude", "jerry-x", "jerry-", None, ""):
            self.assertFalse(an.is_name(label, self.names), label)


class StateTest(unittest.TestCase):
    def test_prune_drops_dead_blocks(self):
        state = {"block:1": "jerry", "block:2": "skye"}
        self.assertEqual(an.prune(state, {"block:1", "block:9"}), {"block:1": "jerry"})

    def test_in_use_includes_named_labels_and_other_reservations(self):
        names = {"jerry": {}, "skye": {}, "rex": {}}
        labels = {"a": "jerry", "b": "shell", "d": "claude"}
        state = {"b": "skye", "c": "rex"}
        self.assertEqual(an.in_use_names(labels, state, names, exclude_block="b"), {"jerry", "rex"})

    def test_atomic_write_roundtrip_leaves_no_temp_files(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sub" / "assignments.json"
            an.save_state(path, {"block:1": "jerry"})
            an.save_state(path, {"block:1": "skye"})
            self.assertEqual(an.load_state(path), {"block:1": "skye"})
            self.assertEqual(os.listdir(path.parent), ["assignments.json"])

    def test_atomic_write_keeps_old_file_on_failure(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "assignments.json"
            an.save_state(path, {"block:1": "jerry"})
            with self.assertRaises(TypeError):
                an.save_state(path, {"block:1": object()})
            self.assertEqual(an.load_state(path), {"block:1": "jerry"})
            self.assertEqual(os.listdir(d), ["assignments.json"])

    def test_missing_state_is_empty(self):
        self.assertEqual(an.load_state("/nonexistent/assignments.json"), {})


class AssignTest(unittest.TestCase):
    """assign() against a mocked rex(): labels are the Rex side, state is ours."""
    names = {"jerry": {"name": "Jerry", "flair": "f"}, "skye": {"name": "Skye", "flair": "g"}}

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        env = mock.patch.dict(os.environ, {"XDG_STATE_HOME": d.name})
        env.start()
        self.addCleanup(env.stop)
        self.path = an.state_path()

    def assign(self, labels, block="a", **kw):
        return self.call(an.assign, labels, block, self.names, **kw)

    def release(self, labels, block="a"):
        return self.call(an.release, labels, block, self.names)

    def call(self, fn, labels, *args, **kw):
        renames = []

        def rex(*args, **_):
            if args[0] == "ls":
                return {"sessions": [{"session_id": "s1"}, {"session_id": "s2"}]}
            if args[:2] == ("block", "ls"):
                blocks = session_blocks(labels, args[3]).items()
                return {"blocks": [{"block_id": b, "label": l} for b, l in blocks]}
            if args[:2] == ("block", "rename"):
                renames.append(args[2:])
                labels[args[2]] = args[3]
                return {}
            raise AssertionError(args)

        with mock.patch.object(an, "rex", side_effect=rex):
            result = fn(*args, **kw)
        return result, renames

    def test_sticky_name_is_restored(self):
        an.save_state(self.path, {"a": "skye"})
        self.assertEqual(self.assign({"a": "claude"}), ("skye", [("a", "skye")]))

    def test_released_block_gets_its_name_back(self):
        an.save_state(self.path, {"a": "skye", "b": "custom"})
        self.assertEqual(self.assign({"a": "", "b": "jerry"}), ("skye", [("a", "skye")]))
        self.assertEqual(self.assign({"a": "jerry", "b": ""}, block="b"), ("custom", [("b", "custom")]))

    def test_sticky_name_taken_gets_another(self):
        an.save_state(self.path, {"a": "skye"})
        name, _ = self.assign({"a": "claude", "b": "skye"})
        self.assertEqual(name, "jerry")
        self.assertEqual(an.load_state(self.path), {"a": "jerry"})

    def test_named_block_is_not_renamed(self):
        self.assertEqual(self.assign({"a": "jerry"}), ("jerry", []))
        self.assertEqual(an.load_state(self.path), {"a": "jerry"})

    def test_reroll_changes_the_name(self):
        an.save_state(self.path, {"a": "jerry"})
        self.assertEqual(self.assign({"a": "jerry"}, reroll=True), ("skye", [("a", "skye")]))

    def test_closed_blocks_are_pruned_and_free_their_name(self):
        an.save_state(self.path, {"gone": "skye", "other": "jerry"})
        name, _ = self.assign({"a": "shell", "other": "jerry"})
        self.assertEqual(name, "skye")
        self.assertEqual(an.load_state(self.path), {"a": "skye", "other": "jerry"})

    def test_unknown_block_fails(self):
        with self.assertRaises(an.RexError):
            self.assign({"b": "shell"})

    def test_release_clears_the_label_and_keeps_the_sticky_name(self):
        an.save_state(self.path, {"a": "jerry"})
        self.assertEqual(self.release({"a": "jerry"}), ("jerry", [("a", "")]))
        self.assertEqual(an.load_state(self.path), {"a": "jerry"})
        self.assertEqual(self.assign({"a": "Block 1"}), ("jerry", [("a", "jerry")]))

    def test_release_leaves_other_labels_alone(self):
        self.assertEqual(self.release({"a": "build"}), (None, []))


if __name__ == "__main__":
    unittest.main()
