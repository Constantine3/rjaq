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


INPUT = b'{"call_id":0}\n{"call_id":1}\n'


def expected_invocations(program):
    # Keep the spellings and answers independent of the planner's case generator.
    supported = {"count": "group_by(.call_id) | length", "quoted": 'group_by(.["call_id"]) | length',
                 "trailing-identity": "group_by(.call_id) | length | ."}
    unsupported = {"identity": "group_by(.call_id) | . | length", "tail": "(group_by(.call_id) | length) | .",
                   "key-identity": "group_by(. | .call_id) | length"}
    for mode, flags in (("compact", ("-c",)), ("json", ("--json-errors", "-ce"))):
        for option, limit in (("--max-groups", "1"), ("--max-group-bytes", "1048576")):
            for variant, query in {**supported, **unsupported}.items():
                argv = (program, *flags, "-s", option, limit, query)
                name = f"group.{variant}.{option[2:]}.{mode}"
                if variant in unsupported:
                    status, category, code = 2, "usage", "unsupported_group_plan"
                    message = f"{option} requires -s and a streamable JSON group or distinct count"
                elif option == "--max-groups":
                    status, category, code = 5, "evaluation", "group_limit_exceeded"
                    message = "streaming group limit exceeded (--max-groups 1)"
                else:
                    yield argv, name, (0, b"2\n", b"")
                    continue
                if "--json-errors" in flags:
                    event = dict(kind="diagnostic", file="<stdin>", category=category, message=message,
                                 status=status, code=code)
                    error = json.dumps(event, separators=(",", ":"))
                else:
                    error = f"Error: {message}"
                yield argv, name, (status, b"", (error + "\n").encode())


class PlannerChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.program = str(Path(temp.name) / "selected CLI")
        self.root = Path(temp.name) / "saved replays"
        self.argv = ["planner.py", self.program, "--output", str(self.root)]
        self.names = {}
        self.expected = {}
        for argv, name, answer in expected_invocations(self.program):
            self.names[argv] = name
            self.expected[argv] = answer
        self.calls = []

    def exercise(self, fail=None):
        run = subprocess.run

        def invoke(argv, *, input, **kwargs):
            key = tuple(argv)
            self.assertIn(key, self.expected)
            self.assertEqual(input, INPUT)
            self.calls.append(key)
            if key == fail:
                return run(argv, input=input, **kwargs)
            return subprocess.CompletedProcess(argv, *self.expected[key])

        with patch.object(sys, "argv", self.argv), patch.object(planner, "cases", return_value=()), \
                patch.object(subprocess, "run", side_effect=invoke), contextlib.redirect_stdout(io.StringIO()):
            planner.main()

    def test_direct_inventory(self):
        self.exercise()
        self.assertEqual(len(self.expected), 24)
        self.assertCountEqual(self.calls, self.expected)
        self.assertFalse(self.root.exists())

    def saved_result(self, output, report, mode):
        status = report[mode + "_status"]
        self.assertIs(type(status), int)
        stdout = (output / f"{mode}.stdout").read_bytes()
        stderr = (output / f"{mode}.stderr").read_bytes()
        return status, stdout, stderr

    def test_direct_replays(self):
        # Only the chosen command reaches the stand-in. Its output depends on
        # the supplied bytes and arguments so replaying another case is visible.
        program = Path(self.program)
        program.write_text("#!/bin/sh\nprintf 'received: '\ncat\nprintf '%s\\n' \"$@\" >&2\nexit 79\n")
        program.chmod(0o755)
        saved = set()
        for argv, name in self.names.items():
            with self.subTest(case=name):
                output = self.root / name
                self.argv[-1] = str(output)
                with self.assertRaises(AssertionError) as error:
                    self.exercise(fail=argv)
                self.assertIn(str(output), str(error.exception))
                report = json.loads((output / "failure.json").read_text())
                self.assertEqual(report["case"], name)
                saved.add(report["case"])
                self.assertNotIn("ordinary", report)
                self.assertNotIn("optimized", report)
                self.assertNotIn("direct_error", report)
                command = (report["program"], *report["direct"])
                self.assertEqual(command, argv)
                data = (output / "input.jsonl").read_bytes()
                self.assertEqual(data, INPUT)

                self.assertEqual(self.saved_result(output, report, "expected"), self.expected[argv])
                actual = self.saved_result(output, report, "direct")
                self.assertEqual(actual, (79, b"received: " + INPUT, ("\n".join(argv[1:]) + "\n").encode()))
                replay = subprocess.run(command, input=data, capture_output=True, timeout=30)
                self.assertEqual((replay.returncode, replay.stdout, replay.stderr), actual)
        self.assertEqual(len(saved), 24)

    def test_each_direct_result_field_is_checked(self):
        for argv, (status, out, err) in list(self.expected.items()):
            for field, wrong in [
                ("status", (status + 1, out, err)),
                ("stdout", (status, out + b"wrong\n", err)),
                ("stderr", (status, out, err + b"wrong\n")),
            ]:
                with self.subTest(argv=argv, field=field), patch.dict(self.expected, {argv: wrong}):
                    self.calls.clear()
                    with self.assertRaises(AssertionError):
                        self.exercise()
                    self.assertEqual(self.calls[-1:], [argv])


if __name__ == "__main__":
    unittest.main()
