"""Offline checks for the optional query runner. No rjaq build required."""

from contextlib import redirect_stderr, redirect_stdout
import hashlib
import importlib
import io
import json
from pathlib import Path
import runpy
import shlex
import statistics
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
bench = importlib.import_module("bench-queries")


class FieldChecks(unittest.TestCase):
    def test_short_controls_and_decoded_duplicates(self):
        from measure_fields import FIELD, inputs

        with tempfile.TemporaryDirectory() as tmp:
            cases = inputs(Path(tmp), 9)
            short, whole, default, escaped, sparse, duplicate = (next(cases) for _ in range(6))
            self.assertEqual((short[2], whole[2], default[2]), (FIELD, ". as $r | $r" + FIELD, FIELD + " // 0"))
            self.assertEqual(short[1], whole[1])
            self.assertEqual(short[1], default[1])
            for (_, source, query), expected in [(short, [9] * 9), (escaped, [9] * 9),
                                                  (sparse, [9] + [None] * 8), (duplicate, [2] * 9)]:
                self.assertEqual(query, FIELD)
                self.assertEqual([json.loads(row).get("usage", {}).get("total_tokens")
                                  for row in source.read_bytes().splitlines()], expected)


class GNUTimeChecks(unittest.TestCase):
    def test_preflight_before_suites(self):
        with tempfile.TemporaryDirectory() as tmp:
            timer = Path(tmp) / "time"
            real_run = subprocess.run
            started = []

            def probe(argv, *args, **kwargs):
                if argv[0] == str(timer):
                    return real_run(argv, *args, **kwargs)
                started.append(argv)
                raise subprocess.CalledProcessError(19, argv)

            def start():
                runpy.run_path(str(ROOT / "tests/ci_checks.py"), run_name="__main__")

            with patch.object(bench, "GNU_TIME", str(timer)), patch.object(subprocess, "run", probe):
                for mode, body in [
                    ("missing", None),
                    ("not executable", "exit 0"),
                    ("unsupported options", '[ "$1" = --version ]'),
                    ("failed", 'echo 9 > "$2"; exit 1'),
                    ("no file", "exit 0"),
                    ("negative", 'echo -1 > "$2"'),
                    ("malformed", 'echo bad > "$2"'),
                    ("multiple", 'printf "1\\n2\\n" > "$2"'),
                ]:
                    with self.subTest(mode=mode):
                        if body is not None:
                            timer.write_text("#!/bin/sh\n" + body + "\n")
                            timer.chmod(0o644 if mode == "not executable" else 0o755)
                        error = io.StringIO()
                        with redirect_stderr(error), self.assertRaises(SystemExit) as failure:
                            start()
                        self.assertEqual(failure.exception.code, 2)
                        for part in ("GNU time", "/usr/bin/time", "shell built-in", "python3 tests/ci_checks.py"):
                            self.assertIn(part, error.getvalue())
                        self.assertNotIn("Traceback", error.getvalue())
                        self.assertEqual(started, [])

                timer.write_text('#!/bin/sh\n[ "$1 $3 $4" = "-o -f %M" ] || exit 1\necho 0 > "$2"\n')
                with self.assertRaises(subprocess.CalledProcessError) as failure:
                    start()
                self.assertEqual(failure.exception.returncode, 19)
                self.assertEqual(len(started), 1)


class WinnerQueries(unittest.TestCase):
    def test_sparse_and_dense_winners(self):
        with tempfile.TemporaryDirectory() as temp:
            cases = bench.winners(Path(temp), sizes=(4,))
            self.assertEqual(len(cases), 5)
            for case in cases.values():
                rows = list(map(json.loads, case.source.read_bytes().splitlines()))
                self.assertEqual(case.args, ["-cs", "group_by(.k) | map(max_by(.seq) | .n) | add"])
                result = sum(max((r for r in rows if r["k"] == i), key=lambda r: r["seq"])["n"]
                             for i in range(4))
                self.assertEqual(case.expected, bench.compact(result))
            self.assertEqual(cases["groups4.dense"].expected, b"6.0\n")
            self.assertEqual(cases["groups4.final"].expected, b"4.5\n")
            for name, index in [("early", 1), ("lost", 4)]:
                rows = cases[f"groups4.{name}"].source.read_bytes().splitlines()
                self.assertEqual(len(rows), 6)
                self.assertEqual(json.loads(rows[index])["n"], "pending")


