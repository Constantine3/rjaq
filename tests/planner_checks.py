"""Exercise the planner entry point without running its ordinary comparisons."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import planner


def expected_invocations(program):
    # Keep the spellings and answers independent of the planner's case generator.
    supported = ("group_by(.call_id) | length", 'group_by(.["call_id"]) | length',
                 "group_by(.call_id) | length | .")
    unsupported = ("group_by(.call_id) | . | length", "(group_by(.call_id) | length) | .",
                   "group_by(. | .call_id) | length")
    for flags in (("-c",), ("--json-errors", "-ce")):
        for option, limit in (("--max-groups", "1"), ("--max-group-bytes", "1048576")):
            for query in supported + unsupported:
                argv = (program, *flags, "-s", option, limit, query)
                if query in unsupported:
                    status, category, code = 2, "usage", "unsupported_group_plan"
                    message = f"{option} requires -s and a streamable JSON group or distinct count"
                elif option == "--max-groups":
                    status, category, code = 5, "evaluation", "group_limit_exceeded"
                    message = "streaming group limit exceeded (--max-groups 1)"
                else:
                    yield argv, (0, b"2\n", b"")
                    continue
                if "--json-errors" in flags:
                    event = dict(kind="diagnostic", file="<stdin>", category=category, message=message,
                                 status=status, code=code)
                    error = json.dumps(event, separators=(",", ":"))
                else:
                    error = f"Error: {message}"
                yield argv, (status, b"", (error + "\n").encode())


class PlannerChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.program = str(Path(temp.name) / "selected CLI")
        self.argv = ["planner.py", self.program, "--output", str(Path(temp.name) / "replay")]
        self.expected = dict(expected_invocations(self.program))
        self.calls = []

    def exercise(self, wrong=None):
        def invoke(argv, *, input, **kwargs):
            key = tuple(argv)
            self.assertIn(key, self.expected)
            self.assertEqual(input, b'{"call_id":0}\n{"call_id":1}\n')
            self.calls.append(key)
            status, out, err = self.expected[key]
            return subprocess.CompletedProcess(argv, status, out, b"wrong\n" if key == wrong else err)

        with patch.object(sys, "argv", self.argv), patch.object(planner, "cases", return_value=()), \
                patch.object(subprocess, "run", side_effect=invoke), contextlib.redirect_stdout(io.StringIO()):
            planner.main()

    def test_direct_inventory(self):
        self.exercise()
        self.assertEqual(len(self.expected), 24)
        self.assertCountEqual(self.calls, self.expected)

    def test_wrong_direct_diagnostic_fails(self):
        wrong = (self.program, "--json-errors", "-ce", "-s", "--max-groups", "1",
                 "group_by(.call_id) | length")
        with self.assertRaises(AssertionError):
            self.exercise(wrong)
        self.assertIn(wrong, self.calls)


if __name__ == "__main__":
    unittest.main()
