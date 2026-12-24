"""Check the legacy AI benchmark profiles without programs, downloads or large fixtures."""

from contextlib import redirect_stderr, redirect_stdout
import importlib
import io
from itertools import combinations
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
bench = importlib.import_module("bench-ai")

STANDARD = ("regressions", "summaries", "streaming", "groups", "otel", "trace", "trace-memory", "ids")
PAIRED = ["--rjaq", "new", "--before", "old", "--jq", "", "--jaq", ""]


class Arguments(unittest.TestCase):
    def reject(self, argv, *expected):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(bench, "subprocess") as programs, patch.object(bench, "tempfile") as temp:
            temp.TemporaryDirectory.side_effect = AssertionError("started fixture setup")
            with patch("public_data.fixtures") as public, redirect_stdout(out), redirect_stderr(err):
                with self.assertRaises(SystemExit) as error:
                    bench.main(argv)
        self.assertEqual(error.exception.code, 2)
        self.assertEqual(out.getvalue(), "")
        self.assertNotIn("Traceback", err.getvalue())
        # The usage text includes every option. Check the diagnostic itself.
        for word in expected:
            self.assertIn(word, err.getvalue().splitlines()[-1])
        self.assertFalse(programs.mock_calls)
        self.assertFalse(temp.mock_calls)
        public.assert_not_called()

    def test_each_profile(self):
        for name in (*STANDARD, "regroup"):
            flag = "--check-" + name
            with self.subTest(flag=flag):
                opts = [flag, "--jaq", "", "--jq", "jq" if name == "regressions" else ""]
                if name == "regroup":
                    opts.append("--budget-suite")
                self.reject(opts, flag, "--before")
                opts += ["--before", "old"]
                self.reject([*opts, "--before", ""], flag, "--before")
                self.reject([*opts, "--rjaq", ""], flag, "--rjaq")
                self.reject([*opts, "--repeat", "2"], flag, "--repeat", "3")
                args = bench.parse_args([*opts, "--repeat", "3"])
                self.assertEqual(list(args.checks), [name])
                self.assertEqual(args.budget_stats, name == "regroup")

    def test_missing_jq_and_combined_checks(self):
        self.reject([*PAIRED, "--check-regressions", "--repeat", "3"], "--check-regressions", "--jq")
        flags = ["--check-" + name for name in STANDARD]
        for order in (flags, flags[::-1]):
            self.reject([*PAIRED, *order], "--check-regressions", "--jq")
        self.assertCountEqual(bench.parse_args(["--before", "old", *flags]).checks, STANDARD)
        self.assertCountEqual(bench.parse_args([*PAIRED, *flags[1:]]).checks, STANDARD[1:])

    def test_exclusions(self):
        suites = [["--budget-suite"], ["--summary-scale"], ["--trace-scale"],
                  ["--large-prompt"], ["--public-dir", "data", "--download"]]
        for first, second in combinations(suites, 2):
            self.reject([*first, *second], first[0], second[0])
        for suite in suites:
            self.reject([*PAIRED, "--check-ids", *suite], "--check-ids")
        self.reject([*PAIRED, "--budget-suite", "--check-regroup", "--check-ids"], "--check-ids")
        self.reject([*PAIRED, "--check-regroup"], "--check-regroup", "--budget-suite")
        self.reject([*PAIRED, "--summary-scale", "--check-regroup"], "--check-regroup", "--budget-suite")
        self.reject(["--trace-scale", "--rjaq", ""], "--rjaq")
        self.reject(["--budget-stats"], "--budget-stats")
        self.reject(["--download"], "--download", "--public-dir")
        self.reject(["--repeat", "0"], "--repeat")

    def test_defaults_and_ci_suites(self):
        args = bench.parse_args([])
        self.assertEqual((args.rjaq, args.before, args.jq, args.jaq, args.repeat),
                         ("rjaq", None, "jq", "jaq", 5))
        self.assertFalse(args.checks)
        bench.parse_args(["--jq", "", "--jaq", "", "--repeat", "1"])
        bench.parse_args([*PAIRED, "--repeat", "2"])
        for flags in [["--budget-suite", "--budget-stats", "--repeat", "5"],
                      ["--summary-scale", "--repeat", "3"], ["--trace-scale", "--repeat", "3"]]:
            args = bench.parse_args([*PAIRED, *flags])
            self.assertTrue(args.budgeted)
            self.assertFalse(args.checks)
            self.assertEqual((args.jq, args.jaq), ("", ""))


def passing(cases):
    return {(case, role): dict(ms=value, peak_MiB=value)
            for case in cases for role, value in [("rjaq", 4), ("before", 10)]}