class GeneralQueries(unittest.TestCase):
    def test_slurp_add(self):
        with tempfile.TemporaryDirectory() as temp:
            cases = bench.SUITES["slurp-add"](Path(temp))
            self.assertEqual(len(cases), 8)
            for rows, digest in [(8192, "33a91493f89ea1abbd6fd31fd4986a0aac5e866dac0eb54ccf4a6dc47b4b505b"),
                                 (65536, "39d4e97c38e894de44dec62b596e2fc2ed0b104104d9651a576f5f9fe5daa022")]:
                source = cases[f"rows{rows}.default"].source
                self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest)
                for name, query in [
                    ("plain", "map(.usage.total_tokens // 0) | add"),
                    ("default", "map(.usage.total_tokens // 0) | add // 0"),
                    ("field", "map(.n) | add // 0"),
                    ("reduce", "reduce .[] as $r (0; . + ($r.usage.total_tokens // 0))"),
                ]:
                    case = cases[f"rows{rows}.{name}"]
                    self.assertEqual((case.source, case.args, case.expected), (source, ["-cs", query], f"{rows}\n".encode()))

    def test_indexed_defaults(self):
        with tempfile.TemporaryDirectory() as temp:
            cases = bench.SUITES["indexed-defaults"](Path(temp))
            self.assertEqual(len(cases), 10)
            field = ".messages[0].usage.total_tokens"
            for mib, digest in [(8, "bd85b074b4f3a74250d5ed0fc85d7743dde3415f33e13845dc21773221900589"),
                                (64, "d1ad59189cde5c9ec5e578b88342d7f3c073c957a48fae38e6e1977c233b61b8")]:
                source = cases[f"messages{mib}.direct"].source
                self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest)
                for name, query in [
                    ("direct", field), ("zero", field + " // 0"), ("empty", field + " // empty"),
                    ("piped", field + " | . // 0"), ("records", f"def original: .; original | ({field} // 0)"),
                ]:
                    case = cases[f"messages{mib}.{name}"]
                    self.assertEqual((case.source, case.args, case.expected), (source, ["-c", query], b"314\n"))

    def test_event_components(self):
        with tempfile.TemporaryDirectory() as temp:
            cases = bench.SUITES["event-components"](Path(temp))
            self.assertEqual(len(cases), 12)
            for mib, digest in [(8, "32ae01548765b784b2fae489245f890883fe6cc2adec14c68708e47926b6b6f6"),
                                (64, "c0f793cec4bb7bbd79758da8ad5ccdb77114466cfa9da806bd1fb59e17c4a04e")]:
                source = cases[f"events{mib}.leading"].source
                self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest)
                for name, selector, expected in [
                    ("leading", '.[0][0] == "messages"', b"314\n2\n"),
                    ("interior", ".[0][1] == 0", b"314\n"),
                    ("negative", '.[0][-2] == "usage"', b"314\n2\n99\n"),
                    ("suffix", '.[0][-1] == "total_tokens"', b"314\n2\n99\n"),
                    ("whole", '.[0] == ["messages",0,"usage","total_tokens"]', b"314\n"),
                    ("ordinary", "def original: .; original |", b"314\n2\n"),
                ]:
                    case = cases[f"events{mib}.{name}"]
                    self.assertEqual((case.source, case.args[:-1], case.expected), (source, ["--stream", "-c"], expected))
                    self.assertIn(selector, case.args[-1])

    def test_group_statistics(self):
        with tempfile.TemporaryDirectory() as temp:
            cases = bench.group_stats(Path(temp))
            for route, groups, repeat in [("memory", 128, 512), ("spill", 1024, 64)]:
                on, off = cases[route + ".on"], cases[route + ".off"]
                self.assertEqual(on.source, off.source)
                self.assertEqual(on.source.read_bytes().splitlines(),
                                 [str(i).encode() for i in range(groups)] * repeat)
                self.assertEqual(json.loads(on.expected), [repeat] * groups)
                self.assertEqual(on.expected, off.expected)
                self.assertEqual([a for a in on.args if a != "--group-stats"], off.args)
                stats = dict(limit_bytes=int(on.args[2]), spill_bytes=int(route == "spill"),
                             output_bytes=len(on.expected))
                bench.check_stats(json.dumps(stats), on, True)
                with self.assertRaisesRegex(ValueError, "counters"):
                    bench.check_stats(json.dumps(stats), on, False)
                stats.update(file="<stdin>", plan="aggregate", input_rows=65536, group_count=groups, output_rows=1)
                bench.check_stats(json.dumps(stats), on, False)
                for change in [dict(output_rows=True), dict(group_count=1), dict(limit_bytes=0),
                               dict(group_count=128 if route == "spill" else 1024),
                               dict(output_bytes=0), dict(spill_bytes=int(route != "spill")),
                               dict(limit_bytes=float(on.args[2])), dict(output_bytes=float(len(on.expected))),
                               dict(input_rows=65536.0), dict(spill_bytes=route == "spill"),
                               dict(peak_bytes=False), dict(merge_passes=int(route != "spill"))]:
                    with self.assertRaises(ValueError):
                        bench.check_stats(json.dumps({**stats, **change}), on, False)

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

    def invoke(self, *extra):
        argv = ["scripts/bench-queries.py", "--suite", self.suite, "--rjaq", str(self.program),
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

    def check(self, rows, *extra):
        self.report.write_text("".join(json.dumps(r) + "\n" for r in rows))
        self.assertEqual(self.invoke(*extra, "--check-report", str(self.report)), [])


class ReportHarness(Harness):
    suite = "equivalent"

    def setUp(self):
        super().setUp()
        self.program.write_text("#!/bin/sh\necho 0\n")
        self.program.chmod(0o755)
        cases = {name: bench.Case(self.program, [name], b"", {"canonical_id": "base"})
                 for name in ("base", "variant")}
        fixtures = patch.dict(bench.SUITES, equivalent=lambda root: cases)
        fixtures.start()
        self.addCleanup(fixtures.stop)

    def test_physical_lines_and_utf8(self):
        with patch.object(bench, "measure", return_value=[1.0, 2.0]):
            rows = self.invoke()
        first, second = [json.dumps(row).encode() for row in rows]
        check = ("--check-report", str(self.report))
        for raw in (first + b"\r\n" + second, second + b"\n" + first + b"\n"):
            self.report.write_bytes(raw)
            self.assertEqual(self.invoke(*check), [])
        # Keep the unterminated encoded rows intact. Appending one LF byte
        # would corrupt a UTF-16 or UTF-32 input even with auto-detection.
        for bad in (b"\n", b" \n", b"\xff\n", b"\xef\xbb\xbf" + second,
                    second.decode().encode("utf-16-le"), second.decode().encode("utf-32-be")):
            self.report.write_bytes(first + b"\r\n" + bad)
            with self.subTest(prefix=bad[:8]), self.assertRaisesRegex(
                    SystemExit, "variant/rjaq invalid JSONL row 2"):
                self.invoke(*check)
        for raw in (b"\xef\xbb\xbf" + first, first.decode().encode("utf-16"), first + b"\r" + second):
            self.report.write_bytes(raw)
            with self.assertRaisesRegex(SystemExit, "base/rjaq invalid JSONL row 1"):
                self.invoke(*check)

    def test_finite_samples_and_medians(self):
        args = ("--repeat", "2")
        with patch.object(bench, "measure", return_value=[1, 1]):
            base, variant = self.invoke(*args)
        self.check([base, variant], *args)
        for samples, message in (
            ([[10**309, 1]] * 2, "invalid sample"),
            ([[1, float("inf")]] * 2, "invalid sample"),
            ([[1e308, 1]] * 2, "median"),
            ([[1, 1e308]] * 2, "median"),
        ):
            with self.subTest(message=message, samples=samples):
                with patch.object(bench, "measure", side_effect=lambda argv, *rest:
                                  samples[0] if argv[-1] == "variant" else [1, 1]):
                    with self.assertRaisesRegex(SystemExit, "variant/rjaq .*" + message):
                        self.invoke(*args)
                changed = dict(variant, samples=samples, ms=float("inf"))
                with self.assertRaisesRegex(SystemExit, "variant/rjaq .*" + message + ".*JSONL row 2"):
                    self.check([base, changed], *args)

    def test_nonfinite_saved_summaries(self):
        with patch.object(bench, "measure", return_value=[1, 1]):
            base, variant = self.invoke()
        for field in ("ms", "peak_MiB", "time_ratio", "rss_ratio"):
            for token in ("Infinity", "-Infinity", "NaN", "1e999"):
                raw = json.dumps(dict(variant, **{field: "bad"})).replace('"bad"', token)
                self.report.write_text(raw + "\n" + json.dumps(base))
                with self.subTest(field=field, token=token), self.assertRaisesRegex(
                        SystemExit, f"variant/rjaq .*{field}.*JSONL row 1"):
                    self.invoke("--check-report", str(self.report))

    def test_serialization_failure_keeps_stdout_empty(self):
        jobs = bench.make_jobs

        def with_bad_metadata(*args):
            result = jobs(*args)
            result["variant", "rjaq"]["label"] = float("nan")
            return result

        with patch.object(bench, "make_jobs", side_effect=with_bad_metadata), \
                patch.object(bench, "measure", return_value=[1, 1]):
            with self.assertRaisesRegex(SystemExit, "variant/rjaq"):
                self.invoke()

    def test_ratio_overflow_in_a_later_job(self):
        for column, field in enumerate(("time_ratio", "rss_ratio")):
            def measure(argv, *rest):
                pair = [1, 1]
                if argv[-1] == "base":
                    pair[column] = 1e-320
                return pair

            with self.subTest(field=field), patch.object(bench, "measure", side_effect=measure):
                with self.assertRaisesRegex(SystemExit, f"variant/rjaq .*{field}"):
                    self.invoke()
            with patch.object(bench, "measure", return_value=[1, 1]):
                base, variant = self.invoke()
            for pair in base["samples"]:
                pair[column] = 1e-320
            base[("ms", "peak_MiB")[column]] = 0
            variant[field] = float("inf")
            with self.assertRaisesRegex(SystemExit, f"variant/rjaq .*{field}.*JSONL row 1"):
                self.check([variant, base])

    def test_decoded_keys_and_numeric_types(self):
        jobs = {(name, "rjaq"): dict(case=name, program="rjaq", suite="equivalent",
                                    canonical_id="base", seed=0, positions=[0, 0], control=name == "base")
                for name in ("base", "x")}
        rows = bench.summarize(jobs, {key: [[1.0, 1.0]] for key in jobs}, 1)
        first, second = rows.values()

        def check(raw):
            self.report.write_text(json.dumps(first) + "\n" + raw + "\n")
            bench.check_report(self.report, jobs, 1)

        check(json.dumps(second))
        check(json.dumps(dict(second, ms=1, peak_MiB=1, time_ratio=1, positions=[0.0, 0.0])))
        for prefix in ('"case":"wrong"', '"case":"x"', r'"\u0063ase":"x"'):
            with self.subTest(prefix=prefix), self.assertRaisesRegex(ValueError, "JSONL row 2.*duplicate.*case"):
                check("{" + prefix + "," + json.dumps(second)[1:])
        for field, value in (("ms", True), ("peak_MiB", True), ("time_ratio", True), ("rss_ratio", True),
                             ("positions", [False, 0]), ("positions", [0, False]), ("seed", False), ("control", 0)):
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, "incorrect " + field):
                check(json.dumps({**second, field: value}))


