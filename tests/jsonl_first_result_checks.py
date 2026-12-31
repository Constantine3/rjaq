"""Synthetic checks for first-result observations. No latency thresholds."""

import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import jsonl_first_result as probe


def digest(data):
    return dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())


class FirstResult(unittest.TestCase):
    def test_split_utf8_and_delayed_lf(self):
        # Synthetic clock ticks for individual reads, not sleeps or scheduler guesses.
        result = probe.collect([
            ("stdout", 10, b'"\xe9'), ("stdout", 20, b'\x9b\xaa"'),
            ("stderr", 30, b"\n"), ("stdout", 40, b"\n12"), ("stdout", 50, b"3\n"),
            ("exit", 60, b""),
        ])
        self.assertEqual((result["first_byte_ns"], result["first_record_ns"], result["exit_ns"]), (10, 40, 60))
        self.assertEqual(result["stdout"], digest('"雪"\n123\n'.encode()))
        self.assertEqual(result["stderr"], digest(b"\n"))
        self.assertEqual(result["output"], "complete")

    def test_exit_can_be_observed_before_drain(self):
        result = probe.collect([("exit", 12, b""), ("stdout", 20, b"null\n"), ("stderr", 30, b"err")])
        self.assertEqual((result["first_record_ns"], result["exit_ns"]), (20, 12))

    def test_no_record_and_partial_output(self):
        for data, outcome, tail, prefix in [
            (b"", "empty", 0, False), (b"123", "incomplete", 3, False),
            (b'"\xe9', "incomplete", 2, False), (b"false\n1", "incomplete", 1, True),
            (b"oops\n", "invalid-first-record", 0, False), (b"NaN\n", "invalid-first-record", 0, False),
        ]:
            with self.subTest(data=data):
                result = probe.sample([sys.executable, "-c", f"import os; os.write(1, {data!r})"], 10)
                self.assertEqual((result["status"], result["output"], result["trailing_bytes"]), (0, outcome, tail))
                self.assertEqual(result["first_record_ns"] is not None, prefix)
                self.assertEqual(result["stdout"], digest(data))
                self.assertIsNotNone(result["exit_ns"])

    def test_large_stderr_and_failed_prefix(self):
        program = ("import sys\n"
                   "sys.stderr.buffer.write(b'x' * 2097152)\n"
                   "sys.stderr.flush()\n"
                   "sys.stdout.buffer.write(b'1\\n' * 65536)\n"
                   "sys.exit(5)")
        result = probe.sample([sys.executable, "-c", program], 10)
        self.assertFalse(result["timed_out"])
        self.assertEqual(result["status"], 5)
        self.assertTrue(result["failed_after_prefix"])
        self.assertIsNotNone(result["first_record_ns"])
        self.assertEqual(result["stdout"], digest(b"1\n" * 65536))
        self.assertEqual(result["stderr"], digest(b"x" * 2097152))

    def test_timeout_reaps_even_after_both_pipes_close(self):
        children = []
        launch = subprocess.Popen

        def remember(*args, **kwargs):
            child = launch(*args, **kwargs)
            children.append(child)
            return child

        program = "import os, signal; os.close(1); os.close(2); signal.alarm(10); signal.pause()"
        with patch.object(probe.subprocess, "Popen", remember):
            result = probe.sample([sys.executable, "-c", program], 1)
        self.assertTrue(result["timed_out"])
        self.assertEqual(result["status"], -signal.SIGKILL)
        self.assertFalse(result["failed_after_prefix"])
        with self.assertRaises(ChildProcessError):
            os.waitpid(children[0].pid, os.WNOHANG)

    def test_late_exit_after_the_last_select(self):
        # Readiness and the final exit can arrive just after the deadline.
        pidfd = 7
        child = Mock()
        with patch.object(probe.selectors, "DefaultSelector") as make, \
                patch.object(probe.time, "monotonic_ns", side_effect=[99, 101]), \
                patch.object(probe.os, "pidfd_open", return_value=pidfd), \
                patch.object(probe.os, "close"), patch.object(probe, "stop") as stop:
            ready = make.return_value.__enter__.return_value
            ready.get_map.side_effect = [True, False]
            ready.select.return_value = [(Mock(fd=pidfd), 1)]
            result = probe.collect(probe.observe(child, 0, 100 / 10**9))
        stop.assert_called_once_with(child)
        self.assertTrue(result["timed_out"])
        self.assertEqual(result["exit_ns"], 101)

    def test_leading_double_dash_is_a_child_argument(self):
        argv = ["/bin/echo", "--", "-c"]
        out = subprocess.check_output([sys.executable, probe.__file__, __file__, *argv], timeout=10)
        self.assertEqual(json.loads(out)["argv"], [*argv, __file__])

    def test_regular_file_and_exact_argv(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "input file.jsonl")
            data = b'{"n":2}\n{"n":17}\n'
            path.write_bytes(data)
            program = ("import sys, json\n"
                       "assert sys.argv[1:-1] == ['a b', '--flag']\n"
                       "for line in open(sys.argv[-1]): print(json.loads(line)['n'])")
            command = [sys.executable, "-c", program, "a b", "--flag"]
            out = subprocess.check_output([sys.executable, probe.__file__, "--samples", "2",
                                           str(path), *command], timeout=15)
            report = json.loads(out)
            self.assertEqual(report["argv"], [*command, str(path)])
            self.assertEqual(report["input"], dict(path=str(path.resolve()), **digest(data)))
            binary = Path(sys.executable).resolve()
            self.assertEqual(report["executable"], dict(path=str(binary), **digest(binary.read_bytes())))
            self.assertEqual(report["cpus"], sorted(os.sched_getaffinity(0)))
            self.assertEqual([row["order"] for row in report["samples"]], [1, 2])
            for row in report["samples"]:
                self.assertEqual((row["status"], row["output"]), (0, "complete"))
                self.assertEqual(row["stdout"], digest(b"2\n17\n"))
                self.assertEqual(row["stderr"], digest(b""))


if __name__ == "__main__":
    unittest.main()
