"""Run CLI tests with an optional second pass against jaq."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


AI = Path(__file__).resolve().parents[1] / "examples" / "ai"


class CLI(unittest.TestCase):
    def check(self, args, stdin, expected, status=0, *, jaq=None):
        # A list describes the stream of JSON values. A string is exact raw output.
        for program in self.programs:
            with self.subTest(program=program, args=args, stdin=stdin):
                proc = subprocess.run(
                    [program, *args], input=stdin, capture_output=True,
                    encoding="utf-8", timeout=10,
                )
                self.assertEqual(proc.returncode, status, proc.stderr)
                if status in (2, 3, 5):
                    self.assertTrue(proc.stderr.strip(), "missing diagnostic")
                else:
                    self.assertEqual(proc.stderr, "")
                if isinstance(expected, str):
                    self.assertEqual(proc.stdout, expected)
                else:
                    lines = proc.stdout.split("\n")
                    self.assertEqual(lines.pop(), "", "missing final newline")
                    actual = [
                        json.loads(line, object_pairs_hook=_reject_duplicate_keys)
                        for line in lines
                    ]
                    target = jaq if jaq is not None and program != self.programs[0] else expected
                    self._assert_json_equal(actual, target)

    def _assert_json_equal(self, actual, expected):
        if isinstance(actual, bool) or isinstance(expected, bool):
            self.assertIs(type(actual), type(expected), f"{actual!r} != {expected!r}")
            self.assertEqual(actual, expected)
        elif isinstance(actual, dict) and isinstance(expected, dict):
            self.assertEqual(actual.keys(), expected.keys())
            for key in expected:
                self._assert_json_equal(actual[key], expected[key])
        elif isinstance(actual, list) and isinstance(expected, list):
            self.assertEqual(len(actual), len(expected), f"{actual!r} != {expected!r}")
            for actual_item, expected_item in zip(actual, expected):
                self._assert_json_equal(actual_item, expected_item)
        else:
            self.assertEqual(actual, expected)


def _reject_duplicate_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise AssertionError(f"duplicate JSON object key: {key!r}")
        obj[key] = value
    return obj


class Compatibility(CLI):
    def test_nested_structures(self):
        for n in (129, 150, 256, 511):
            self.check(["-c", "(" * n + "." + ")" * n], "null", [None])
            self.check(["-c", ".a" * n], "null", [None])
            value = "[" * n + "]" * n
            self.check(["-c", "."], value, value + "\n")

    def test_json_stream(self):
        self.check(["-c", "."], "", [])
        self.check(["-c", "."], 'null false\n-2\t1.25e2  [] {"k":true}',
                   [None, False, -2, 125, [], {"k": True}])
        self.check(["-c", "."], r'["\ud83d\ude80","雪","\n\t\\\"\u0000"]',
                   [["🚀", "雪", '\n\t\\"\0']])
        self.check(["-c", ".[]"], '{"z":1,"a":2,"z":3}', [3, 2])
        self.check(["-c", ".x"], '{"x":1}\n{} null {"x":3}', [1, None, None, 3])
        self.check(["-c", ".[]"], '[\n  {"k":"[}]"},\n  "}"\n]\n[3]', [{"k": "[}]"}, "}", 3])
        wide = {str(i): i for i in range(70)}
        self.check(["-c", ".[]"], json.dumps(wide)[:-1] + ', "0":100}', [100, *range(1, 70)])

    def test_json_string_boundaries(self):
        # Start each sequence on the last byte of a read buffer.
        data = ""
        expected = []
        for boundary, tail in [
            (8192, r'\n\t\r\b\f\/\\\"'),
            (65536, '雪😀'),
            (131072, r'\uD83D\uDE00\u0000\u96ea'),
            (196608, r'\"#},]\\'),
        ]:
            line = '"' + 'x' * (boundary - len(data.encode()) - 2) + tail + '"'
            expected.append(json.loads(line))
            data += line + '\n'
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder, "events.jsonl")
            log.write_bytes(data.encode())
            self.check(["-c", ".", log], "", expected)
            self.check(["-nc", "--slurpfile", "rows", log, "$rows[]"], "", expected)
        self.check(["-c", "."], data, expected)

    def test_large_string_followed_by_more_inputs(self):
        texts = ['工具😀\n\t\\"' * 131072, '', '尾😀']
        records = [json.dumps({"id": i, "text": text}, ensure_ascii=False)
                   for i, text in enumerate(texts)]
        data = records[0] + " " + records[1] + "\r\n" + records[2]
        self.check(["-c", "def size: utf8bytelength; [.id, (.text | size)]"], data,
                   [[i, len(text.encode())] for i, text in enumerate(texts)])

    def test_default_filter(self):
        self.check([], "", [])
        self.check([], '{"a":[1]}', '{\n  "a": [\n    1\n  ]\n}\n')

    def test_extended_numbers_and_literals(self):
        self.check(["-c", "."], "01 true false", [1, True, False])
        self.check(["-c", "."], "1e400 0.10 1.234567890123456789 -0.00",
                   "1e400\n0.10\n1.234567890123456789\n-0.00\n")
        self.check(["-nc", "9223372036854775807 + 1"], "", [2**63])
        self.check(["-nc", "1.2300 | -., .+0"], "", "-1.2300\n1.23\n")

    def test_static_errors(self):
        for expr in ("unknown", "def f: missing; .", "def f:g; def g:1; f",
                     '@missing "plain"', 'def @x(a): a; @x ""', '.@missing "key"',
                     'def f(@x): 1; f(1)', 'label $@x | break $@x', '1 as $@x | $@x',
                     '{@html: 1}', '{("k")}', '"a" as $k | {($k)}',
                     ". as [] | .", ". as {} | .", ". as [$x,] | .",
                     ". as {($x)} | $x",
                     ". as {a:$k, ($k):$v} | $v", "reduce .[] as {a:$k, ($k):$v} (0; $v)",
                     "$x", "break $x", "empty | missing", "false and not_a_function",
                     "length(0)", "def f($x): .; $x", "def f(a): $a; f(1)"):
            self.check(["-c", expr], "", [], 3)

    def test_field_capture_uses_a_literal_key_and_shadows_the_outer_name(self):
        query = '"a" as $k | . as {$k:$v} | [$k,$v]'
        for program in self.programs:
            with self.subTest(program=program):
                p = subprocess.run([program, "-c", query], input=b'{"a":3,"k":9}\n',
                                   capture_output=True, timeout=10)
                expected = (0, b"[9,9]\n", False) if program == self.programs[0] else (3, b"", True)
                self.assertEqual((p.returncode, p.stdout, bool(p.stderr)), expected)

    def test_update_target_break(self):
        for query in (
            "label $out | 1, ((break $out) |= 3), 2",
            "label $out | 1, (label $inner | ((break $out) |= 3), 4), 2",
            "label $out | 1, ((. | break $out) |= 3), 2",
            'label $out | 1, ((break $out) |= error("never")), 2',
            "label $out | 1, (try ((break $out) |= 3) catch 9), 2",
            "label $out | 1, (. |= break $out), 2",
        ):
            self.check(["-c", query], "0\n", "1\n")
        self.check(["-c", "label $out | 1, (label $out | ((break $out) |= 3), 4), 2"], "0\n", "1\n2\n")
        self.check(["-c", "1, (try (42 |= 3) catch 9), 2"], "0\n", "1\n9\n2\n")
        self.check(["-c", "1, ((break $missing) |= 3), 2"], "0\n", "", 3)
        self.check(["-c", "1, (42 |= 3), 2"], "0\n", "1\n", 5)
        self.check(["-c", '1, (. |= error("updater")), 2'], "0\n", "1\n", 5)

    def test_paths(self):
        self.check(["-c", ".[].name"], '[{"name":"Alice"},{"name":"Bob"}]',
                   ["Alice", "Bob"])
        self.check(["-c", '.a["b.c"][-1]'], '{"a":{"b.c":[3,4]}}', [4])
        self.check(["-c", '."space key" # read\n | .[0]'], '{"space key":[1]}', [1])
        self.check(["-c", "[.[-1], .[-4], .[3]]"], "[10,20,30]", [[30, None, None]])
        self.check(["-c", ".[-1] |= . + 1"], "[10,20,30]", [[10, 20, 31]])
        self.check(["-c", ".[-9223372036854775808], .[-3], .[2], .[9223372036854775807]"],
                   "[10,20,30]", [None, 10, 30, None])
        self.check(["-c", ".a[.i]"], '{"i":1,"a":[2,3]}', [3])
        self.check(["-c", ".[][(1,0)]"], "[[1,2],[3,4]]", [2, 4, 1, 3])
        self.check(["-c", "(.[])[1,0]"], "[[1,2],[3,4]]", [2, 4, 1, 3], jaq=[2, 1, 4, 3])
        self.check(["-c", ".[1,0][1,0]"], "[[1,2],[3,4]]", [4, 2, 3, 1], jaq=[4, 3, 2, 1])
        self.check(["-c", ".[1,0][][1,0]"], "[[[1,2],[3,4]],[[5,6],[7,8]]]",
                   [6, 8, 2, 4, 5, 7, 1, 3], jaq=[6, 8, 5, 7, 2, 4, 1, 3])

    def test_optional(self):
        self.check(["-c", ".[]?"], "false [] null [1]", [1])
        self.check(["-c", "[.[] | .x?]"], '[{"x":1},{},2,null,{"x":3}]',
                   [[1, None, None, 3]])
        # A path suffix suppresses just its own error. A group stops at the first error.
        self.check(["-c", ".[][]?"], "[[1],2,[3]]", [1, 3])
        self.check(["-c", "(.[][])?"], "[[1],2,[3]]", [1])
        self.check(["-c", ".a.b?"], "2", [], 5)
        self.check(["-c", "(.a.b)?"], "2", [])
        self.check(["-c", ".[.a]?"], "[1,2]", [], 5)
        self.check(["-c", "(.[])? | .x"], '[{"x":1},2]', [1], 5)

    def test_stream_order(self):
        self.check(["-nc", "1,2 | . + 1, . - 1"], "", [2, 0, 3, 1])
        # The optional jaq peer visits the left stream first.
        for program in self.programs:
            with self.subTest(program=program):
                p = subprocess.run([program, "-nc", "[(1,2) * (3,4)]"], input=b"",
                                   capture_output=True, timeout=10)
                expected = b"[3,6,4,8]\n" if program == self.programs[0] else b"[3,4,6,8]\n"
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""))
        self.check(["-c", "[.[] | (.a, .b)]"], '[{"a":1,"b":2},{"a":3}]',
                   [[1, 2, 3, None]])
        self.check(["-c", "[.[] | . + 1]"], "[1,2,3] []", [[2, 3, 4], []])
        self.check(["-nc", "[empty], [], empty"], "", [[], []])
        # The jaq control stops at the first failure. rjaq retains the
        # subsequent result and signals the earlier failure at exit.
        programs = self.programs
        for program in programs:
            with self.subTest(program=program):
                result = subprocess.run([program, "-c", ".a"], input=b'{"a":1}\n2\n{"a":3}\n',
                                        capture_output=True, timeout=10)
                expected = b"1\n3\n" if program == programs[0] else b"1\n"
                self.assertEqual((result.returncode, result.stdout), (5, expected))
                self.assertTrue(result.stderr)

    def test_selector_dispatch(self):
        data = "[null,false,2,[],{}]\n"
        query = "[map(values),map(arrays),map(iterables),map(scalars),[.[] | numbers]]"
        self.check(["-c", query], data, "[[false,2,[],{}],[[]],[[],{}],[null,false,2],[2]]\n")
        self.check(["-c", "path(.[] | numbers)"], data, "[2]\n")

    def test_with_entries_uses_builtin_map(self):
        self.check(["-c", "def map(f): []; with_entries(.value += 1)"], '{"a":1}', [{"a": 2}])
        self.check(["-c", "def map(f): []; with_entries(.value |= map(.))"],
                   '{"a":[1]}', [{"a": []}])

    def test_operators(self):
        self.check(["-nc", "1 + 2 * 3 - 8 / 4, 3 / 2, (-5) % 3"], "", [5, 1.5, -2])
        self.check(["-nc", "2 * (3 % 2), (-9223372036854775808) % -1"], "", [2, 0])
        self.check(["-nc", "--", "-2 * (3 + 4)"], "", [-14])
        self.check(["-nc", "1 == (1 < 2)"], "", [False])
        self.check(["-c", ".x = .a // 1"], "{}", [{"x": None}], jaq=[{"x": 1}])
        for program in self.programs:
            with self.subTest(program=program):
                p = subprocess.run([program, "-nc", "1 == 1 < 2"], capture_output=True, timeout=10)
                expected = (3, b"", True) if program == self.programs[0] else (0, b"false\n", False)
                self.assertEqual((p.returncode, p.stdout, bool(p.stderr)), expected)
        self.check(["-nc", r'"\u96ea" + "!"'], "", ["雪!"])
        self.check(["-nc", "[1,2] + [2,3], null + false"], "", [[1, 2, 2, 3], False])
        self.check(["-c", ".a + .b"], '{"a":{"k":1,"v":2},"b":{"v":3}}',
                   [{"k": 1, "v": 3}])
        self.check(["-c", ". == 1, . != 2, . < 2, . > 2, . <= 1, . >= 1"],
                   "1", [True, True, True, False, True, True])
        self.check(["-c", ".a == .b, [1,2] < [1,3], true < 0"],
                   '{"a":{"x":1,"y":[2]},"b":{"y":[2.0],"x":1}}', [True, True, True])

    def test_flags(self):
        self.check(["-nc", "."], "ignored", [None])
        self.check(["-ncre", r'"a\nb", 1, true'], "", "a\nb\n1\ntrue\n")
        self.check(["-ce", "."], "false 0", [False, 0])
        self.check(["-ce", "."], "1 null", [1, None], 1)
        self.check(["-ce", "."], "false", [False], 1)
        self.check(["-ce", "empty"], "1", [], 4)

    def test_files(self):
        with tempfile.TemporaryDirectory() as folder:
            first, second = Path(folder, "a.json"), Path(folder, "b.json")
            first.write_text("1 2", encoding="utf-8")
            second.write_text("3", encoding="utf-8")
            self.check(["-c", ". + 1", first, second], "ignored", [2, 3, 4])

    def test_agent_trace(self):
        args = ["-cs", "-f", AI / "trace.jq"]
        trace = AI / "trace.jsonl"
        expected = [
            {"run_id": "alerts", "input_tokens": 0, "output_tokens": 0, "calls": [
                {"call_id": "c1", "tool": "lookup_alerts", "attempts": 1,
                 "failures": 0, "status": "started", "elapsed_ms": None},
            ]},
            {"run_id": "trip", "input_tokens": 380, "output_tokens": 86, "calls": [
                {"call_id": "c1", "tool": "weather", "attempts": 2,
                 "failures": 1, "status": "ok", "elapsed_ms": 285},
                {"call_id": "c2", "tool": "timetable", "attempts": 1,
                 "failures": 0, "status": "ok", "elapsed_ms": 40},
            ]},
        ]
        self.check([*args, trace], "", expected)
        # Deliver every snapshot twice, in reverse sequence.
        lines = trace.read_text(encoding="utf-8").splitlines()
        self.check(args, "\n".join(lines[::-1] * 2), expected)
        self.check(args, "", [])

    def test_trace_summary_counts_distinct_attempts_across_snapshots(self):
        args = ["-cs", "-f", AI / "trace-summary.jq"]
        lines = (AI / "trace.jsonl").read_text(encoding="utf-8").splitlines()
        for copies in (1, 2):
            self.check(args, "\n".join(lines[::-1] * copies), [[
                {"run_id": "alerts", "events": copies, "calls": 1, "attempts": 1,
                 "retries": 0, "errors": 0},
                {"run_id": "trip", "events": 9 * copies, "calls": 2, "attempts": 3,
                 "retries": 1, "errors": copies},
            ]])
        self.check(args, "", [[]])

    def test_latest_trace_and_usage(self):
        for example, source, expected in [
            ("trace-latest", "trace", [
                dict(run_id="alerts", input_tokens=0, output_tokens=0, calls=1, attempts=1,
                     retries=0, failed_attempts=0, failed_calls=0, pending=1),
                dict(run_id="trip", input_tokens=380, output_tokens=86, calls=2, attempts=3,
                     retries=1, failed_attempts=1, failed_calls=0, pending=0)]),
            ("usage", "usage", [
                dict(source="claude", model="demo-b", session_id="s1", agent_id="reviewer",
                     turns=1, incomplete=0, input_tokens=200, output_tokens=60),
                dict(source="codex", model="demo-c", session_id="s2", agent_id="worker",
                     turns=2, incomplete=1, input_tokens=300, output_tokens=21),
                dict(source="openai", model="demo-a", session_id="s1", agent_id="planner",
                     turns=2, incomplete=0, input_tokens=180, output_tokens=54)]),
            ("otel", "otel", [
                dict(trace="abc", spans=3, roots=1, errors=1, missing_parents=0, edges=[
                    dict(parent="01", child="02", name="tools/call"),
                    dict(parent="02", child="03", name="db.read")]),
                dict(trace="def", spans=1, roots=0, errors=0, missing_parents=1, edges=[
                    dict(parent="01", child="02", name="model.request")])]),
            ("mcp", "mcp", [
                dict(tool="read", completed=1, pending=0, errors=1, error_percent=100, total_ms=20, max_ms=20),
                dict(tool="search", completed=2, pending=0, errors=1, error_percent=50, total_ms=160, max_ms=100),
                dict(tool="write", completed=0, pending=1, errors=0, error_percent=None, total_ms=0, max_ms=None)]),
        ]:
            args = ["-cs", "-f", AI / (example + ".jq")]
            fixture = AI / (source + ".jsonl")
            self.check([*args, fixture], "", [expected])
            rows = fixture.read_text(encoding="utf-8").splitlines()
            self.check(args, "\n".join(rows[::-1] * 2), [expected])
            self.check(args, "", [[]])

    def test_wide_object_index(self):
        names = ["雪", "a\0b", ""] + [f"call-{i}" for i in range(256)]
        events = [{"id": name, "n": i} for i, name in enumerate(names + names[::-1])]
        index = {event["id"]: event["n"] for event in events}
        self.check(
            ["-c", "reduce .[] as $e ({}; .[$e.id] = $e.n) | "
             '. as $old | del(.["雪"]) | .["雪"] = -1 | '
             '[$old, ($old | keys_unsorted), .["雪"], .["call-255"], has("call-0")]'],
            json.dumps(events),
            [[index, names, -1, index["call-255"], True]],
        )

    def test_model_context(self):
        self.check(["-c", "-f", AI / "context.jq", AI / "context.json"], "", [{
            "model": "demo-planner", "messages": 7, "text_bytes": 161,
            "calls": [{"tool": "weather", "returned": True},
                      {"tool": "timetable", "returned": True}],
            "finish_reason": "stop", "total_tokens": 314,
        }])

    def test_large_context_and_pending_call(self):
        # Keep a large synthetic log out of the repository. Only the first
        # record has a result for the reused call ID.
        text = "文档 📎\n" * 120_000
        messages = [
            {"role": "user", "content": [{"type": "text", "text": text}]},
            {"role": "assistant", "content": None, "tool_calls": [
                {"id": "c1", "function": {"name": "search", "arguments": "{}"}},
            ]},
        ]
        result = {"role": "tool", "tool_call_id": "c1", "content": "ok"}
        expected = []
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder, "requests.jsonl")
            with log.open("w", encoding="utf-8") as stream:
                for extra in ([result], []):
                    record = {"request": {"model": "demo", "messages": messages + extra}}
                    print(json.dumps(record, ensure_ascii=False), file=stream)
                    expected.append({
                        "model": "demo", "messages": len(messages) + len(extra),
                        "text_bytes": len(text.encode()) + (2 if extra else 0),
                        "calls": [{"tool": "search", "returned": bool(extra)}],
                        "finish_reason": None, "total_tokens": None,
                    })
            self.check(["-c", "-f", AI / "context.jq", log], "", expected)


class RjaqOnly(CLI):
    def test_finite_json(self):
        maximum = "1.7976931348623157e+308"
        self.check(["-nc", "1e308 * 10"], "", maximum + "\n")
        self.check(["-nac", "[nan,-infinite]"], "", f"[null,-{maximum}]\n")
        self.check(["-nSc", "{z: nan, a: infinite}"], "", '{"a":' + maximum + ',"z":null}\n')
        self.check(["-nr", "nan, (infinite|tostring)"], "", "null\n" + maximum + "\n")
        self.check(["-n", "[nan]"], "", "[\n  null\n]\n")

    def test_multiplicative_precedence(self):
        self.check(["-nc", "2 * 3 % 2, 5.5 % 2, (-9223372036854775808) % -1"],
                   "", [0, 1, 0])
        self.check(["-nc", "12 / 3 % 3, 10 % 6 * 2"], "", [1, 8])

    def test_fractional_remainder(self):
        self.check(["-nc", "5.5 % 2, (-7.9) % 3.1"], "", [1, -1])
        self.check(["-nc", "9 % 0.7"], "", [], 5)

    def test_first_readme_example(self):
        # The offline check compares both READMEs and their images with each
        # other. Run the example to catch a wrong answer that they all share.
        root = Path(__file__).resolve().parents[1]
        for program in self.programs:
            proc = subprocess.run(
                [sys.executable, root / "scripts" / "readme_demo.py",
                 "--check", "--program", Path(program).resolve()],
                cwd=root, capture_output=True, encoding="utf-8", timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_reindex_after_deletion(self):
        keys = [f"k{i}" for i in range(64)]
        self.check(["-c", "del(.k0) | .k0 = -1 | [keys_unsorted, .k0, .k1, .k63]"],
                   json.dumps(dict.fromkeys(keys, 10)), [[keys[1:] + ["k0"], -1, 10, 10]])

    def test_nanosecond_snapshots(self):
        # The newest record arrives first. Converting its integer sequence
        # to binary64 would tie it with the older snapshot.
        events = [
            {"run_id": "r", "event": "usage", "span_id": "s", "seq": seq,
             "input_tokens": 42, "output_tokens": tokens}
            for seq, tokens in [(1700000000000000001, 22), (1.7e18, 2)]
        ]
        for records in (events, events[::-1]):
            self.check(["-cs", "-f", AI / "trace.jq"], "\n".join(map(json.dumps, records)),
                       [{"run_id": "r", "input_tokens": 42, "output_tokens": 22, "calls": []}])

    def test_extreme_floats(self):
        self.check(["-nc", "[scalb(0.5;1024),scalb(2;-1075),scalb(0;1024)]"], "",
                   [[2.0**1023, 2.0**-1074, 0.0]])
        self.check(["-c", "jn(2;.)"], "1e-150 4e-162 5e-162 -5e-162",
                   [1.25e-301, 0.0, 2.0**-1074, 2.0**-1074])

    def test_usage(self):
        self.check(["--unknown", "."], "", [], 2)
        with tempfile.TemporaryDirectory() as folder:
            self.check([".", Path(folder, "missing")], "", [], 2)

    def test_bad_filter(self):
        for expr in ("", "1 +", ".a[", "(1,2", "unknown", '"unterminated',
                     "(" * 513 + "." + ")" * 513, ".a" * 513):
            self.check(["-c", expr], "null", [], 3)

    def test_bad_input(self):
        for text in ("[1,]", '{"k":}', "1e",
                     r'"\ud800"', r'"\ude80"', r'"\z"', "[" * 513 + "]" * 513):
            self.check(["-c", "."], text, [], 5)
        self.check(["-c", "."], "1 2 [", [1, 2], 5)

    def test_eval_errors(self):
        for expr in ("1 / 0", "0 / 0", "1 / -0.0", "0 % 0", '1 + "2"', ".[]"):
            self.check(["-nc", expr], "", [], 5)


class SyntheticOutputChecks(unittest.TestCase):
    def _run_check(self, stdout, expected, args=None, stdin="", status=0, stderr=""):
        cli = CLI("check")
        cli.programs = ["synthetic-rjaq"]
        completed = subprocess.CompletedProcess(
            ["synthetic-rjaq", *(args or ["-c", "."])],
            status,
            stdout=stdout,
            stderr=stderr,
        )
        with patch.object(subprocess, "run", return_value=completed):
            cli.check(args or ["-c", "."], stdin, expected, status=status)

    def test_positive_equivalences(self):
        self._run_check(
            'null\nfalse\n-2\n1.25e2\n[]\n{"b":2,"a":1,"nested":{"a":false}}\n',
            [None, False, -2, 125, [], {"a": 1, "b": 2, "nested": {"a": False}}],
        )
        self._run_check("1e400\n-0.00\n", "1e400\n-0.00\n")

    def test_rejects_boolean_number_confusion(self):
        cases = [
            ("0\n", [False]),
            ("0.0\n", [False]),
            ("false\n", [0]),
            ("false\n", [0.0]),
            ('{"k":1}\n', [{"k": True}]),
            ('{"k":1.0}\n', [{"k": True}]),
            ('{"k":true}\n', [{"k": 1}]),
            ('{"k":true}\n', [{"k": 1.0}]),
            ("true\nnull\nnull\n3\n", [1, None, None, 3]),
            ("1\nnull\nnull\n3\n", [True, None, None, 3]),
            ('{"outer":[1,{"inner":0}]}\n', [{"outer": [1, {"inner": False}]}]),
            ('{"outer":[1,{"inner":false}]}\n', [{"outer": [1, {"inner": 0}]}]),
        ]
        for stdout, expected in cases:
            with self.subTest(stdout=stdout, expected=expected):
                with self.assertRaises(AssertionError):
                    self._run_check(stdout, expected)

    def test_rejects_duplicate_output_keys(self):
        cases = [
            ('{"k":false,"k":true}\n', [{"k": True}]),
            ('{"k":false,"\\u006b":true}\n', [{"k": True}]),
            ('{"outer":[{"k":1,"\\u006b":2}]}\n', [{"outer": [{"k": 2}]}]),
        ]
        for stdout, expected in cases:
            with self.subTest(stdout=stdout, expected=expected):
                with self.assertRaises(AssertionError):
                    self._run_check(stdout, expected)

    def test_preserves_order_and_newline_checks(self):
        for stdout, expected in [
            ("1\n2\n", [2, 1]),
            ("[1,2]\n", [[2, 1]]),
            ("1", [1]),
        ]:
            with self.subTest(stdout=stdout, expected=expected):
                with self.assertRaises(AssertionError):
                    self._run_check(stdout, expected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", help="path to the rjaq binary")
    parser.add_argument("--reference", help="path to jaq 3.2.0")
    args = parser.parse_args()
    RjaqOnly.programs = [args.program]
    Compatibility.programs = [args.program] + ([args.reference] if args.reference else [])
    unittest.main(argv=[__file__])