class GroupStatsHarness(Harness):
    suite = "group-stats"

    def test_live_statistics_by_build(self):
        before = self.root / "control"
        extra = ["--before", str(before), "--repeat", "1"]
        answers = {"16777216": "[" + ",".join(["512"] * 128) + "]\n",
                   "65536": "[" + ",".join(["64"] * 1024) + "]\n"}

        def install(program, version="0.17.0", change="", route=None):
            events = {}
            for limit, spilled, groups in [(16777216, 0, 128), (65536, 1234, 1024)]:
                event = dict(limit_bytes=limit, spill_bytes=spilled, output_bytes=len(answers[str(limit)]))
                if change != "legacy":
                    event.update(file="<stdin>", plan="aggregate", input_rows=65536, group_count=groups, output_rows=1)
                if change == "partial":
                    del event["group_count"]
                if change == "route":
                    event["spill_bytes"] = int(not spilled)
                if change == "boundary" or route:
                    event.update(peak_bytes=limit, merge_write_bytes=spilled)
                    if route == ("spill" if spilled else "memory"):
                        event[change] += 1
                raw = json.dumps(event)
                if change == "duplicate":
                    raw = '{"output_bytes":0,' + raw[1:]
                if change == "escaped":
                    raw = r'{"output\u005fbytes":0,' + raw[1:]
                if change == "malformed":
                    raw = raw[:-1]
                if change == "constant":
                    raw = '{"peak_bytes":NaN,' + raw[1:]
                events[str(limit)] = raw
            program.write_text(f"""#!{sys.executable}
import sys
if sys.argv[1:] == ["--version"]:
    print("rjaq {version}")
else:
    sys.stdout.write({answers!r}[sys.argv[3]])
    if "--group-stats" in sys.argv or {change == "off"!r}:
        print({events!r}[sys.argv[3]], file=sys.stderr)
""")
            program.chmod(0o755)

        install(self.program)
        install(before)
        self.assertEqual(len(self.invoke(*extra)), 8)
        install(before, "0.16.0", "legacy")
        self.assertEqual(len(self.invoke(*extra)), 8)
        install(self.program, change="boundary")
        install(before, change="boundary")
        self.assertEqual(len(self.invoke(*extra)), 8)
        for role, program in [("rjaq", self.program), ("before", before)]:
            install(self.program)
            install(before)
            for route in ("memory", "spill"):
                for field in ("merge_write_bytes", "peak_bytes"):
                    with self.subTest(role=role, route=route, field=field):
                        install(program, change=field, route=route)
                        with self.assertRaisesRegex(SystemExit, rf"{route}\.on/{role} .*{field}"):
                            self.invoke(*extra)
            for change in ("legacy", "partial", "duplicate", "escaped", "malformed", "constant", "route", "off"):
                with self.subTest(role=role, change=change):
                    install(program, change=change)
                    state = "off" if change == "off" else "on"
                    with self.assertRaisesRegex(SystemExit, rf"(memory|spill)\.{state}/{role} "):
                        self.invoke(*extra)
            install(program, "0.16.0", "partial" if role == "before" else "legacy")
            with self.assertRaisesRegex(SystemExit, rf"\.on/{role} .*counters"):
                self.invoke(*extra)

    def test_boolean_labels(self):
        self.program.write_text("#!/bin/sh\necho test\n")
        self.program.chmod(0o755)
        with patch.object(bench, "measure", return_value=[1, 2]):
            rows = self.invoke()
        self.check(rows)
        for i, row in enumerate(rows):
            for field in ("stats", "spill"):
                with self.subTest(case=row["case"], field=field):
                    altered = {**row, field: int(row[field])}
                    with self.assertRaisesRegex(SystemExit, "incorrect " + field):
                        self.check([*rows[:i], altered, *rows[i + 1:]])


