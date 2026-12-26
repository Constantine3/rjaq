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
    def _run_with_standin(self, listed_names, log_payload, returncode=0):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            suite_dir = work / "jaq-core"
            suite_dir.mkdir()
            name = Path("jaq-core/tests/smoke.rs")

            def fake_check_output(cmd, cwd=None, text=True):
                self.assertEqual(cmd[1:], ["--list"])
                return "".join(f"{t}: test\n" for t in listed_names)

            def fake_run(cmd, cwd=None, env=None, preexec_fn=None, stdout=None, text=True):
                log_path = Path(env["RJAQ_LOG"])
                log_path.write_text(log_payload, encoding="utf-8", newline="\n")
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
