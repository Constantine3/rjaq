"""Offline checks of the jq oracle, gap retention and common CLI projection."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

import jq_compatibility as replay
import jq_source

sys.path.insert(0, str(replay.PINS.parent))
import contract_delta as delta


class Compatibility(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_model_outputs_never_supply_jq_expectations(self):
        cases, gaps = replay.load()
        for key, expected in (("jq.reduce/5", "-3\n"), ("jq.update/1", "[30,40]\n"),
                              ("jq.catch/5", "1\n9\n3\n"),
                              ("probe.product/original", "[11,12,21,22]\n"),
                              ("probe.select/if/read", "2\n"),
                              ("probe.select/builtin/read", "2\n")):
            self.assertEqual(cases[key][3], [0, expected, ""])
        for kind in ("builtin", "if"):
            self.assertEqual(cases[f"probe.select/{kind}/halt-eof"][3][:2], [5, "42\n"])
        self.assertNotIn("probe.select/builtin/read", gaps)
        self.assertEqual(cases[replay.COMPILE_ONLY][2], "")

    def test_changed_or_missing_cases(self):
        data = self.root / "jq"
        shutil.copytree(replay.DATA, data)
        for key, error in (("cases", "Duplicate case"), ("gaps", "Duplicate gap")):
            path = data / f"{key}.jsonl"
            original = path.read_text()
            path.write_text(original + original.splitlines()[0] + "\n")
            with self.assertRaisesRegex(ValueError, error):
                replay.load(data)
            path.write_text(original)
        path = data / "cases.jsonl"
        path.write_text(path.read_text().replace('"jq.pipe/1"', '"lost"'))
        with self.assertRaisesRegex(ValueError, "Missing replay jq.pipe/1"):
            replay.load(data)

    def test_exact_channels_and_strict_mode(self):
        cases = {"probe.example": ("-c", ".", "1\n", [0, "1\n", ""])}
        known = {"probe.example": {"stderr": "old\n"}}

        def check(actual, strict=False, jq=None):
            with patch.object(replay, "observe", return_value=actual), redirect_stdout(StringIO()):
                replay.compare(cases, known, self.root, "rjaq", jq, strict)

        check([0, "1\n", "old\n"])
        for result in ([1, "1\n", "old\n"], [0, "2\n", "old\n"],
                       [0, "1\n", "new\n"], [0, "1\n", ""]):
            with self.assertRaisesRegex(ValueError, "probe.example"):
                check(result)
        with self.assertRaisesRegex(ValueError, "probe.example"):
            check([0, "1\n", "old\n"], strict=True)
        with self.assertRaisesRegex(ValueError, "pinned jq changed"):
            check([0, "1\n", "old\n"], jq="jq")

    def test_reference_identity_and_modules(self):
        other = self.root / "other"
        other.write_bytes(b"not jq")
        with patch.object(sys, "argv", ["replay", str(__file__), "--jq", str(other)]):
            with self.assertRaisesRegex(ValueError, "official jq"):
                replay.main()
        with self.assertRaisesRegex(ValueError, "source fixtures"):
            jq_source.verify(self.root, None, {}, replay.DATA, {}, replay.COMPILE_ONLY)
        (self.root / "modules.json").write_text(json.dumps({"../outside": "bad"}))
        with self.assertRaisesRegex(ValueError, "Invalid module"):
            replay.modules(self.root, self.root)

    def test_audit_is_distinct_from_the_candidate_gate(self):
        audit = json.loads((replay.DATA / "audit.json").read_text())
        cases, _ = replay.load()
        self.assertLessEqual(set(audit["model"]), {k for k in cases if replay.family(k) == "model"})
        self.assertEqual(audit["settings"], replay.ENV)
        self.assertEqual(audit["large_output"]["case"], replay.COMPILE_ONLY)
        self.assertEqual(audit["large_output"]["rjaq"][1]["size"], 3_000_000_003)
        with self.assertRaisesRegex(ValueError, "archived rjaq"):
            replay.replay_audit(cases, self.root, Path(__file__), None, self.root)

    def test_jq_source_line_numbers_and_negative_inputs(self):
        path = self.root / "example.test"
        path.write_text('# test\n"\u2028"\nnull\n"value"\n\n%%FAIL IGNORE MSG\n[\nmessage\n\n%%FAIL\n@\n')
        self.assertEqual(list(jq_source.programs(path)), [
            (2, '"\u2028"', "null\n", False), (7, "[", "", True), (11, "@", "", True)])

    def test_committed_cases_can_only_grow_and_gaps_can_only_shrink(self):
        cases, gaps, modules = delta.JQ_INPUTS
        old = {cases: b"one\ntwo\n", gaps: b"first\nsecond\n", modules: b"{}"}
        delta.retain_jq({}, old)
        delta.retain_jq(old, {**old, cases: old[cases] + b"three\n", gaps: b"second\n"})
        for after in ({}, {cases: b""}, {**old, cases: b"one\nthree\n"},
                      {**old, gaps: b"third\n"}, {**old, modules: b"other"}):
            with self.assertRaisesRegex(ValueError, "jq"):
                delta.retain_jq(old, after)


if __name__ == "__main__":
    unittest.main()