class Comparisons(unittest.TestCase):
    def test_strict_improvements(self):
        # Tie one reference at a time. Pin the historical comparisons independently of the driver.
        def both(*cases):
            return [(case, metric) for case in cases for metric in ("ms", "peak_MiB")]

        comparisons = {
            "regressions": [("trace", "ms"), ("trace detail", "ms"), ("events", "peak_MiB")],
            "summaries": both("trace errors", "assistant tokens", "context fields", "context summary",
                              "status groups", "run groups", "retry groups"),
            "streaming": [("prompt events", "peak_MiB"), ("event length", "peak_MiB"),
                          ("event suffix", "peak_MiB"), ("events", "ms"), ("recovery", "ms"),
                          *both("call groups", "latest trace", "provider usage", "span edges", "MCP tools")],
            "groups": both("shuffled IDs", "distinct IDs", "sparse IDs", "string IDs", "compound IDs"),
            "otel": both("span edges"),
            "trace": [(case, "ms") for case in ("trace", "trace detail", "trace errors", "span edges")],
            "trace-memory": [("trace", "peak_MiB"), ("trace detail", "peak_MiB")],
            "ids": [("sparse IDs", "ms"), ("string IDs", "ms")],
        }
        for name, pairs in comparisons.items():
            checks = bench.parse_args(["--before", "old", "--check-" + name]).checks
            medians = passing({case for case, _ in pairs} | {"assistant tokens", "context summary"})
            if name == "regressions":
                medians["events", "jq"] = dict(peak_MiB=10)
            bench.check_results(medians, checks)
            for case, metric in pairs:
                with self.subTest(name=name, case=case, metric=metric):
                    with patch.dict(medians[case, "before"], {metric: 4}):
                        with self.assertRaisesRegex(SystemExit, f"{case} {metric}.*>= before"):
                            bench.check_results(medians, checks)

    def test_combined_failures_and_jq_reference(self):
        args = bench.parse_args(["--before", "old", "--check-regressions", "--check-ids", "--check-ids"])
        medians = passing(["trace", "trace detail", "events", "sparse IDs", "string IDs"])
        medians["events", "jq"] = dict(peak_MiB=4)
        medians["string IDs", "rjaq"]["ms"] = 11
        with self.assertRaises(SystemExit) as error:
            bench.check_results(medians, args.checks)
        self.assertEqual(str(error.exception).splitlines(), [
            "string IDs ms: rjaq 11.000 >= before 10.000", "events peak_MiB: rjaq 4.000 >= jq 4.000"])

    def test_time_guards(self):
        for name, cases in [("trace", ["assistant tokens", "context summary"]),
                            ("trace-memory", ["trace", "trace detail"])]:
            checks = bench.parse_args([*PAIRED, "--check-" + name]).checks
            for case in cases:
                medians = passing([*cases, "trace", "trace detail", "trace errors", "span edges"])
                medians[case, "rjaq"]["ms"] = 11
                bench.check_results(medians, checks)
                medians[case, "rjaq"]["ms"] = 11.0001
                with self.assertRaisesRegex(SystemExit, f"{case} took over 10%"):
                    bench.check_results(medians, checks)

    def test_streaming_rss(self):
        checks = bench.parse_args([*PAIRED, "--check-streaming"]).checks
        for case in ("prompt events", "event length", "event suffix"):
            medians = passing(["prompt events", "event length", "event suffix", "events", "recovery",
                               "call groups", "latest trace", "provider usage", "span edges", "MCP tools"])
            medians[case, "rjaq"]["peak_MiB"] = 7.9999
            bench.check_results(medians, checks)
            medians[case, "rjaq"]["peak_MiB"] = 8
            with self.assertRaisesRegex(SystemExit, f"{case} reached 8 MiB"):
                bench.check_results(medians, checks)

    def test_regroup_and_budget_limits(self):
        # Exercise the whole driver, including the extra untimed statistics runs.
        def run(ms=9, rss=4.9999, spill=90, flags=("--check-regroup",)):
            def measure(program, *args, **kwargs):
                return (ms, rss) if program == "new" else (10, 12)

            def stats(command, **kwargs):
                self.assertEqual(command[1:],
                                 ["-c", "--group-stats", "--max-group-bytes", "1048576", "-s", "."])
                data = dict(output_bytes=2, limit_bytes=1048576, peak_bytes=512, materialized=False,
                            spill_bytes=spill if command[0] == "new" else 100, merge_passes=1)
                return SimpleNamespace(stdout=b"1\n", stderr=json.dumps(data))

            out = io.StringIO()
            jobs = [("regroup", Path(__file__), ["-s", "."], b"1\n")]
            with patch.multiple(bench, budget_fixtures=lambda root: jobs, measure=measure), redirect_stdout(out):
                with patch.multiple(bench.subprocess, check_output=lambda *a, **kw: "rjaq test", run=stats):
                    bench.main([*PAIRED, "--budget-suite", "--repeat", "3", *flags])
            return [json.loads(line) for line in out.getvalue().splitlines()]

        rows = run()
        self.assertEqual([(r["program"], r["group_stats"]["spill_bytes"], len(r["samples"])) for r in rows],
                         [("rjaq", 90, 3), ("before", 100, 3)])
        for change in [dict(ms=9.0001), dict(spill=91), dict(rss=5)]:
            with self.subTest(change=change), self.assertRaisesRegex(SystemExit, "regroup missed"):
                run(**change)
        run(rss=15.9999, flags=())
        with self.assertRaisesRegex(SystemExit, "reached 16 MiB"):
            run(rss=16, flags=())


if __name__ == "__main__":
    unittest.main()