class GeneralHarness(Harness):
    suite = "general"

    def setUp(self):
        super().setUp()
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
        truncated = dict(rows[1], samples=rows[1]["samples"][:-1])
        with self.assertRaisesRegex(SystemExit, "dynamic/rjaq expected 5 samples"):
            self.check([rows[0], truncated, *rows[2:]])
        with self.assertRaisesRegex(SystemExit, "copy/rjaq incorrect ms"):
            self.check([dict(rows[0], ms=rows[0]["ms"] + 1), *rows[1:]])


class InputFoldHarness(Harness):
    suite = "input-fold"

    def test_size_controls_and_numeric_default(self):
        self.program.write_text("#!/bin/sh\n"
                                "if [ \"$1\" = --version ]; then echo test; exit 0; fi\n"
                                "wc -l\n")
        self.program.chmod(0o755)
        rows = self.invoke()
        inputs = {8192: "d6b6712217b83ec935fa10e1ed5e41b5e37dc6e3bdc26f6b946f68b0c8f65825",
                  65536: "9427ef75f86626445b5492441902c1b78d9480f2bf5e6bac9e44f1abbf21af58"}
        terms = {"field": "$r.n", "default": "($r.n // 0)",
                 "conditional": "(if $r.n then $r.n else 0 end)"}
        expected = {f"rows{n}.{name}": (n, term) for n in inputs for name, term in terms.items()}
        self.assertCountEqual([row["case"] for row in rows], expected)
        for row in rows:
            n, term = expected[row["case"]]
            self.assertEqual(row["input_sha256"], inputs[n])
            self.assertEqual(row["output_sha256"], hashlib.sha256(f"{n}\n".encode()).hexdigest())
            self.assertEqual(row["argv"], [str(self.program), "-nc", f"reduce inputs as $r (0; . + {term})"])
        self.check(rows)


