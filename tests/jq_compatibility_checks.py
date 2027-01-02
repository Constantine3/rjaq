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
        self.assertEqual(cases[jq_source.LARGE_REPEAT][2:], ("", [0, "", ""]))
        self.assertEqual(cases[jq_source.REPEAT_INPUT][2:], ('"abc"\n', [0, '"Repeat string result too long"\n', ""]))

    def test_queue_examples_must_target_jq(self):
        cases, _ = replay.load()
        # Do not use the old acceptance criteria as the oracle for these issues.
        for key, expected in (("848/bound-target", "9\n"), ("855/one", "17\n"),
                              ("855/delete", "null\n"), ("855/step", "2\n"),
                              ("856/label", "2\n"), ("856/try", "2\n"),
                              ("857/mixed", '{"a":false,"b":1,"c":0}\n')):
            self.assertEqual(cases[f"probe.issue/{key}"][3], [0, expected, ""])
        for key in ("839/wrap", "839/children", "859/reduce", "859/foreach"):
            code, out, err = cases[f"probe.issue/{key}"][3]
            self.assertEqual((code, out), (5, ""))
            self.assertTrue(err)

    def test_single_records_and_distinct_termination_conditions(self):
        cases, _ = replay.load()
        for k in ("jq.comma/7", "jq.comma/8", "jq.pipe/7", "jq.pipe/8"):
            first, second = (cases[f"probe.record/{k}/{part}"] for part in ("first", "second"))
            joined = cases[k]
            self.assertEqual(first[:2], joined[:2])
            self.assertEqual(second[:2], joined[:2])
            self.assertEqual(first[2] + second[2], joined[2])
            self.assertEqual(first[3][1] + second[3][1], joined[3][1])
        for key, result in (("eval-ok/-c", [0, "1\n3\n"]), ("eval-false/-ec", [1, "1\nfalse\n"]),
                            ("parse/-c", [5, "1\n"]), ("halt-7/-c", [7, "1\n"])):
            self.assertEqual(cases[f"probe.record/controls/{key}"][3][:2], result)

    def test_when_a_product_actually_attempts_a_read(self):
        cases, _ = replay.load()

        def result(key):
            return cases[f"probe.effect/{key}"][3]

        self.assertEqual(result("minus"), [0, "1\n3\n", ""])
        self.assertEqual(result("minus"), result("minus-right"))
        self.assertNotEqual(result("minus"), result("minus-left"))
        self.assertEqual(result("bad-left"), [0, "42\n", ""])
        self.assertEqual(result("bad-right")[:2], [5, ""])
        for key in ("outer-left", "object-right"):
            self.assertEqual(result(key)[:2], [5, "42\n"])
        for key in ("outer-right", "object-left", "index"):
            self.assertEqual(result(key)[:2], [5, ""])
        self.assertEqual(result("duplicates-builtin"), [0, "2\n", ""])
        self.assertEqual(result("duplicates-if"), result("duplicates-builtin"))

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
            jq_source.verify(self.root, None, {}, replay.DATA, {})
        (self.root / "modules.json").write_text(json.dumps({"../outside": "bad"}))
        with self.assertRaisesRegex(ValueError, "Invalid module"):
            replay.modules(self.root, self.root)

    def test_audit_is_distinct_from_the_candidate_gate(self):
        audit = json.loads((replay.DATA / "audit.json").read_text())
        cases, _ = replay.load()
        for group in replay.STUDIES:
            self.assertLessEqual(set(audit[group]), {k for k in cases if replay.family(k) == group})
        self.assertEqual(audit["settings"], replay.ENV)
        self.assertEqual(audit["large_output"]["case"], replay.LARGE_REPEAT)
        self.assertEqual(cases[jq_source.REPEAT_INPUT][2:], (audit["large_output"]["stdin"], audit["large_output"]["jq"]))
        self.assertEqual(audit["large_output"]["rjaq"][1]["size"], 3_000_000_003)
        with self.assertRaisesRegex(ValueError, "archived rjaq"):
            replay.replay_audit(cases, self.root, Path(__file__), None, self.root)

    def test_jq_source_line_numbers_and_negative_inputs(self):
        path = self.root / "example.test"
        path.write_text('# test\n"\u2028"\nnull\n"value"\n\n%%FAIL IGNORE MSG\n[\nmessage\n\n%%FAIL\n@\n')
        self.assertEqual(list(jq_source.programs(path)), [
            (2, '"\u2028"', "null\n", False), (7, "[", "", True), (11, "@", "", True)])

    def test_diagnostic_header_migration_only_keeps_identical_detail(self):
        cases, gaps, modules = delta.JQ_INPUTS

        def tree(name, message):
            return {cases: b"unchanged\n", gaps: json.dumps([name, "stderr", message]).encode(), modules: b"{}"}

        name = "base64.test:26"
        old = tree(name, "Error: invalid base64 length\n")
        new = tree(name, "jq: error (at <stdin>:1): invalid base64 length\n")
        delta.retain_jq(old, new)
        for before, after in ((new, old), (old, tree(name, "jq: error (at <stdin>:1): changed\n")),
                              (old, tree(name, "jq: error (at <stdin>:2): invalid base64 length\n")),
                              (tree("other", "Error: bad\n"), tree("other", "jq: error (at <stdin>:1): bad\n"))):
            with self.assertRaisesRegex(ValueError, "New or changed"):
                delta.retain_jq(before, after)

    def test_large_repeat_always_runs_alongside_the_frozen_empty_input(self):
        data = self.root / "jq"
        shutil.copytree(replay.DATA, data)
        path = data / "cases.jsonl"
        original = path.read_text()
        for value in ('""', '"abc"', '"ab"'):
            rows = [json.loads(line) for line in original.splitlines()]
            case = next(row for row in rows if row[0] == jq_source.REPEAT_INPUT)
            if value == '"abc"':
                case[4][1] = ""
            else:
                case[3] = value + "\n"
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            with self.assertRaisesRegex(ValueError, "large repetition"):
                replay.load(data)

    def test_large_repeat_has_an_address_space_limit_in_the_child_only(self):
        path = self.root / "limits"
        path.write_text("#!/usr/bin/python3\nimport resource\n"
                        "print(resource.getrlimit(resource.RLIMIT_AS)[0])\n"
                        "print(resource.getrlimit(resource.RLIMIT_CORE)[0])\n")
        path.chmod(0o755)
        resource = replay.resource
        before = resource.getrlimit(resource.RLIMIT_AS)
        case = replay.load()[0][jq_source.REPEAT_INPUT]
        observed = replay.observe(path, jq_source.REPEAT_INPUT, case, self.root)
        soft = before[0]
        cap = 384 << 20
        self.assertEqual(observed, [0, f"{cap if soft == resource.RLIM_INFINITY else min(soft, cap)}\n0\n", ""])
        self.assertEqual(resource.getrlimit(resource.RLIMIT_AS), before)

    def test_fixed_break_is_bound_to_the_original_product(self):
        cases, gaps, modules = delta.JQ_INPUTS
        old = {cases: delta.BREAK_CASE, gaps: b"\n".join(delta.OLD_PRODUCT), modules: b"{}"}
        new = {**old, gaps: b"\n".join(delta.UPSTREAM_BREAK)}
        delta.retain_jq(old, new)
        for before, after in [
            ({**old, cases: b""}, {**new, cases: b""}),
            ({**old, gaps: b""}, new),
            (old, {**new, gaps: new[gaps].replace(b"4]", b"5]")}),
            (old, {**new, gaps: new[gaps] + b"\n" + old[gaps]}),
            (old, {**new, gaps: new[gaps].splitlines()[0]}),
        ]:
            with self.assertRaisesRegex(ValueError, "New or changed"):
                delta.retain_jq(before, after)

    def test_only_the_reviewed_input_location_can_replace_the_old_diagnostic(self):
        cases, gaps, modules = delta.JQ_INPUTS
        def snapshot(error):
            row = ["probe.effect/index", "stderr", error + "\n"]
            return {cases: b"unchanged\n", gaps: json.dumps(row).encode(), modules: b"{}"}
        old = snapshot("Error: input starting at line 1: expected JSON value at byte 3")
        message = "jq: error (at <stdin>:1): Expected another array element at line 1, column 4"
        new = snapshot(message)
        delta.retain_jq(old, new)
        for before, after in [(old, snapshot(message.replace("column 4", "column 3"))),
                              (new, old), ({**old, gaps: b""}, new)]:
            with self.assertRaisesRegex(ValueError, "jq difference"):
                delta.retain_jq(before, after)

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
