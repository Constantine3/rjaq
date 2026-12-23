"""Offline checks for the optional query runner. No rjaq build required."""

from contextlib import redirect_stdout
import hashlib
import importlib
import io
import json
from pathlib import Path
import shlex
import statistics
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
bench = importlib.import_module("bench-queries")


class GeneralQueries(unittest.TestCase):
    def test_reference_answers(self):
        with tempfile.TemporaryDirectory() as temp:
            cases = bench.general(Path(temp))
            trace = cases["copy"].source.read_bytes()
            self.assertEqual(len(trace), 7_469_780)
            self.assertEqual(trace.count(b"\n"), 200_000)
            self.assertEqual(cases["copy"].expected, trace)
            self.assertEqual(cases["sort"].expected, b'{"call_id":0,"seq":1,"tokens":0}\n'
                                                     b'{"call_id":99999,"seq":2,"tokens":100}\n')
            self.assertEqual(cases["input"].expected, b"5050000\n")
            self.assertEqual(cases["int"].source.read_bytes(), b"")
            self.assertEqual(cases["int"].expected, b"19999900000\n")


class Harness(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.program = self.root / "test program"
        self.report = self.root / "report.jsonl"
        # Two shuffled rows exercise the same command lines with tiny outputs.
        trace = b'{"call_id":1,"seq":2,"tokens":8}\n{"call_id":0,"seq":1,"tokens":0}\n'
        writer = patch.object(bench, "write_trace", lambda path, groups: path.write_bytes(trace))
        writer.start()
        self.addCleanup(writer.stop)
        self.install()

    def install(self, copy="cat"):
        self.program.write_text("""#!/bin/sh
if [ "$1" = --version ]; then echo 'rjaq test'; exit 0; fi
test -f /dev/stdin && test -f /dev/stdout || exit 8
echo "$*" >> "$0.log"
case "$*" in
  '-c .') %s ;;
  '-c --arg k tokens .[$k]') printf '8\\n0\\n' ;;
  '-c .tokens += 1') sed 's/:8}/:9}/;s/:0}/:1}/' ;;
  '-cs sort_by(.call_id, .seq) | (.[0], .[-1])') tac ;;
  '-nc reduce inputs as $r (0; . + $r.tokens)') echo 8 ;;
  '-nc reduce range(0;200000) as $i (0; . + $i)') test -z "$(cat)" && echo 19999900000 ;;
  *) exit 9 ;;
esac
""" % copy)
        self.program.chmod(0o755)

    def invoke(self, *extra):
        argv = ["scripts/bench-queries.py", "--suite", "general", "--rjaq", str(self.program),
                "--repeat", "5", "--seed", "617", *extra]
        output = io.StringIO()
        with patch.object(sys, "argv", argv), redirect_stdout(output):
            try:
                bench.main()
            except SystemExit as error:
                self.assertEqual(output.getvalue(), "")
                self.assertIn("Replay with " + shlex.join(["python3", *argv]), str(error))
                raise
        return [json.loads(line) for line in output.getvalue().splitlines()]

    def test_single_and_same_binary_twice(self):
        log = self.program.with_suffix(".log")
        for extra, roles in [([], ["rjaq"]), (["--before", str(self.program)], ["rjaq", "before"])]:
            log.write_text("")
            rows = self.invoke(*extra)
            names = ["copy", "dynamic", "update", "sort", "input", "int"]
            self.assertEqual([(r["case"], r["program"]) for r in rows],
                             [(name, role) for name in names for role in roles])
            digest = hashlib.sha256(self.program.read_bytes()).hexdigest()
            self.assertEqual({r["binary_sha256"] for r in rows}, {digest})
            self.assertEqual(rows[0]["input_sha256"], rows[0]["output_sha256"])
            self.assertEqual(rows[-1]["input_sha256"], hashlib.sha256(b"").hexdigest())
            commands = []
            for iteration in range(6):
                order = sorted(rows, key=lambda r: r["positions"][iteration])
                self.assertEqual([r["positions"][iteration] for r in order], list(range(len(rows))))
                commands.extend(" ".join(r["argv"][1:]) for r in order)
            self.assertEqual(log.read_text().splitlines(), commands)
            for row in rows:
                self.assertEqual(len(row["samples"]), 5)
                ms, rss = map(statistics.median, zip(*row["samples"]))
                self.assertEqual((row["ms"], row["peak_MiB"]), (round(ms, 3), round(rss, 3)))
            # Regenerating the plan checks the seed, command order and fixture digests.
            self.check(rows, *extra)
            self.assertEqual(log.read_text().splitlines(), commands)

    def check(self, rows, *extra):
        self.report.write_text("".join(json.dumps(r) + "\n" for r in rows))
        self.assertEqual(self.invoke(*extra, "--check-report", str(self.report)), [])

    def test_wrong_bytes(self):
        self.install("sed 's/:8}/:7}/'")
        with self.assertRaisesRegex(SystemExit, "copy/rjaq .*stdout mismatch"):
            self.invoke()

    def test_unexpected_stderr(self):
        self.install("cat; echo warning >&2")
        with self.assertRaisesRegex(SystemExit, "copy/rjaq .*exit 0.*warning"):
            self.invoke()

    def test_bad_status(self):
        self.install("cat; exit 3")
        with self.assertRaisesRegex(SystemExit, "copy/rjaq .*exit 3"):
            self.invoke()

    def test_incomplete_or_inconsistent_report(self):
        rows = self.invoke()
        with self.assertRaisesRegex(SystemExit, "int/rjaq missing row"):
            self.check(rows[:-1])
        with self.assertRaisesRegex(SystemExit, "copy/rjaq duplicate"):
            self.check(rows + rows[:1])
        self.report.write_text(json.dumps(rows[0]) + "\n" + json.dumps(rows[1])[:-1])
        with self.assertRaisesRegex(SystemExit, "dynamic/rjaq invalid JSONL row 2"):
            self.invoke("--check-report", str(self.report))
        rows[1]["samples"].pop()
        with self.assertRaisesRegex(SystemExit, "dynamic/rjaq expected 5 samples"):
            self.check(rows)
        rows[0]["ms"] += 1
        with self.assertRaisesRegex(SystemExit, "copy/rjaq incorrect metadata or medians"):
            self.check(rows)


if __name__ == "__main__":
    unittest.main()