class NestedInputQueries(unittest.TestCase):
    def test_nested_default_and_controls_share_the_same_records(self):
        terms = {"nested": "$r.usage.total_tokens // 0", "flat": "$r.total_tokens // 0",
                 "conditional": "if $r.usage.total_tokens then $r.usage.total_tokens else 0 end"}
        row = bench.compact({"total_tokens": 1, "usage": {"total_tokens": 1}, "body": "x" * 1024})
        with tempfile.TemporaryDirectory() as tmp:
            cases = bench.SUITES["nested-input"](Path(tmp))
            self.assertEqual(len(cases), 6)
            for rows in (8192, 65536):
                source = cases[f"rows{rows}.nested"].source
                with source.open("rb") as data:
                    self.assertEqual(sum(line == row for line in data), rows)
                self.assertEqual(source.stat().st_size, rows * len(row))
                for name, term in terms.items():
                    case = cases[f"rows{rows}.{name}"]
                    self.assertEqual(case.source, source)
                    self.assertEqual(case.args, ["-nc", f"reduce inputs as $r (0; . + ({term}))"])
                    self.assertEqual(case.expected, f"{rows}\n".encode())


class DefaultsHarness(Harness):
    suite = "defaults"

    def test_field_defaults_and_nested_control(self):
        self.program.write_text("#!/bin/sh\necho 314\n")
        self.program.chmod(0o755)
        rows = self.invoke()
        digests = {
            "prompt8": "80599397e8bab2dd829a7b207844d5134e5ba0a27a2ef381b67bacb7bc402647",
            "prompt64": "d838469ca31123242bd4fabd32bc13015a21254efd3dc097e719f08288a726da",
            "nested32": "e4207caff01422cc2f58f97d50c8ba98dde1e97cacf413e25ac0422e7bda3ca7",
        }
        expected = {}
        for name in digests:
            field = ".usage.total" if name == "nested32" else ".usage.total_tokens"
            expected[name + ".direct"] = field
            expected[name + ".zero"] = field + " // 0"
            expected[name + ".empty"] = field + " // empty"
        expected["nested32.piped"] = ".usage.total | (. // 0)"
        self.assertCountEqual([r["case"] for r in rows], expected)
        for row in rows:
            case = row["case"]
            self.assertEqual(row["argv"], [str(self.program), "-c", expected[case]])
            self.assertEqual(row["input_sha256"], digests[case.split(".")[0]])
            self.assertEqual(row["output_sha256"], hashlib.sha256(b"314\n").hexdigest())
        self.check(rows)


