"""Offline regression tests for upstream case log parsing in tests/upstream/run.py."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

UPSTREAM_DIR = Path(__file__).resolve().parent
if str(UPSTREAM_DIR) not in sys.path:
    sys.path.insert(0, str(UPSTREAM_DIR))

if "resource" not in sys.modules:
    try:
        import resource  # noqa: F401
    except ImportError:
        stub = types.ModuleType("resource")
        stub.RLIMIT_CORE = 0
        stub.RLIMIT_FSIZE = 1
        stub.setrlimit = lambda *args, **kwargs: None
        sys.modules["resource"] = stub

import run as upstream_run  # noqa: E402


class UpstreamCaseLogTests(unittest.TestCase):
    def test_jq_control_checks_original_program_and_all_three_channels(self):
        oracle = upstream_run.oracles
        key = oracle.MANUAL, 347
        control = oracle.controls()[key]
        _, query, data, (status, stdout, stderr) = control
        row = dict(passed=False, filter=query, input=data[:-1], exit=status, stdout=stdout, stderr=stderr)
        good = row.copy()
        oracle.check(good, *key, control)
        self.assertEqual((good["passed"], good["jaq_match"], good["oracle"]), (True, False, "jq"))
        for change in [dict(exit=0), dict(stdout="0\\n"), dict(stderr=""), dict(passed=True)]:
            bad = dict(row, **change)
            oracle.check(bad, *key, control)
            self.assertFalse(bad["passed"])
        for field in ("input", "filter"):
            with self.assertRaises(ValueError):
                oracle.check(dict(row, **{field: "42"}), *key, control)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            oracle.replay(None, [dict(good, suite=key[0], case=key[1])])

    def test_adjacent_manual_literals_retain_each_expected_value_in_order(self):
        adapt = upstream_run.oracles.separate_literals
        for op, values in [("or", ["true", "true", "false"]), ("and", ["true", "false", "false"])]:
            query = f"(true, false) {op} (true, false)"
            row = dict(filter=query, input="null", expected=values)
            header = (query + "\nnull\n").encode()
            block = header + "".join(values).encode()
            separate = header + "\n".join(values).encode()
            self.assertEqual(adapt(block, row), separate)
            self.assertEqual(adapt(separate, row), separate)
            self.assertEqual(adapt(block, dict(row, expected=values[::-1])), block)
            for changed in ({"filter": "."}, {"input": "0"}):
                with self.assertRaisesRegex(ValueError, "filter or input"):
                    adapt(block, dict(row, **changed))
        self.assertEqual(adapt(b".\n0\n12", dict(expected=["1", "2"])), b".\n0\n12")

    def test_shell_extensions_cannot_mask_changes(self):
        oracle = upstream_run.oracles
        key = oracle.SHELL, 65
        control = oracle.controls()[key]
        source, cmd, _, (_, output, _) = control
        self.assertEqual(source, "extension")
        for observed, ok in [(output, True), (output + "1\\n", False)]:
            row = dict(passed=False, command=cmd, exit=0, output=observed)
            oracle.check(row, *key, control)
            self.assertEqual(row["passed"], ok)

    def _run_with_standin(self, listed_names, log_payload, returncode=0):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            suite_dir = work / "jaq-core"
            suite_dir.mkdir()
            name = Path("jaq-core/tests/smoke.rs")

            def fake_check_output(cmd, cwd=None):
                self.assertEqual(cmd[1:], ["--list"])
                return "".join(f"{t}: test\n" for t in listed_names).encode()

            def fake_run(cmd, cwd=None, env=None, preexec_fn=None, stdout=None, text=True):
                log_path = Path(env["RJAQ_LOG"])
                log_path.write_bytes(log_payload.encode() if isinstance(log_payload, str) else log_payload)
                return subprocess.CompletedProcess(cmd, returncode, stdout="stand-in output\n")

            with mock.patch.object(upstream_run.subprocess, "check_output", side_effect=fake_check_output), \
                 mock.patch.object(upstream_run.subprocess, "run", side_effect=fake_run):
                return upstream_run.run_suite(work, Path("rjaq"), 10, name, "/fake/suite")

    def test_preserves_literal_unicode_line_separators(self):
        separators = ("\u0085", "\u2028", "\u2029")
        expected = [
            {"test": f"sep_{idx}", "input": f"a{ch}b", "passed": True}
            for idx, ch in enumerate(separators)
        ]
        payload = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in expected)
        rows = self._run_with_standin([r["test"] for r in expected], payload)
        self.assertEqual(rows, expected)
        for row, ch in zip(rows, separators):
            self.assertIn(ch, row["input"])

    def test_handles_escaped_separators_normal_and_multiple_records(self):
        expected = [
            {"test": "normal", "input": "a b", "passed": True},
            {"test": "escaped", "input": "a\u0085\u2028\u2029b", "passed": True},
        ]
        payload = (
            json.dumps(expected[0], ensure_ascii=True)
            + "\n"
            + json.dumps(expected[1], ensure_ascii=True)
            + "\n"
        )
        rows = self._run_with_standin(["normal", "escaped"], payload)
        self.assertEqual(rows, expected)

    def test_raw_test_names(self):
        for value in (None, False, 0, 1.25, [], {}, "", " \t\u3000"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, r"smoke\.rs line 1: test"):
                self._run_with_standin(["ok"], json.dumps({"test": value, "passed": True}))
        with self.assertRaisesRegex(ValueError, r"smoke\.rs line 1: test"):
            self._run_with_standin(["ok"], '{"passed":true}')

        name = " 雪\u0085\u2028\u2029 "
        row = {"test": name, "passed": True}
        payload = json.dumps(row, ensure_ascii=False)
        self.assertEqual(self._run_with_standin([name], payload + "\r\n\t" + payload), [row, row])
        with self.assertRaises(RuntimeError):
            self._run_with_standin([name.strip()], payload)

    def test_invalid_listing(self):
        for listed in ([], [""], ["\t\u3000"], ["ok", "ok"]):
            with self.subTest(listed=listed), self.assertRaisesRegex(ValueError, r"smoke\.rs --list"):
                self._run_with_standin(listed, '{"test":"ok","passed":true}')

    def test_listing_lines(self):
        suite = Path("jaq-core/tests/manual.rs")
        self.assertEqual(upstream_run.listed_tests(b"examples: test\r\n\r\n1 test, 0 benchmarks\r\n", suite),
                         {"examples"})
        for row in (b"\xff: test", b"wrong", b"2 tests, 0 benchmarks", b"examples: test"):
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, r"manual\.rs --list line 2"):
                upstream_run.listed_tests(b"examples: test\n" + row, suite)

    def test_first_invalid_physical_line(self):
        first = b'{"test":"x","passed":false,"passed":true}'
        bad_utf8 = b'{"test":"x","passed":true,"info":"\xff"}'
        with self.assertRaisesRegex(RuntimeError, r"smoke\.rs line 1: test not in libtest inventory"):
            self._run_with_standin(["other"], b'{"test":"x","passed":true}\n' + bad_utf8)
        for size in (0, 8191):
            for row, error in [(first, "line 1: .*duplicate field"),
                               (b'{"test":"x","passed":true}', "line 2: .*UTF-8")]:
                with self.subTest(size=size, error=error), self.assertRaisesRegex(
                        ValueError, rf"smoke\.rs {error}"):
                    self._run_with_standin(["x"], row.ljust(size) + b"\n" + bad_utf8)

    def test_finite_numbers_in_failure_details(self):
        payload = ('{"test":"ok","passed":false,"error":'
                   '[1.25e2,-1.7976931348623157e308,{"message":"1e999","flag":true}]}')
        row, = self._run_with_standin(["ok"], payload)
        self.assertEqual(row["error"], [125.0, -sys.float_info.max, {"message": "1e999", "flag": True}])
        for token in ("1e999", "-1e999", "1.7976931348623159e308", "-1.7976931348623159e308"):
            with self.subTest(token=token), self.assertRaisesRegex(
                    ValueError, r"smoke\.rs line 2: .*non-finite"):
                self._run_with_standin(["ok"], payload + "\n" + payload.replace("true", token))

    def test_rejects_malformed_json_row(self):
        payload = '{"test": "ok", "passed": true}\nnot-valid-json\n'
        with self.assertRaisesRegex(ValueError, r"^jaq-core/tests/smoke\.rs line 2: invalid case JSON:"):
            self._run_with_standin(["ok"], payload)

    def test_rejects_missing_or_unexpected_test_names(self):
        payload = json.dumps({"test": "t1", "passed": True}) + "\n"
        with self.assertRaises(RuntimeError):
            self._run_with_standin(["t1", "t2"], payload)
        with self.assertRaises(RuntimeError):
            self._run_with_standin(["other"], payload)

    def test_fails_on_nonzero_test_process_exit(self):
        payload = json.dumps({"test": "t1", "passed": False}) + "\n"
        with self.assertRaises(subprocess.CalledProcessError):
            self._run_with_standin(["t1"], payload, returncode=1)


if __name__ == "__main__":
    unittest.main()
