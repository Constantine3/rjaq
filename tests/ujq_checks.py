"""Corrupt one part of the comparison at a time, without invoking any CLI."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ujq_replay as replay


class Comparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pins, cls.rows = replay.check()

    def test_control_inventory(self):
        with patch.object(replay.subprocess, "run", side_effect=AssertionError("unexpected command")):
            pins, rows = replay.check()
        self.assertEqual((len(rows), len(replay.EXTRA)), (38, 12))
        self.assertEqual(sum(all(v == row["results"]["stable"] for v in row["results"].values())
                             for row in rows), 28)
        self.assertNotEqual(pins["corpus"]["revision"], pins["reference"]["parser_revision"])
        self.assertEqual(len({item["sha256"] for item in pins["cli"].values()}), 5)
        self.assertEqual(list(replay.manual_values("1 3 2 3")), ["1", "3", "2", "3"])
        self.assertEqual(list(replay.manual_values("[1, 2][3]")), ["[1,2]", "[3]"])
        self.assertEqual(list(replay.manual_values("")), [])

    def test_optional_and_try_share_a_parser_tree(self):
        self.assertEqual(len({r["filter"] for r in self.rows}), 38)
        groups = {}
        for row in self.rows:
            groups.setdefault(row["ast_sha256"], []).append(row["case"])
        self.assertEqual([ids for ids in groups.values() if len(ids) > 1], [[80, 81]])

    def test_lost_or_substituted_files(self):
        for name in replay.TOOLS, replay.RAW:
            for replacement in (None, b"", Path(name).read_bytes() + b" "):
                with self.subTest(name=name, missing=replacement is None), tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / Path(name).name
                    if replacement is not None:
                        path.write_bytes(replacement)
                    attr = "TOOLS" if name == replay.TOOLS else "RAW"
                    with patch.object(replay, attr, str(path)), self.assertRaises(ValueError):
                        replay.check()
        with self.assertRaisesRegex(ValueError, "manual.tests"):
            list(replay.programs(b"wrong corpus", self.pins["corpus"]))

    def test_pins_distinguish_rebuilds_from_substituted_controls(self):
        original = {name: self.pins["cli"][name]["sha256"] for name in replay.CLI}
        original.update({name: self.pins["reference"][name + "_sha256"] for name in ("parse", "ujq")})
        replay.verify_builds(self.pins, original, False)
        for name in original:
            altered = {**original, name: "0" * 64}
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, f"wrong {name}"):
                replay.verify_builds(self.pins, altered, False)
            if name in replay.CLI:
                with self.assertRaisesRegex(ValueError, f"wrong {name}"):
                    replay.verify_builds(self.pins, altered, True)
            else:
                with patch.object(replay.sys, "stderr") as log:
                    replay.verify_builds(self.pins, altered, True)
                    self.assertIn(altered[name], str(log.write.call_args_list))

    def test_omission_order_and_rules(self):
        for altered in (self.rows[:-1], self.rows[1:] + self.rows[:1], self.rows[:-1] + self.rows[:1]):
            with self.assertRaisesRegex(ValueError, "missing, duplicate or reordered"):
                replay.validate(altered)
        for field, value, error in [
            ("rules", ["eval.identity"], "rule map"),
            ("ast_sha256", "", "parser evidence"),
            ("results", {}, "unexpected tool"),
        ]:
            rows = deepcopy(self.rows)
            rows[0][field] = value
            with self.assertRaisesRegex(ValueError, error):
                replay.validate(rows)
        modified = Path(replay.RAW).read_bytes().replace(b"[empty]", b"[false]", 1)
        with patch.object(replay, "regular", side_effect=lambda p: modified if p == replay.RAW else Path(p).read_bytes()):
            with self.assertRaisesRegex(ValueError, "reviewed ujq rows"):
                replay.check()

    def test_known_differences_cannot_be_replaced_with_agreement(self):
        for key, tool in [(41, "ujq"), (42, "jq"), (45, "ujq"), (51, "ujq"), ("protected", "jq"),
                          ("division", "ujq"), ("prefix", "ujq"), ("order", "jq")]:
            rows = deepcopy(self.rows)
            row = next(r for r in rows if r["case"] == key)
            row["results"][tool] = row["results"]["stable"]
            with self.subTest(case=key), self.assertRaisesRegex(ValueError, f"{tool} mismatch"):
                replay.validate(rows)

    def test_exact_bytes_and_status(self):
        for key, tool, wrong in [
            (84, "main", [0, "1\n2\n3\n3\n", ""]),
            (83, "stable", [0, "null\n", ""]),
            ("truth", "development", [0, "0\n\"\"\ntrue\n", ""]),
            ("conditional", "jaq", [0, "10\n", 'Error: "E"\n']),
            ("fault", "ujq", [True, *replay.expected("fault", "ujq")[1:]]),
            ("prefix", "jq", [5, "", replay.expected("prefix", "jq")[2]]),
        ]:
            rows = deepcopy(self.rows)
            row = next(r for r in rows if r["case"] == key)
            row["results"][tool] = wrong
            with self.subTest(case=key), self.assertRaisesRegex(ValueError, f"{tool} mismatch"):
                replay.validate(rows)


if __name__ == "__main__":
    unittest.main()