class SummaryQueries(unittest.TestCase):
    def test_all_columns_and_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            cases = bench.summary(Path(tmp), widths=(2, 3))
            self.assertEqual(len(cases), 6)
            repeated = cases["columns3.repeated"]
            plain = cases["columns3.plain"]
            distinct = cases["columns3.distinct"]
            self.assertEqual(repeated.expected, b'{"f0":2,"f1":2,"f2":2}\n' * 256)
            self.assertEqual(plain.expected, repeated.expected)
            self.assertEqual(plain.source, repeated.source)
            self.assertEqual(plain.args, ["-c", "{f0:.n,f1:.n,f2:.n}"])
            self.assertEqual(distinct.source.read_bytes(), b'{"x":[],"n":null}\n' * 256)
            self.assertEqual(distinct.expected, b'{"f0":null,"f1":null,"f2":null}\n' * 256)
            self.assertEqual(cases["columns2.distinct"].args,
                             ["-c", "{f0:(.x|map(.k0)|add),f1:(.x|map(.k1)|add)}"])


class SelectionQueries(unittest.TestCase):
    def test_event_subtrees(self):
        with tempfile.TemporaryDirectory() as temp:
            cases = bench.SUITES["event-subtrees"](Path(temp), count=3)
            self.assertEqual(set(cases), {"fixed", "union", "suffix", "ordinary", "dense", "split"})
            row = {"id": 1, "tag": "ignore", "ok": True}
            usage = {"usage": {"total_tokens": 314}}
            self.assertEqual(json.loads(cases["fixed"].source.read_bytes()), {"noise": [row] * 3, **usage})
            for name in ("union", "suffix", "ordinary"):
                self.assertEqual(cases[name].source, cases["fixed"].source)
            self.assertEqual(cases["dense"].source.read_bytes(), bench.compact(usage) * 3)
            self.assertEqual(json.loads(cases["split"].source.read_bytes()), {"noise": ["x" * (4 << 20)], **usage})
            for name, case in cases.items():
                self.assertEqual(case.args[:-1], ["--stream", "-c"])
                expected = {"union": b"1\n314\n", "dense": b"314\n" * 3}
                self.assertEqual(case.expected, expected.get(name, b"314\n"))
            self.assertIn('["noise",0,"id"] or', cases["union"].args[-1])
            self.assertIn('[-1]', cases["suffix"].args[-1])
            self.assertIn('original |', cases["ordinary"].args[-1])

    def test_sizes_and_results(self):
        with tempfile.TemporaryDirectory() as temp:
            cases = bench.selection(Path(temp))
            self.assertEqual(len(cases), 18)
            for mib in (1, 8, 32):
                prefix = f"usage{mib}."
                row = json.loads(cases[prefix + "match"].source.read_bytes())
                self.assertEqual(len(row["usage"].pop("blob")), mib << 20)
                self.assertEqual(row, {"ok": True, "usage": {"total": 314}})
                self.assertEqual(cases[prefix + "reject"].expected, b"")
                self.assertEqual(cases[prefix + "predicate"].expected, b"true\n")
                self.assertEqual(cases[prefix + "object"].expected, b'{"total":314,"ok":true}\n')
                for name in ["match", "ordinary", "path"]:
                    self.assertEqual(cases[prefix + name].expected, b"314\n")


class MapProjectionQueries(unittest.TestCase):
    def test_spelling_pairs(self):
        with tempfile.TemporaryDirectory() as tmp:
            cases = bench.projections(Path(tmp), count=98)
            self.assertEqual(len(cases), 8)
            for width in (16, 32, 33, 64):
                dot = cases[f"columns{width}.dot"]
                bracket = cases[f"columns{width}.bracket"]
                self.assertEqual(dot.source, bracket.source)
                self.assertEqual(dot.expected, bracket.expected)
                self.assertEqual(dot.args[1].count(".x.y"), width)
                self.assertEqual(bracket.args[1].count('.x["y"]'), width)
                self.assertEqual(dot.labels, {"capture": "pipe"})
                rows = json.loads(dot.expected)
                self.assertEqual(len(rows), 98)
                self.assertEqual(list(rows[0]), [f"f{i}" for i in range(width)])
                self.assertEqual(rows[96][f"f{width - 1}"], 96)
                self.assertEqual(rows[97]["f0"], 0)


class EquivalentHarness(Harness):
    suite = "equivalent"

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.cases = bench.equivalent(Path(temp.name))

    def setUp(self):
        super().setUp()
        fixtures = patch.dict(bench.SUITES, equivalent=lambda root: self.cases)
        fixtures.start()
        self.addCleanup(fixtures.stop)
        self.program.write_text("#!/bin/sh\necho 0\n")
        self.program.chmod(0o755)

    def test_fixture_digests(self):
        # Pin the complete compact inputs, including record order and trailing LF.
        expected = {
            "path.direct": "e4207caff01422cc2f58f97d50c8ba98dde1e97cacf413e25ac0422e7bda3ca7",
            "fold.map": "d1b82d4d3104727983fca04318ff61c23c0480afe631f0f286dee217eb081408",
            "group.count": "984f03029aa6f7de6b5967848dcd23f40a9612246477dfdf2abbaa61acb1e53d",
        }
        for key, digest in expected.items():
            self.assertEqual(hashlib.sha256(self.cases[key].source.read_bytes()).hexdigest(), digest)

    def test_inventory_and_answers(self):
        families = {
            "path": ("-c", b"314\n", [
                ".usage.total", ".usage | .total", "(.usage).total", '.usage["total"]']),
            "fold": ("-c", b"16384\n", [
                ".rows | map(.n) | add", "(.rows | map(.n)) | add",
                ".rows | map(.n) | . | add", "[.rows[].n] | add"]),
            "group": ("-cs", b"100000\n", [
                "group_by(.call_id) | length", "group_by(.call_id) | . | length",
                "(group_by(.call_id) | length) | .", 'group_by(.["call_id"]) | length',
                "group_by(. | .call_id) | length",
                "def ordinary: .; ordinary | (group_by(.call_id) | length)"]),
        }
        self.assertEqual(len(self.cases), 14)
        for family, (flag, answer, queries) in families.items():
            cases = {k: c for k, c in self.cases.items() if c.labels["family"] == family}
            self.assertEqual([c.args for c in cases.values()], [[flag, q] for q in queries])
            self.assertEqual({c.expected for c in cases.values()}, {answer})
            self.assertEqual(len({c.source for c in cases.values()}), 1)
            self.assertEqual({c.labels["canonical_id"] for c in cases.values()}, {next(iter(cases))})
            for key, case in cases.items():
                self.assertEqual(key, f"{family}.{case.labels['variant']}")
                self.assertIs(case.labels["control"], key == "group.ordinary")

    def test_ratios_use_unrounded_medians_in_each_build(self):
        before = self.root / "before"
        before.symlink_to(self.program)
        extra = ["--before", str(before)]
        # The first pair is the warmup. Use different denominators for identical binaries.
        reference = iter([[99, 99], [1, 6], [3, 2], [2.0004, 4], [4, 1], [1, 7]])

        def measure(argv, case, root, is_reference):
            if argv == [str(before), "-c", ".usage.total"]:
                return next(reference)
            if argv[1:] == ["-c", ".usage | .total"]:
                return [9, 12]
            return [3, 2]

        with patch.object(bench, "measure", measure):
            rows = self.invoke(*extra)
        self.assertEqual(len(rows), 28)
        self.assertEqual(sum(len(row["samples"]) for row in rows), 140)
        ratios = {(r["case"], r["program"]): (r["time_ratio"], r["rss_ratio"]) for r in rows}
        self.assertEqual(ratios["path.pipe", "before"], (round(9 / 2.0004, 6), 3))
        self.assertEqual(ratios["path.pipe", "rjaq"], (3, 6))
        self.assertEqual(ratios["group.ordinary", "before"], (1, 1))
        self.check(rows[::-1], *extra)

    def test_incomplete_or_mislabelled_family(self):
        with patch.object(bench, "measure", return_value=[10, 2]):
            rows = self.invoke()
        self.assertEqual(len(rows), 14)
        self.assertEqual(sum(len(row["samples"]) for row in rows), 70)
        with self.assertRaisesRegex(SystemExit, "group.ordinary/rjaq missing row"):
            self.check(rows[:-1])
        with self.assertRaisesRegex(SystemExit, "path.direct/rjaq missing row"):
            self.check(rows[1:])
        with self.assertRaisesRegex(SystemExit, "path.direct/rjaq duplicate"):
            self.check(rows + rows[:1])
        for field, value in [("variant", "direct"), ("family", "fold"), ("canonical_id", "fold.map"),
                             ("control", True), ("input_sha256", rows[-1]["input_sha256"]),
                             ("output_sha256", rows[-1]["output_sha256"]), ("time_ratio", 2),
                             ("rss_ratio", 2)]:
            error = f"path.pipe/rjaq incorrect {field}"
            with self.subTest(field=field), self.assertRaisesRegex(SystemExit, error):
                self.check([rows[0], dict(rows[1], **{field: value}), *rows[2:]])

    def test_zero_denominator(self):
        with patch.object(bench, "measure", return_value=[10, 0]):
            with self.assertRaisesRegex(SystemExit, "path.direct/rjaq .*nonpositive"):
                self.invoke()

    def test_wrong_answer_in_both_builds(self):
        with self.assertRaisesRegex(SystemExit, "stdout mismatch"):
            self.invoke("--before", str(self.program))

    def test_wrong_expected_bytes(self):
        self.program.write_text("#!/bin/sh\necho 314\n")
        case = self.cases["path.direct"]._replace(expected=b"314")
        with self.assertRaisesRegex(ValueError, "stdout mismatch"):
            bench.measure([str(self.program), *case.args], case, self.root)


if __name__ == "__main__":
    unittest.main()
