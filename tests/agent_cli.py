"""Check the scripting interface, including open pipes and mixed stderr records."""
import argparse
import hashlib
import json
import os
import re
import resource
from pathlib import Path
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from discovery import OPTIONS, unique
from upgrade_events import invalid_constant, same


def run(program, args, data=b"", *, cwd=None):
    if cwd is not None and os.path.dirname(program):
        program = os.path.abspath(program)
    return subprocess.run([program, *args], cwd=cwd, input=data, capture_output=True, timeout=10)


class AgentCLI(unittest.TestCase):
    def test_json_string_scans_across_vector_and_reader_boundaries(self):
        rows = []
        for width in [0, 16, 32, 8192, 65536]:
            for shift in range(-3, 17):
                pad = "z" * max(width + shift, 0)
                for end in ['\\"', '\n', '\x1f', '\x7f', '雪💡', '\x00']:
                    rows.append({"prefix": pad + end, pad + end: shift, "id": len(rows)})
        data = b"".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
                        for x in rows)
        for query in [".", ".id", "select(.id >= 1)|.prefix", ".prefix|length"]:
            with self.subTest(query=query):
                p = run(self.program, ["-c", query], data)
                self.assertEqual((p.returncode, p.stderr), (0, b""))
                if query == ".":
                    self.assertEqual([json.loads(x) for x in p.stdout.splitlines()], rows)
                if self.jq:
                    expected = run(self.jq, ["-c", query], data)
                    self.assertEqual((p.stdout, p.stderr, p.returncode),
                                     (expected.stdout, expected.stderr, expected.returncode))
        for offset in [15, 16, 17, 31, 32, 33, 8191, 8192, 8193]:
            for end in [br'\q"', b'\x1f"', b'\\', br'\u00xx"']:
                data = b'{"id":1}\n{"id":2,"s":"' + b"a" * offset + end + b'}\n{"id":3}\n'
                with self.subTest(offset=offset, end=end):
                    p = run(self.program, ["--json-errors", "-c", ".id"], data)
                    self.assertEqual((p.returncode, p.stdout), (5, b"1\n"))
                    diagnostic = json.loads(p.stderr)
                    self.assertEqual((diagnostic["category"], diagnostic["line"]), ("input", 2))
                    self.assertEqual(p.stderr, run(self.program, ["--json-errors", "-c", ". as $r|$r.id"], data).stderr)

    def test_file_jobs_scope(self):
        for n in ["-2", "0", "33", "1.2", "threads", "1" * 80]:
            p = run(self.program, ["--jobs", n, "."])
            self.assertEqual((p.returncode, p.stdout), (2, b""))
            self.assertIn(b"--jobs", p.stderr)
        for n, flags, query, files, width in [
            (32, [], ".x", ["a", "b", "c"], 3),
            (2, [], "select(.x>3)|[input_filename,input_line_number,.x]", ["a", "b"], 2),
            (2, [], ".", ["a"], 1),
            (2, [], ".", ["a", "-"], 1),
            (2, [], ".", ["a", "b.csv"], 1),
            (2, ["--from", "json"], ".", ["a", "b.csv"], 2),
            *[(2, flags, q, ["a", "b"], 1) for flags, q in [
                (["-n"], "inputs"), (["-s"], "length"), (["--seq"], "."), (["--stream"], "."),
                (["--shape"], None), (["--skip-invalid"], "."), (["--unbuffered"], "."),
                (["--max-output-bytes", "9"], "."),
                ([], "debug"), ([], "inputs"), ([], "select(.x|halt)"), ([], "env"),
                ([], '$ENV'), ([], "def f: .; f"), ([], "now"), ([], '.["x", input]'),
            ]],
        ]:
            args = ["--explain", "--jobs", str(n), *flags, *([query] if query else []), *files]
            with self.subTest(args=args):
                p = run(self.program, args)
                self.assertEqual((p.returncode, p.stderr), (0, b""))
                self.assertEqual([json.loads(row)["file_jobs"] for row in p.stdout.splitlines()],
                                 [width] * len(files))

    def test_file_jobs_match_sequential_output_and_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            records = {
                "a": '{"x":1,"s":"雪❄"}\n{"x":2,"s":"xyz"}\n',
                "b": '{"x":3,"s":"xy"}\n',
                "bad": '{"x":4}\n[]\n{"x":5}\n',
                "stop": '{"x":0}\n{\n{"x":6}\n',
                "none": '{"x":false}\n',
                "zero": "",
                "raw": '{"x":"\\u0000"}\n',
            }
            for path, data in records.items():
                Path(tmp, path).write_text(data)
            def check(program, args):
                p = run(program, args, cwd=tmp)
                return p.returncode, p.stdout, p.stderr

            paths = ["a", "b", "a", "none", "b"]
            for flags, query, files, shared in [
                (["-ec"], ".x,.s", paths, True),
                (["-ec"], "select(.x == 1)", paths, True),
                (["-ec"], "select(.x == false)|.x", paths, True),
                (["-ec"], "empty", paths, True),
                (["-ce"], "[input_filename,input_line_number,.x]", paths, True),
                (["-acS"], "{s,x}", paths, True),
                (["-r"], "[.s,.x]|@tsv", paths, True),
                (["-rj"], ".s // empty", paths, True),
                (["-r", "--truncate-strings", "2"], ".s", paths, False),
                (["-C", "--tab"], ".", paths, False),
                (["--indent", "3"], ".", paths, False),
                (["--raw-output0"], ".x", ["a", "raw", "b"], False),
                (["-ec"], ".x", ["a", "bad", "b", "bad", "a"], False),
                (["-ec"], ".x", ["bad", "b", "stop", "a"], False),
                (["-ec"], ".x", ["stop", "b", "bad", "a"], False),
                (["-ec"], ".x", ["a", "b", "bad", "stop", "a"], False),
                (["--json-errors", "-c"], ".x", ["a", "bad", "stop", "b"], False),
                (["--json-errors", "-c"], "1/(.x-2)", paths, False),
                (["-c"], "error(.x),.x", paths, False),
                (["-ec"], "if .x == 1 then .x else empty end", ["a", "zero", "b"], True),
                (["-ce"], ".x", ["a", "missing", "b"], False),
                (["-sc"], "map(.x)", paths, True),
                (["-nc"], "[inputs|.x]", paths, True),
                (["--max-output-bytes", "6", "-c"], ".x", paths, False),
            ]:
                args = [*flags, query, *files]
                with self.subTest(args=args):
                    want = check(self.program, args)
                    if shared and self.jq:
                        self.assertEqual(want, check(self.jq, args))
                    for n in ["1", "2", "3", "8"]:
                        self.assertEqual(check(self.program, ["--jobs", n, *args]), want)
            args = ["-ec", ".x", "a", "bad", "bad", "stop", "a"]
            def mixed(flags):
                p = subprocess.run([str(Path(self.program).resolve()), *flags, *args], cwd=tmp,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=10)
                return p.returncode, p.stdout
            self.assertEqual(mixed(["--jobs", "4"]), mixed([]))

    def test_file_jobs_blocked_writer_and_early_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Each file alone fills both a pipe and a worker queue. No sleep
            # or race on completion is needed to observe the blocked producer.
            paths = [str(Path(tmp, str(i))) for i in range(3)]
            for i, path in enumerate(paths):
                Path(path).write_bytes((b'"' + str(i).encode() * 5000 + b'"\n') * 512)
            args = ["--jobs", "3", "-r", ".", *paths]
            p = subprocess.Popen([self.program, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                self.assertTrue(select.select([p.stdout], [], [], 5)[0])
                self.assertEqual(p.stdout.readline(), b"0" * 5000 + b"\n")
                tasks = Path(f"/proc/{p.pid}/task")
                if tasks.is_dir():
                    self.assertGreaterEqual(len(list(tasks.iterdir())), 3)
                p.stdout.close()
                self.assertEqual(p.wait(timeout=10), 141)
                self.assertEqual(p.stderr.read(), b"")
            finally:
                if p.poll() is None:
                    p.kill()
                p.communicate(timeout=5)
            p = run(self.program, args)
            self.assertEqual((p.returncode, p.stderr), (0, b""))
            self.assertEqual(p.stdout, b"".join((str(i).encode() * 5000 + b"\n") * 512 for i in range(3)))
            Path(paths[1]).write_bytes(b"42\n{\n")
            p = run(self.program, args)
            self.assertEqual(p.returncode, 5)
            self.assertEqual(p.stdout, (b"0" * 5000 + b"\n") * 512 + b"42\n")
            serial = run(self.program, args[2:])
            self.assertEqual((p.returncode, p.stderr), (serial.returncode, serial.stderr))

    def test_file_jobs_preserve_transactions(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b, dest = (Path(tmp, name) for name in ["first", "later", "out"])
            a.write_bytes(b"1\n")
            b.write_bytes(b"1\n0\n")
            dest.write_bytes(b"untouched")
            for flags in [["-o", dest], ["-i"]]:
                p = run(self.program, ["--jobs", "2", *flags, "2/.", a, b])
                self.assertEqual((p.returncode, p.stdout), (5, b""))
                self.assertEqual(dest.read_bytes(), b"untouched")
                self.assertEqual(b.read_bytes(), b"1\n0\n")
                self.assertEqual(a.read_bytes(), b"2\n" if flags == ["-i"] else b"1\n")

    def test_file_export_operands(self):
        with mock.patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
            from log_queries import write_export
            from measure_logs import split_export

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "test.jsonl")
            write_export(path, 400)
            parts = split_export(path, 400)
            self.assertEqual([p["bytes"] for p in parts.values()], [100_000] * 4)
            self.assertEqual(b"".join(Path(tmp, name).read_bytes() for name in parts), path.read_bytes())
            args = ["-c", "select(.status >= 500) | .request_id"]
            before = run(self.program, args, path.read_bytes())
            for n in [1, 2, 4]:
                after = run(self.program, ["--jobs", str(n), *args, *parts], cwd=tmp)
                self.assertEqual((after.returncode, after.stdout, after.stderr), (0, before.stdout, b""))
            for n in [4, 16, 416]:
                with self.assertRaises(ValueError):
                    split_export(path, n)

    def test_log_export_queries(self):
        with mock.patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
            from log_queries import HIGH, QUERIES, check_budget, write_export

        cases = (*QUERIES, HIGH)
        self.assertEqual(len({name for name, *_ in cases}), 21)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "export"
            write_export(path, 400)
            data = path.read_bytes()
        self.assertEqual(len(data), 400_000)
        fingerprints = hashlib.sha256()
        for name, flags, query in cases:
            with self.subTest(name=name):
                argv = [flags, query]
                extra = ["--max-group-bytes", "524288", "--group-stats"] if name == HIGH[0] else []
                actual = run(self.program, [*extra, *argv], data)
                self.assertEqual(actual.returncode, 0, actual.stderr)
                fingerprints.update(hashlib.sha256(actual.stdout).hexdigest().encode())
                if extra:
                    stats = json.loads(actual.stderr)
                    output = dict(bytes=len(actual.stdout), lines=actual.stdout.count(b"\n"))
                    check_budget(stats, 400, 524288, output)
                    for changed in (dict(peak_bytes=524289), dict(materialized=0), dict(spill_bytes=True)):
                        with self.assertRaises(ValueError):
                            check_budget({**stats, **changed}, 400, 524288, output)
                else:
                    self.assertFalse(actual.stderr)
                if self.jq:
                    ref = run(self.jq, argv, data)
                    self.assertEqual((ref.returncode, ref.stdout, ref.stderr), (0, actual.stdout, b""))
        # Ordered digests from the pinned jq run also cover offline CI without a reference binary.
        self.assertEqual(fingerprints.hexdigest(), "eb30556e7a96cbb854f96b1926617a1d317af9dcf732f52e7af7cf1982320a9d")

    def test_trimstr(self):
        # jq 1.8.2 tests/jq.test and additional overlap and generator cases.
        for query, data, want in [
            ('[.[]|trimstr("foo")]', b'["fo","foo","barfoo","foobarfoo","foob"]',
             b'["fo","","bar","bar","b"]\n'),
            ('[.[]|trimstr("")]', b'["a","xx",""]', b'["a","xx",""]\n'),
            ('[trimstr("aa","a")]', b'"aaa"', b'["a","a"]\n'),
            ('trimstr("雪")', '"雪雪山雪雪"'.encode(), '"雪山雪"\n'.encode()),
            ('try trimstr(false) catch .', b'"a"', b'"startswith() requires string inputs"\n'),
        ]:
            for program in filter(None, [self.program, self.jq]):
                with self.subTest(program=program, query=query):
                    p = run(program, ["-c", query], data)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, want, b""))

    def test_raw_line_endings_and_status(self):
        for data, line, jq_line, trimmed in [
            (b"ready\r\n", "ready", "ready\r", True),
            (b"ready\n", "ready", "ready", True),
            (b"ready\r", "ready\r", "ready\r", True),
            (b"a\r\r\n", "a\r", "a\r\r", False),
        ]:
            for program, text in [(self.program, line), (self.reference, line), (self.jq, jq_line)]:
                if not program:
                    continue
                ready = text == "ready"
                for flags, query, status, want in [
                    ("-Rce", ".", 0, text),
                    ("-Rce", '. == "ready"', 0 if ready else 1, ready),
                    ("-Rce", 'select(. == "ready")', 0 if ready else 4, "ready" if ready else None),
                    ("-Rce", r'rtrimstr("\r") == "ready"', 0 if trimmed else 1, trimmed),
                    ("-Rsce", ".", 0, data.decode()),
                ]:
                    with self.subTest(program=program, data=data, flags=flags, query=query):
                        p = run(program, [flags, query], data)
                        output = b"" if want is None else json.dumps(want).encode() + b"\n"
                        self.assertEqual((p.returncode, p.stdout, p.stderr), (status, output, b""))

    def test_stream_membership(self):
        # Uppercase IN is a jq extension to the jaq 3.2.0 surface.
        for program in filter(None, [self.program, self.jq]):
            for query, data, want in [
                ('IN(1,2)', b'2', b'true\n'),
                ('IN(2,3;1,2)', b'2', b'true\n'),
                ('IN([{a:10,b:1}];[{b:1,a:10}])', b'2', b'true\n'),
                ('IN("2",false,null,[2])', b'2', b'false\n'),
                ('IN(empty)', b'null', b'false\n'),
                ('IN(empty;1,2)', b'2', b'false\n'),
                ('IN(error("first");empty)', b'2', b'false\n'),
                ('IN(2,error("late"))', b'2', b'true\n'),
                ('IN(1,error("late");1)', b'2', b'true\n'),
                ('IN(.+1; .+1)', b'2', b'true\n'),
                ('IN(input;0,3)', b'2 1 3', b'true\n'),
                ('IN(range(1000000000))', b'2', b'true\n'),
                ('def IN(f): 8; IN(9)', b'2', b'8\n'),
                ('in({x:1})', b'"x"', b'true\n'),
            ]:
                with self.subTest(program=program, query=query):
                    p = run(program, ["-c", query], data)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, want, b""))
            for query, status, message in [
                ('IN(empty;error("late"))', 5, b'late'),
                ('IN(error("source");error("candidate"))', 5, b'candidate'),
                ('IN(1,error("second");2)', 5, b'second'),
                ('IN', 3, b'IN/0'),
                ('IN(1;2;3)', 3, b'IN/3'),
            ]:
                with self.subTest(program=program, query=query):
                    p = run(program, ["-c", query], b'2')
                    self.assertEqual((p.returncode, p.stdout), (status, b""))
                    self.assertIn(message, p.stderr)

    def test_output_paths(self):
        # jaq 3.2.0 docs/cli.dj, including format inference and atomic replacement.
        for program in filter(None, [self.program, self.reference]):
            with tempfile.TemporaryDirectory() as tmp:
                for name, flags, query, expected in [
                    ("foo.toml", [], "{a:1}", b"a = 1\n"),
                    ("foo.json", [], "{a:1}", b'{\n  "a": 1\n}\n'),
                    (".csv", ["-c"], "[1,2]", b"[1,2]\n"),
                    (".hidden.csv", [], "[1,2]", b"1,2\n"),
                    ("x" * 250 + ".csv", [], "[1,2]", b"1,2\n"),
                    ("data.csv", ["-c", "--to", "json"], "[1,2]", b"[1,2]\n"),
                ]:
                    with self.subTest(program=program, name=name):
                        dest = Path(tmp, name)
                        p = run(program, ["-n", *flags, query, "-o", dest])
                        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))
                        self.assertEqual(dest.read_bytes(), expected)
                        dest.unlink()
                with self.subTest(program=program, mode="overwrite"):
                    dest = Path(tmp, "y" * 250 + ".json")
                    extra = Path(tmp, ".yaml")
                    dest.write_bytes(b"1 2\n")
                    extra.write_bytes(b"3 4\n")
                    for query, status, expected in [
                        ('if .==4 then error("stop") else . end', 5, b"1 2\n"),
                        (".+1", 0, b"2\n3\n4\n5\n"),
                    ]:
                        p = run(program, ["--output", dest, query, dest, extra])
                        self.assertEqual((p.returncode, p.stdout), (status, b""), p.stderr)
                        self.assertEqual(bool(p.stderr), bool(status))
                        self.assertEqual(dest.read_bytes(), expected)
                        self.assertEqual(set(dest.parent.iterdir()), {dest, extra})
                    p = run(program, ["-i", ".+1", extra])
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))
                    self.assertEqual(extra.read_bytes(), b"4\n5\n")

    def test_ascii_output(self):
        obj = {"é": "🚀", "a": [{"𐀀": "雪\0\x1f\x7f\x80\U0010ffff"}]}
        data = json.dumps(obj, ensure_ascii=False).encode()
        pretty = json.dumps(obj, indent=2).encode() + b"\n"
        sorted_obj = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
        snow = '"雪"'.encode()
        mixed = b"\x1e" + snow + b"\n\x1e" + data + b"\n"
        for flags, query, source, expected in [
            (["-ac"], ".", '{"é":"🚀"}'.encode(), b'{"\\u00e9":"\\ud83d\\ude80"}\n'),
            (["--ascii-output"], ".", data, pretty),
            (["-aSc"], ".", data, sorted_obj + b"\n"),
            (["--ascii-output", "-r"], ".", snow, b'"\\u96ea"\n'),
            (["-aj"], ".", snow + b' "abc"', b'"\\u96ea""abc"'),
            (["-a", "--raw-output0"], ".", br'"x\u0000y"', b'"x\\u0000y"\0'),
            (["--seq", "-arcS"], ".", mixed, b'"\\u96ea"\n\x1e' + sorted_obj + b"\n"),
            (["--seq", "-acS"], ".", mixed, b'\x1e"\\u96ea"\n\x1e' + sorted_obj + b"\n"),
            (["-ac"], "tojson", snow, b'"\\"\\u96ea\\""\n'),
            (["-rc"], ".", snow, "雪\n".encode()),
            (["-c"], ".", snow, snow + b"\n"),
        ]:
            for program in filter(None, [self.program, self.jq]):
                with self.subTest(program=program, flags=flags, query=query):
                    p = run(program, [*flags, query], source)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""))
                    if source == data:
                        self.assertEqual(json.loads(p.stdout), obj)

    def test_ascii_output_formats(self):
        self.assertIn(b"-a, --ascii-output", run(self.program, ["--help"]).stdout)
        for fmt in ("yaml", "toml", "logfmt", "csv", "tsv"):
            with self.subTest(fmt=fmt):
                p = run(self.program, ["-a", "--to", fmt, "."], b"null")
                self.assertEqual((p.returncode, p.stdout), (2, b""))
                self.assertIn(b"--ascii-output", p.stderr)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "keep.yaml"
            path.write_bytes(b"unchanged")
            p = run(self.program, ["-a", "-o", str(path), "."], b"null")
            self.assertEqual((p.returncode, p.stdout), (2, b""))
            self.assertEqual(path.read_bytes(), b"unchanged")

    def test_ascii_group_output(self):
        rows = [{"k": i % 3, "v": "雪🚀\0\n" * 4, "d": {"✨": ["💡"]}} for i in range(100)]
        data = b"".join(json.dumps(r, ensure_ascii=False).encode() + b"\n" for r in rows)
        sums = ["".join(r["v"] for r in rows if r["k"] == k) for k in range(3)]
        objects = [{"🚀": s, "雪": rows[0]["d"]} for s in sums]
        for query, flags, values, end in [
            ('group_by(.k) | map({"🚀":(map(.v)|add),"雪":.[0].d})', ["-acS"], [objects], b"\n"),
            ("group_by(.k) | map(map(.v)|add) | .[]", ["-aj"], sums, b""),
            ("group_by(.k) | map(map(.v)|add) | .[]", ["-a", "--raw-output0"], sums, b"\0"),
        ]:
            want = b"".join(json.dumps(x, sort_keys=True, separators=(",", ":")).encode() + end
                            for x in values)
            args = ["-s", *flags, query]
            for program in filter(None, [self.program, self.jq]):
                with self.subTest(program=program, flags=flags):
                    p = run(program, args, data)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, want, b""))
            p = run(self.program, ["--max-group-bytes", "4096", "--group-stats", *args], data)
            self.assertEqual((p.returncode, p.stdout), (0, want))
            self.assertTrue(p.stdout.isascii())
            if values == [objects]:
                self.assertEqual(json.loads(p.stdout), objects)
            stats = json.loads(p.stderr)
            self.assertIs(stats["materialized"], False)
            self.assertIs(type(stats["spill_bytes"]), int)
            self.assertGreater(stats["spill_bytes"], 0)
            self.assertIs(type(stats["output_bytes"]), int)
            self.assertEqual(stats["output_bytes"], len(want))

    def test_in_place_output_conflict(self):
        # jaq 3.2.0 empties the conflicting input. Only run these cases on rjaq.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sub").mkdir()
            (root / "alias").symlink_to(".")
            a, b = root / "a.json", root / "b.json"
            a.write_bytes(b"1\n")
            b.write_bytes(b"2\n")
            a.chmod(0o640)
            b.chmod(0o604)
            for dest, inputs in [
                ("b.json", ["b.json"]),
                ("./b.json", ["a.json", "b.json"]),
                (str(b), ["a.json", "./b.json"]),
                ("sub/../b.json", ["b.json"]),
                ("alias/b.json", ["a.json", "b.json"]),
                ("b.json", ["a.json", "alias//./b.json"]),
            ]:
                with self.subTest(dest=dest, inputs=inputs):
                    plain = run(self.program, ["-ci", "-o", dest, ".+1", *inputs], cwd=tmp)
                    self.assertEqual((plain.returncode, plain.stdout), (2, b""))
                    p = run(self.program, ["--json-errors", "--in-place", "--output", dest,
                                           "debug | .+1", *inputs], cwd=tmp)
                    self.assertEqual((p.returncode, p.stdout), (2, b""))
                    self.assertEqual(len(p.stderr.splitlines()), 1)
                    event = json.loads(p.stderr)
                    self.assertEqual((event["kind"], event["category"], event["status"], event["file"]),
                                     ("diagnostic", "usage", 2, dest))
                    self.assertIn(dest, event["message"])
                    self.assertIn("--output", event["message"])
                    self.assertIn("--in-place", event["message"])
                    self.assertEqual(plain.stderr, ("Error: " + event["message"] + "\n").encode())
                    self.assertEqual((a.read_bytes(), b.read_bytes()), (b"1\n", b"2\n"))
                    self.assertEqual((a.stat().st_mode & 0o777, b.stat().st_mode & 0o777), (0o640, 0o604))
                    self.assertEqual(set(root.iterdir()), {a, b, root / "sub", root / "alias"})
                    self.assertEqual(list((root / "sub").iterdir()), [])

    def test_in_place_separate_output(self):
        for program in filter(None, [self.program, self.reference]):
            with tempfile.TemporaryDirectory() as tmp:
                source = Path(tmp, "data.json")
                dest = Path(tmp, "other", "data.json")
                dest.parent.mkdir()
                for kind in ["file", "hard link", "symlink"]:
                    with self.subTest(program=program, kind=kind):
                        source.write_bytes(b"1\n")
                        source.chmod(0o640)
                        if kind == "file":
                            dest.write_bytes(b"old")
                        elif kind == "hard link":
                            os.link(source, dest)
                        else:
                            dest.symlink_to(source)
                        p = run(program, ["-cio", dest, ".+1", source])
                        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))
                        self.assertEqual(source.read_bytes(), b"2\n")
                        self.assertEqual(source.stat().st_mode & 0o777, 0o640)
                        self.assertFalse(dest.is_symlink())
                        self.assertEqual(dest.read_bytes(), b"")
                        self.assertEqual(set(dest.parent.iterdir()), {dest})
                        dest.unlink()

    def test_calendar_limits_and_negative_epoch_seconds(self):
        # Preserve the pinned release observations separately from the
        # corrected upstream expectations in jqlang/jq's date tests.
        cases = [
            ("[-3,-2,-1,0,1 | gmtime | try mktime catch .]", None,
             [-3, -2, -1, 0, 1],
             [-3, "mktime not supported on this platform", "invalid gmtime representation", 0, 1]),
            ("gmtime | .[:6]", -0.5, [1969, 11, 31, 23, 59, 59.5], [1970, 0, 1, 0, 0, 0.5]),
            ("[todate,todateiso8601]", -0.25, ["1969-12-31T23:59:59Z"] * 2,
             ["1970-01-01T00:00:00Z"] * 2),
            ("fromdate | todate", "1970-01-01T00:00:60Z",
             "1970-01-01T00:00:59Z", "1970-01-01T00:01:00Z"),
            ("fromdate | todate", "0000-01-01T00:00:00Z",
             "0000-01-01T00:00:00Z", "0-01-01T00:00:00Z"),
            ("try fromdate catch .", "2023-02-29T00:00:00Z",
             'date "2023-02-29T00:00:00Z" is not a valid ISO 8601 datetime', 1677628800),
            ("map(try mktime catch .)",
             [[2015, 0, 1, 0, 0, 3000000000], [2100, 0, 1, 0, 0, -3000000000],
              [10000000000, 0, 1], [-5877985, 0, 2147625901]],
             [4420070400, 1102444800, "mktime requires parsed datetime inputs", 1420070400],
             [3567554047, 1954961152, 67768036160140800, -10870675200]),
        ]
        for query, data, expected, pinned in cases:
            for program, output in ((self.program, expected), (self.jq, pinned)):
                if not program:
                    continue
                with self.subTest(query=query, program=program):
                    result = run(program, ["-c", query], (json.dumps(data) + "\n").encode())
                    self.assertEqual((result.returncode, result.stdout, result.stderr),
                                     (0, (json.dumps(output, separators=(",", ":")) + "\n").encode(), b""))

    def test_opposite_booleans_have_the_same_containment_type(self):
        for query, data in (("contains(false)", b"true\n"), ("inside(true)", b"false\n")):
            with self.subTest(query=query):
                result = run(self.program, ["-c", query], data)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"false\n", b""))
                if self.jq:
                    # jq 1.8.2 compares its internal true and false tags.
                    ref = run(self.jq, ["-c", query], data)
                    self.assertEqual((ref.returncode, ref.stdout, ref.stderr), (
                        5, b"", b"jq: error (at <stdin>:1): boolean (true) and boolean (false) "
                        b"cannot have their containment checked\n",
                    ))

    def test_base64_padding_cannot_hide_another_payload(self):
        for query in ("@base64d", 'format("base64d")'):
            for encoded, old in [("YQ==YmM=", b"a\n"), ("=YWJj", b"\n"), ("YW=Jj", b"a\n")]:
                with self.subTest(query=query, encoded=encoded):
                    args = ["-r", query]
                    data = (json.dumps(encoded) + "\n").encode()
                    result = run(self.program, args, data)
                    self.assertEqual((result.returncode, result.stdout), (5, b""))
                    self.assertIn(b"is not valid base64 data", result.stderr)
                    # jq 1.8.2 silently drops the suffix before jqlang/jq#3730.
                    if self.jq:
                        ref = run(self.jq, args, data)
                        self.assertEqual((ref.returncode, ref.stdout, ref.stderr), (0, old, b""))
            # An incomplete UTF-8 sequence must not consume the ASCII byte after it.
            data = b'"6WE="\n'
            result = run(self.program, ["-r", query], data)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "�a\n".encode(), b""))
            if self.jq:
                ref = run(self.jq, ["-r", query], data)
                self.assertEqual((ref.returncode, ref.stdout, ref.stderr), (0, "�\n".encode(), b""))
        raw = run(self.program, ["-r", "decode_base64"], data)
        self.assertEqual((raw.returncode, raw.stdout, raw.stderr), (0, b"\xe9a\n", b""))

    def test_uri_escape_boundaries(self):
        cases = [
            ("%2f", b"/"), ("%2F", b"/"), ("%aB%00%FF", b"\xab\x00\xff"),
            ("%%2f", b"%/"), ("%2%41", b"%2A"),
            ("%", b"%"), ("%2", b"%2"), ("%g0", b"%g0"), ("%0g", b"%0g"),
            ("%E9%9B%AA%E5%B1%B1", "雪山".encode()),
        ]
        data = b"".join(json.dumps(text).encode() + b"\n" for text, _ in cases)
        expected = b"".join(decoded + b"\n" for _, decoded in cases)
        p = run(self.program, ["-r", "decode_uri"], data)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""))
        wire = b'"%2f"\n"abc%"\n"a+b%00"\n"%ff"\n"%E9%9B%AA"\n"%ed%a0%80"\n'
        for query in ("@urid", 'format("urid")'):
            with self.subTest(query=query):
                args = ["-r", query]
                p = run(self.program, args, wire)
                self.assertEqual((p.returncode, p.stdout), (5, "/\na+b\0\n雪\n".encode()))
                self.assertEqual(p.stderr.count(b"is not a valid uri encoding"), 3)
                if self.jq:
                    ref = run(self.jq, args, wire)
                    self.assertEqual((p.returncode, p.stdout, p.stderr),
                                     (ref.returncode, ref.stdout, ref.stderr))

    def test_global_empty_patterns_advance_to_the_next_code_point(self):
        # jq 1.8.2 increments a byte inside non-ASCII text. Retain that
        # observation separately from the fixed upstream expectation.
        query = '[match(""; "g") | .offset]'
        data = '"aé€🚀b"\n'.encode()
        for program, expected in ((self.program, b"[0,1,2,3,4,5]\n"),
                                  (self.jq, b"[0,1,2,2,3,3,3,4,4,4,4,5]\n")):
            if program:
                p = run(program, ["-c", query], data)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""))

    def test_empty_string_replacements_step_over_whole_characters(self):
        data = '"aé"\n'.encode()
        for program, text in ((self.program, '"-a-é-"\n'), (self.jq, '"-a-é--"\n')):
            if program:
                p = run(program, ["-c", 'gsub(""; "-")'], data)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, text.encode(), b""))

    def test_numeric_strings_do_not_expand_exponents_or_emit_invalid_json(self):
        def bounded():
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            resource.setrlimit(resource.RLIMIT_AS, (320 << 20, 320 << 20))

        numbers = ["+.5", "+5.43", "007.00", "-0", "1.", "1e-999999999", "1e999999999",
                   "1e1000000000", "-1e-999999999999999999999999", "-00.00E+07", "+nan"]
        data = (json.dumps(numbers) + "\n").encode()
        want = (b'[0.5,5.43,7.00,-0,1,1E-999999999,1E+999999999,1.7976931348623157e+308,'
                b'-0E-1147483646,-0E+5,null]\n')
        for query in ("map(tonumber)", "[.[] | tonumber]"):
            for program in filter(None, (self.program, self.jq)):
                with self.subTest(query=query, program=program):
                    p = subprocess.run([program, "-c", query], input=data, capture_output=True,
                                       timeout=5, preexec_fn=bounded)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, want, b""))
                    decoded = json.loads(p.stdout, parse_float=str, parse_int=str, parse_constant=invalid_constant)
                    self.assertEqual(len(decoded), len(numbers))

    def test_delimited_identifier_types(self):
        row = b'["-042","042","true",""]\n'
        strings = b'[["-042","042","true",""],["string","string","string","string"]]\n'
        for fmt, wire, decoded, reference in [
            ("tsv", b'-042\t042\ttrue\t\n',
             b'[[-42,42,true,null],["number","number","boolean","null"]]\n',
             b'[["-042",42,true,null],["string","number","boolean","null"]]\n'),
            ("csv", b'"-042","042","true",""\n', strings, strings),
        ]:
            if self.jq:
                with self.subTest(program=self.jq, fmt=fmt):
                    p = run(self.jq, ["-r", "@" + fmt], row)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, wire, b""))
            for program, want in [(self.program, decoded), (self.reference, reference)]:
                if not program:
                    continue
                with self.subTest(program=program, fmt=fmt):
                    encoded = run(program, ["-r", "to" + fmt], row)
                    self.assertEqual((encoded.returncode, encoded.stdout, encoded.stderr), (0, wire, b""))
                    p = run(program, ["-c", "--from", fmt, "[., map(type)]"], encoded.stdout)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, want, b""))
                    p = run(program, ["-c", f"to{fmt} | from{fmt} | [., map(type)]"], row)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, want, b""))

    def test_dynamic_formatter(self):
        for name, data, want in [
            ("text", b'"hello"', b'"hello"\n'),
            ("json", b'{"x":1}', b'"{\\"x\\":1}"\n'),
            ("csv", b'["a",2]', b'"\\"a\\",2"\n'),
            ("tsv", b'["a",2]', b'"a\\t2"\n'),
            ("html", b'"a b&"', b'"a b&amp;"\n'),
            ("uri", b'"a b&"', b'"a%20b%26"\n'),
            ("urid", b'"a%20b"', b'"a b"\n'),
            ("sh", b'"foo"', b'"\'foo\'"\n'),
            ("base64", b'"f"', b'"Zg=="\n'),
            ("base64d", b'"Zg=="', b'"f"\n'),
            ("uri", '"雪"'.encode(), b'"%E9%9B%AA"\n'),
        ]:
            for program in filter(None, [self.program, self.jq]):
                for args in (["@" + name], ["--arg", "fmt", name, "format($fmt)"]):
                    with self.subTest(program=program, name=name, args=args):
                        p = run(program, ["-c", *args], data)
                        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, want, b""))

        # The static rjaq formatters preserve NUL where jq 1.8.2 emits a literal \0.
        for name, data, expected in [
            ("html", br'"a\u0000z"', "a\0z"),
            ("sh", br'"a\u0000z"', "'a\0z'"),
            ("csv", br'["a\u0000z"]', '"a\0z"'),
        ]:
            want = json.dumps(expected).encode() + b"\n"
            for query in ("@" + name, f'format("{name}")'):
                with self.subTest(query=query, data=data):
                    p = run(self.program, ["-c", query], data)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, want, b""))

        for program in filter(None, [self.program, self.jq]):
            for query, want in [
                ('format("uri","html")', b'"a%20b%26"\n"a b&amp;"\n'),
                ('format("uri","uri")', b'"a%20b%26"\n"a%20b%26"\n'),
                ('format(empty)', b''),
                ('first(format("text",error("late")))', b'"a b&"\n'),
                ('def format(f): 4; format(error)', b'4\n'),
                ('try format("htmld") catch .', b'"htmld is not a valid format"\n'),
                ('try format(false) catch .', b'"boolean (false) is not a valid format"\n'),
            ]:
                with self.subTest(program=program, query=query):
                    p = run(program, ["-c", query], b'"a b&"')
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, want, b""))
            for query, code, output, message in [
                ('format("uri","unknown")', 5, b'"a%20b%26"\n', b'unknown is not a valid format'),
                ('format("@uri")', 5, b'', b'not a valid format'),
                ('format(1)', 5, b'', b'not a valid format'),
                ('format', 3, b'', b'format/0'),
                ('format("text";0)', 3, b'', b'format/2'),
            ]:
                with self.subTest(program=program, query=query):
                    p = run(program, ["-c", query], b'"a b&"')
                    self.assertEqual((p.returncode, p.stdout), (code, output))
                    self.assertIn(message, p.stderr)

    def test_in_place_lookup_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp, "a.json")
            source.write_bytes(b"1\n")
            missing = Path(tmp, "missing", "a.json")
            absent = Path(tmp, "absent.json")
            for dest, src, failed in [(missing, source, missing), (source, missing, missing),
                                      (missing, missing, missing), (absent, absent, absent)]:
                with self.subTest(dest=dest, src=src):
                    p = run(self.program, ["--json-errors", "-io", dest, ".", src])
                    self.assertEqual((p.returncode, p.stdout), (2, b""))
                    event = json.loads(p.stderr)
                    self.assertEqual((event["category"], event["file"]), ("io", str(failed)))
                    self.assertEqual(source.read_bytes(), b"1\n")
                    self.assertEqual(set(source.parent.iterdir()), {source})

    def test_removed_repl_never_reads_input_or_writes_history(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
                os.environ, {"XDG_CACHE_HOME": tmp, "HOME": tmp}):
            history = Path(tmp, "jaq-history")
            history.write_bytes(b"saved\n")
            for flags in ([], ["--check"], ["--explain"]):
                p = self.run_unread([*flags, "-n", "repl"], b"queued\n", cwd=tmp)
                self.assertEqual((p.returncode, p.stdout), (3, b""), flags)
                self.assertIn(b"repl/0", p.stderr)
            self.assertEqual(history.read_bytes(), b"saved\n")
            self.assertEqual(list(Path(tmp).iterdir()), [history])
        p = run(self.program, ["-nc", "def repl: 7; repl"])
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"7\n", b""))
        self.assertNotIn("repl/0", json.loads(run(self.program, ["-nc", "builtins"]).stdout))

    def test_removed_cbor_is_rejected_before_io(self):
        self.check_removed_format("cbor", ["cbor"])

    def test_removed_xml_is_rejected_before_io(self):
        self.check_removed_format("xml", ["xml", "xhtml"])

    def check_removed_format(self, codec, extensions):
        self.assertNotIn(codec.encode(), run(self.program, ["--help"]).stdout.lower())
        self.assertNotIn(codec.encode(), run(self.program, ["--capabilities"]).stdout.lower())
        for flag in ("--from", "--to"):
            for mode in ([], ["--check"], ["--explain"]):
                p = self.run_unread([*mode, flag, codec, "."], b"no input")
                self.assertEqual((p.returncode, p.stdout), (2, b""), p)
                self.assertIn(b"unknown format", p.stderr)
        for name in ("from" + codec, "to" + codec):
            p = self.run_unread(["--check", name], b"no input")
            self.assertEqual((p.returncode, p.stdout), (3, b""), p)
            self.assertIn(name.encode(), p.stderr)
        with tempfile.TemporaryDirectory() as root:
            for ext in extensions:
                path = Path(root) / ("data." + ext)
                path.write_bytes(b"42")
                p = self.run_unread(["--explain", ".", path], b"no input")
                self.assertEqual(p.returncode, 0)
                self.assertEqual(json.loads(p.stdout)["format"], "json")
                self.assertEqual(run(self.program, ["-c", ".", path]).stdout, b"42\n")
                p = self.run_unread(["--to", codec, "-o", path, "."], b"no input")
                self.assertEqual((p.returncode, p.stdout, path.read_bytes()), (2, b"", b"42"))
    def test_toml_file_rejects_multiple_results(self):
        direct = "select(.port) | {port}"
        plan = run(self.program, ["--explain", "--to", "toml", direct])
        self.assertEqual((plan.returncode, plan.stderr), (0, b""))
        self.assertEqual(json.loads(plan.stdout)["plan"], "direct")
        db, port = b'{"db":{"host":"local"}}\n', b'{"port":443}\n'
        message = "cannot write multiple results to a TOML file"
        for dest, args, data in [
            ("out", ["--to", "toml", "-o", "out", "."], db + port),
            ("out.toml", ["-o", "out.toml", "."], port + db),
            ("out.toml", ["-o", "out.toml", direct], port + port),
            ("out.toml", ["-o", "out.toml", ".", "a.json", "b.json"], b""),
            ("out.toml", ["-o", "out.toml", "{}, ."], port),
            ("out.toml", ["-o", "out.toml", "., {}"], port),
            ("out.toml", ["-o", "out.toml", "{}, {}"], port),
            # Reject the second result before the encoder can reject null.
            ("out.toml", ["-o", "out.toml", "., null"], port),
        ]:
            for flags in ([], ["--json-errors"]):
                for exists in (False, True):
                    with self.subTest(args=args, flags=flags, exists=exists), tempfile.TemporaryDirectory() as tmp:
                        root = Path(tmp)
                        files = {"a.json": db, "b.json": port}
                        if exists:
                            files[dest] = b"keep = true\n"
                        for name, content in files.items():
                            (root / name).write_bytes(content)
                        p = run(self.program, [*flags, *args], data, cwd=tmp)
                        self.assertEqual((p.returncode, p.stdout), (2, b""))
                        if flags:
                            self.assertEqual(json.loads(p.stderr), dict(kind="diagnostic", category="io",
                                status=2, file=dest, message=message))
                        else:
                            self.assertEqual(p.stderr, f"Error: {dest}: {message}\n".encode())
                        self.assertEqual({f.name: f.read_bytes() for f in root.iterdir()}, files)

    def test_toml_in_place_results_are_per_file(self):
        names = ["a.toml", "b.toml", "c.toml"]
        for flags in ([], ["--json-errors"]):
            with self.subTest(flags=flags), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                for i, name in enumerate(names, 1):
                    (root / name).write_text(f"n = {i}\n")
                args = [*flags, "--to", "toml", "-i"]
                query = "if .n == 2 then ., . else .n += 10 end"
                p = run(self.program, [*args, query, *names], cwd=tmp)
                self.assertEqual((p.returncode, p.stdout), (2, b""))
                if flags:
                    self.assertEqual(json.loads(p.stderr), dict(kind="diagnostic", category="io",
                        status=2, file="b.toml", message="cannot write multiple results to a TOML file"))
                else:
                    self.assertEqual(p.stderr, b"Error: b.toml: cannot write multiple results to a TOML file\n")
                self.assertEqual({f.name: f.read_bytes() for f in root.iterdir()},
                                 {"a.toml": b"n = 11\n", "b.toml": b"n = 2\n", "c.toml": b"n = 3\n"})
                p = run(self.program, [*args, ".n += 1", *names], cwd=tmp)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))
                self.assertEqual([(root / name).read_bytes() for name in names],
                                 [b"n = 12\n", b"n = 3\n", b"n = 4\n"])

    def test_toml_file_result_controls(self):
        data = b'{"a":1}\n{"b":2}\n'
        text = b"a = 1\nb = 2\n"
        for args in (["--to", "toml", "."], ["--to", "toml", "-i", "."], ["-j", "totoml"]):
            p = run(self.program, args, data)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, text, b""))
        for args, code, expected in [
            (["-s", "add"], 0, text),
            (["empty"], 4, b""),
            (["-n", "{}"], 0, b""),
            (["select(.b)"], 0, b"b = 2\n"),
            (["--to", "json", "-c", "."], 0, data),
        ]:
            with self.subTest(args=args), tempfile.TemporaryDirectory() as tmp:
                p = run(self.program, ["-e", "-o", "out.toml", *args], data, cwd=tmp)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (code, b"", b""))
                self.assertEqual(Path(tmp, "out.toml").read_bytes(), expected)

    def test_output_failure_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "out").mkdir()
            files = {"a.json": b"1\n", "b.json": b"2\n", "bad.json": b"2\n[1,]",
                     "keep.json": b"original\n"}
            for name, data in files.items():
                (root / name).write_bytes(data)

            def check(dest, inputs, *, query=".", data=b"", failed_input=None, category="io", code=2, **position):
                args = ["-c", "-o", dest, query, *inputs]
                plain = run(self.program, args, data, cwd=tmp)
                structured = run(self.program, ["--json-errors", *args], data, cwd=tmp)
                for result in (plain, structured):
                    self.assertEqual((result.returncode, result.stdout), (code, b""))
                self.assertEqual(len(structured.stderr.splitlines()), 1)
                event = json.loads(structured.stderr)
                message = event.pop("message")
                self.assertTrue(message)
                if category == "input":
                    self.assertEqual(event.pop("code"), "invalid_input")
                self.assertEqual(event, dict(kind="diagnostic", file=failed_input or dest,
                                             category=category, status=code, **position))
                prefix = f"{failed_input}: " if failed_input and inputs else ""
                self.assertEqual(plain.stderr, f"Error: {prefix}{message}\n".encode())
                self.assertEqual({p.name for p in root.iterdir()}, {*files, "out"})
                self.assertEqual(list((root / "out").iterdir()), [])
                for name, contents in files.items():
                    self.assertEqual((root / name).read_bytes(), contents)

            # Staging succeeds beside a directory, then the final rename fails.
            for inputs in [[], ["a.json"], ["a.json", "b.json"]]:
                with self.subTest(inputs=inputs):
                    check("./out", inputs, data=b"1\n")
            check("./out", ["bad.json"], query="try input catch empty")
            check("missing/out", ["a.json"])
            check("keep.json", ["a.json", "missing.json"], failed_input="missing.json")
            check("keep.json", ["a.json", "out"], failed_input="out")
            check("keep.json", ["a.json", "bad.json"], failed_input="bad.json",
                  category="input", code=5, line=2, byte=3)
            check("keep.json", [], data=files["bad.json"], failed_input="<stdin>",
                  category="input", code=5, line=2, byte=3)
            check("keep.json", ["a.json", "b.json"], query='if . == 2 then error("stop") else . end',
                  failed_input="b.json", category="evaluation", code=5)

    def test_failed_in_place_stages_preserve_the_directory_entry(self):
        def limit_file():
            # The first output reaches the staging file. The buffered second
            # record cannot be flushed. Keep diagnostics on a pipe.
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (2, 2))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "log.json"
            source.touch(mode=0o640)
            alias = root / "link.json"
            alias.symlink_to(source.name)
            os.link(source, root / "other.json")
            (root / ".rjaq-in-sentinel.tmp").write_bytes(b"keep")

            def snapshot():
                return {p.name: (p.lstat().st_ino, p.lstat().st_mode, p.lstat().st_nlink,
                                 p.lstat().st_mtime_ns, p.read_bytes()) for p in root.iterdir()}

            for query, data, args, status, prepare in [
                (".+1", b"1\n{", [], 5, None),
                ("2/.", b"1\n0\n3\n", [], 5, None),
                (".+1", b"1\n2\n", ["--max-output-bytes", "2"], 5, None),
                ('if .==2 then "abort" | halt_error(7) else . end', b"1\n2\n", [], 7, None),
                (".+1", b"1\n2\n", [], 2, limit_file),
            ]:
                for target in [source, alias]:
                    with self.subTest(query=query, args=args, target=target.name):
                        source.write_bytes(data)
                        before = snapshot()
                        p = subprocess.run([self.program, "-ci", *args, query, target],
                                           input=b"", capture_output=True, timeout=10, preexec_fn=prepare)
                        self.assertEqual((p.returncode, p.stdout), (status, b""), p.stderr)
                        self.assertTrue(p.stderr)
                        self.assertEqual(snapshot(), before)

    def test_in_place_commit_is_per_file_and_precedes_exit_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b, c = [Path(tmp, name) for name in ("a", "b", "c")]
            for path, data in [(a, b"1\n"), (b, b"1\n0\n"), (c, b"1\n")]:
                path.write_bytes(data)
                path.chmod(0o640)
            original = b.stat().st_ino
            p = run(self.program, ["-ci", "2/.", a, b, c])
            self.assertEqual((p.returncode, p.stdout), (5, b""))
            self.assertEqual([f.read_bytes() for f in (a, b, c)], [b"2\n", b"1\n0\n", b"1\n"])
            self.assertEqual(b.stat().st_ino, original)
            for query, code, output in [("false", 1, b"false\n"), ("null", 1, b"null\n"), ("empty", 4, b"")]:
                a.write_bytes(b"42\n")
                p = run(self.program, ["-cei", query, a])
                self.assertEqual((p.returncode, p.stdout, p.stderr), (code, b"", b""))
                self.assertEqual(a.read_bytes(), output)
                self.assertEqual(a.stat().st_mode & 0o777, 0o640)
            self.assertEqual(set(Path(tmp).iterdir()), {a, b, c})

    def test_output_write_diagnostics(self):
        program = os.path.abspath(self.program) if os.path.dirname(self.program) else self.program
        dest = "./out.json"
        expected = b"1\n123456\n"

        def check(query, records, stdin, exists, limit):
            def limited():
                # Only the child writing the staged file gets the byte limit.
                signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
                resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))

            files = {} if stdin else dict(zip(("a.json", "b.json"), records))
            args = ["-c", "-o", dest, query, *files]
            if exists:
                files["out.json"] = b"KEEP\n"
            if limit == len(expected):
                after = {**files, "out.json": expected}
            else:
                after = files
            for flags in ([], ["--json-errors"]):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    for name, data in files.items():
                        (root / name).write_bytes(data)
                    p = subprocess.run([program, *flags, *args], cwd=tmp, preexec_fn=limited,
                                       input=b"".join(records) if stdin else b"",
                                       capture_output=True, timeout=10)
                    self.assertEqual({f.name: f.read_bytes() for f in root.iterdir()}, after)
                    self.assertEqual(p.stdout, b"")
                    if limit == len(expected):
                        self.assertEqual((p.returncode, p.stderr), (0, b""))
                        continue
                    self.assertEqual(p.returncode, 2)
                    self.assertEqual(len(p.stderr.splitlines()), 1)
                    if not flags:
                        plain = p.stderr
                        continue
                    event = json.loads(p.stderr)
                    message = event.pop("message")
                    self.assertTrue(message)
                    self.assertIs(type(event["status"]), int)
                    self.assertEqual(event, dict(kind="diagnostic", category="io", status=2, file=dest))
                    prefix = "" if stdin else ("a.json: " if limit == 0 else "b.json: ")
                    self.assertEqual(plain, f"Error: {prefix}{message}\n".encode())

        for query, records in [(".a", (b'{"a":1}\n', b'{"a":123456}\n')), (".", (b"1\n", b"123456\n"))]:
            for stdin in (False, True):
                for exists in (False, True):
                    for limit in (0, 7, len(expected)):
                        with self.subTest(query=query, stdin=stdin, exists=exists, limit=limit):
                            check(query, records, stdin, exists, limit)

    def test_sequence_file_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp, "x" * 250 + ".json")
            dest = Path(tmp, ".csv")
            data = b'\x1e"::7::"\n\x1e"::false::"\n'
            source.write_bytes(data)
            source.chmod(0o640)
            query = 'trimstr("::") | totype(isnumber; error("unexpected value"))'
            p = run(self.program, ["--seq", "-ci", query, source])
            self.assertEqual((p.returncode, p.stdout), (5, b""))
            self.assertIn(b"unexpected value", p.stderr)
            self.assertEqual(source.read_bytes(), data)

            query = 'trimstr("::") | totype(isnumber; null)'
            for args, target in [(["-o", dest], dest), (["-i"], source)]:
                with self.subTest(args=args):
                    p = run(self.program, ["--seq", "-c", *args, query, source])
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))
                    self.assertEqual(target.read_bytes(), b"\x1e7\n\x1enull\n")
            self.assertEqual(source.stat().st_mode & 0o777, 0o640)
            self.assertEqual(set(source.parent.iterdir()), {source, dest})

    def test_stream_index(self):
        # Fixed expectations also run without the jq 1.8.2 oracle.
        rows = b'[{"id":"a"},{"id":"b"}]'
        index = b'{"a":{"id":"a"},"b":{"id":"b"}}\n'
        wide = {str(i): i for i in range(34)}
        wide["0"] = 100
        for program in filter(None, [self.program, self.jq]):
            for query, data, want in [
                ('INDEX(.id)', rows, index),
                ('INDEX(.[]; .id)', rows, index),
                ('INDEX(.id)', b'{"one":{"id":"a"},"two":{"id":"b"}}', index),
                ('INDEX(empty)', rows, b'{}\n'),
                ('INDEX(empty; .)', b'null', b'{}\n'),
                ('INDEX(.id)', b'[{"id":7},{"id":"7","n":2}]', b'{"7":{"id":"7","n":2}}\n'),
                ('INDEX(.[]; .id, "all")', rows,
                 b'{"a":{"id":"a"},"all":{"id":"b"},"b":{"id":"b"}}\n'),
                ('INDEX(. ; null,true,false,2,[1],{a:0})', b'2',
                 b'{"null":2,"true":2,"false":2,"2":2,"[1]":2,"{\\"a\\":0}":2}\n'),
                ('INDEX(range(34),100; .%100)', b'null',
                 (json.dumps(wide, separators=(",", ":")) + "\n").encode()),
                ('INDEX(inputs; .id)', b'null {"id":"a"} {"id":"b"}', index),
                ('def INDEX(f): 8; INDEX(error)', rows, b'8\n'),
                ('index("b")', b'"abc"', b'1\n'),
            ]:
                with self.subTest(program=program, query=query, data=data):
                    p = run(program, ["-c", query], data)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, want, b""))
            for query, status, message in [
                ('INDEX(.)', 5, None),
                ('INDEX(1,error("late");.)', 5, b'late'),
                ('INDEX(1,2; .,error("key"))', 5, b'key'),
                ('INDEX', 3, b'INDEX/0'),
                ('INDEX(1;2;3)', 3, b'INDEX/3'),
            ]:
                with self.subTest(program=program, query=query):
                    p = run(program, ["-c", query], b'null')
                    self.assertEqual((p.returncode, p.stdout), (status, b""))
                    self.assertTrue(p.stderr)
                    if message:
                        self.assertIn(message, p.stderr)

    def run_unread(self, args, data, *, cwd=None):
        """Keep the writer open through exit and check that no input was consumed."""
        program = os.path.abspath(self.program) if os.path.dirname(self.program) else self.program
        reader, writer = os.pipe()
        with os.fdopen(reader, "rb") as source:
            with os.fdopen(writer, "wb", buffering=0) as producer:
                producer.write(data)
                p = subprocess.run([program, *args], cwd=cwd, stdin=source, capture_output=True, timeout=5)
            self.assertEqual(source.read(), data, args)
        return p

    def test_retired_threads_fail_before_reading_or_planning(self):
        data = b'{"private":'
        for args in (["--threads"], ["--threads=2"], ["-t", "2"], ["--threads", "1", "."],
                     ["--threads", "8", "--explain", "."]):
            p = self.run_unread(["--json-errors", *args], data)
            self.assertEqual((p.returncode, p.stdout), (2, b""), args)
            self.assertEqual(json.loads(p.stderr)["category"], "usage", args)

        with tempfile.TemporaryDirectory() as tmp:
            os.mkfifo(Path(tmp) / "pipe.jsonl")
            args = ["--explain", ".n", "pipe.jsonl"]
            before = self.run_unread(args, data, cwd=tmp)
            self.assertEqual((before.returncode, before.stderr), (0, b""))
            self.assertNotIn("threads", json.loads(before.stdout))
        inventory = self.run_unread(["--capabilities"], data)
        self.assertEqual(inventory.returncode, 0)
        self.assertNotIn("--threads", json.loads(inventory.stdout)["options"])
    def test_startup_under_process_limits(self):
        caps = (resource.RLIMIT_AS, resource.RLIMIT_DATA)

        def limits():
            return [resource.getrlimit(cap) for cap in (*caps, resource.RLIMIT_CORE)]

        before = limits()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "threshold.jsonl"
            path.write_bytes(b'{"n":3}\n' * 8192)
            request = ["-Mc", ".n", path]
            # Inherit the control limits (normally unlimited). Lower only one
            # soft limit per child, never relaxing a tighter limit from the host.
            cases = [(None, None)] + [(cap, mib) for cap in caps for mib in (256, 280, 310)]
            for cap, mib in cases:
                def limit():
                    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
                    if cap is not None:
                        soft, hard = resource.getrlimit(cap)
                        size = mib << 20
                        if soft == resource.RLIM_INFINITY or soft > size:
                            resource.setrlimit(cap, (size, hard))

                def invoke(args, data=b""):
                    p = subprocess.run([self.program, *args], input=data, preexec_fn=limit,
                                       capture_output=True, timeout=10)
                    return p.returncode, p.stdout, p.stderr

                with self.subTest(cap=cap, mib=mib):
                    status, version, stderr = invoke(["--version"])
                    self.assertEqual((status, stderr), (0, b""))
                    self.assertRegex(version, rb"^rjaq \d+\.\d+\.\d+\n\Z")
                    self.assertEqual(invoke(["-c", ".n"], b'{"n":42}\n'), (0, b"42\n", b""))
                    status, stdout, stderr = invoke(["--json-errors", ".n"], b'{bad}\n')
                    self.assertEqual((status, stdout), (5, b""))
                    error = json.loads(stderr)
                    self.assertEqual((error["kind"], error["code"], error["status"]),
                                     ("diagnostic", "invalid_input", 5))
                    if cap is not None:
                        status, stdout, stderr = invoke(["--explain", *request])
                        self.assertEqual((status, stderr), (0, b""))
                        self.assertNotIn("threads", json.loads(stdout))
                    self.assertEqual(invoke(request), (0, b"3\n" * 8192, b""))
        self.assertEqual(limits(), before)

    def test_join_and_json_order_are_independent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tiny.jsonl"
            path.write_bytes('{"n":"a"}\n{"n":0}\n{"n":"雪"}\n'.encode())
            for args, want in [
                (["--to", "json", "-j"], '"a"0"雪"'),
                (["-j", "--to", "json"], '"a"0"雪"'),
                (["--to", "json"], '"a"\n0\n"雪"\n'),
                (["-j"], "a0雪"),
            ]:
                p = run(self.program, [*args, ".n", path])
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, want.encode(), b""), args)

    def test_row_limit_preflight_and_discovery(self):
        for args in (["--max-row-bytes"], ["--max-row-bytes", "5", "--run-tests"],
                     *[["--max-row-bytes", x, "--from", "csv", "."] for x in
                       ("", "0", "-1", "1.5", "5k", "18446744073709551616")]):
            p = self.run_unread(["--json-errors", *args], b"7,abc\n")
            self.assertEqual((p.returncode, p.stdout), (2, b""))
            self.assertEqual(json.loads(p.stderr)["category"], "usage")
        limit = ["--json-errors", "--max-row-bytes", "5"]
        for flags in ([], ["--check"], ["--explain"]):
            for fmt in ("json", "raw", "raw0", "logfmt", "toml", "yaml", "yaml-stream"):
                p = self.run_unread([*limit, *flags, "--from", fmt, "-n", "inputs"], b"keep")
                self.assertEqual((p.returncode, p.stdout), (2, b""))
                # Reject the row limit on a recognized format. An unknown format also exits 2.
                self.assertEqual(json.loads(p.stderr), dict(kind="diagnostic", file="<stdin>",
                    category="usage", status=2, message="--max-row-bytes requires CSV or TSV input"))
            p = self.run_unread([*limit, *flags, ".", "missing.csv", "later.json"], b"keep")
            self.assertEqual((p.returncode, p.stdout), (2, b""))
            self.assertEqual(json.loads(p.stderr)["file"], "later.json")
        for flag in ("--check", "--explain"):
            p = self.run_unread([*limit, flag, "--from", "csv", ".[0]"], b"7,abc\n")
            self.assertEqual((p.returncode, p.stderr), (0, b""))
            if flag == "--explain":
                self.assertEqual(json.loads(p.stdout)["max_row_bytes"], 5)
            else:
                self.assertEqual(p.stdout, b"")

    def test_row_limit_record_coordinates_and_lazy_consumers(self):
        for fmt, first, late, line in [
            ("csv", b'0,"a"\r\n', b"7,abcz", 2),
            ("csv", b'0,"\n"\n', b'7,"a\nz', 3),
            ("tsv", b"0\ta\\n\r\n", b"7\tabcz", 2),
        ]:
            for flags, query, output in [
                ("-c", ".[0]", b"0\n"), ("-c", "length", b"2\n"),
                ("-c", ".[0] | .", b"0\n"), ("-nc", "inputs | .[0]", b"0\n"),
                ("-nc", "input[0], input[0]", b"0\n"),
                ("-cs", ".", b""), ("-ncs", "input", b""),
            ]:
                args = ["--json-errors", "--max-row-bytes", "5", "--from", fmt, flags, query]
                with self.subTest(fmt=fmt, query=query, line=line):
                    p = run(self.program, args, first + late)
                    self.assertEqual((p.returncode, p.stdout), (5, output))
                    event = json.loads(p.stderr)
                    self.assertEqual(event, dict(kind="diagnostic", category="input", code="invalid_input",
                        status=5, file="<stdin>", line=line, byte=5,
                        message=f"input starting at line {line}: --max-row-bytes 5 exceeded at byte offset 5"))
            args = ["--json-errors", "--max-row-bytes", "5", "--from", fmt, "-nc"]
            p = run(self.program, [*args, "input[0]"], first + late)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"0\n", b""))
            p = run(self.program, [*args, "(try input catch null), inputs"], b"abcdef\n1\n")
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"null\n", b""))
            p = run(self.program, [*args, 'try input catch error("other")'], late)
            event = json.loads(p.stderr)
            self.assertEqual((p.returncode, p.stdout, event["category"]), (5, b"", "evaluation"))
            self.assertTrue(event.keys().isdisjoint({"line", "byte", "code"}))

    def test_row_limit_without_eof(self):
        for fmt, sep in (("csv", b","), ("tsv", b"\t")):
            for query, first in ((".[0]", b"0\n"), ("length", b"2\n")):
                args = [self.program, "--json-errors", "--max-row-bytes", "5", "--from", fmt, "-c", query]
                with self.subTest(fmt=fmt, query=query), subprocess.Popen(
                    args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                ) as p:
                    try:
                        p.stdin.write(b"0" + sep + b"ok\n7" + sep + b"abcz")
                        p.stdin.flush()
                        self.assertEqual(p.wait(timeout=5), 5)
                        self.assertEqual(p.stdout.read(), first)
                        error = json.loads(p.stderr.read())
                        self.assertEqual((error["line"], error["byte"]), (2, 5))
                    finally:
                        if p.poll() is None:
                            p.kill()
        args = [self.program, "--max-row-bytes", "5", "--from", "csv", "-c", ".[0]"]
        with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
            try:
                p.stdin.write(b"7,abc\r")
                p.stdin.flush()
                self.assertFalse(select.select([p.stdout], [], [], 0.1)[0])
                p.stdin.write(b"\n")
                p.stdin.flush()
                self.assertTrue(select.select([p.stdout], [], [], 5)[0])
                self.assertEqual(os.read(p.stdout.fileno(), 64), b"7\n")
                self.assertEqual(p.communicate(timeout=5), (b"", b""))
                self.assertEqual(p.returncode, 0)
            finally:
                if p.poll() is None:
                    p.kill()

    def test_row_limit_atomic_files_and_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp, "x.csv")
            src.write_bytes(b"0,ok\n7,abcz\n")
            dest = Path(tmp, "y.json")
            dest.write_bytes(b"unchanged\n")
            flags = ["--json-errors", "--max-row-bytes", "5", "-c"]
            for mode in (["-i"], ["-o", dest.name]):
                p = run(self.program, [*flags, *mode, ".[0]", src.name], cwd=tmp)
                self.assertEqual((p.returncode, p.stdout), (5, b""))
                event = json.loads(p.stderr)
                self.assertEqual((event["file"], event["line"], event["byte"]), (src.name, 2, 5))
            p = run(self.program, [*flags, "-i", ".[0]", src.name, dest.name], cwd=tmp)
            self.assertEqual((p.returncode, p.stdout, json.loads(p.stderr)["file"]), (2, b"", dest.name))
            self.assertEqual(src.read_bytes(), b"0,ok\n7,abcz\n")
            self.assertEqual(dest.read_bytes(), b"unchanged\n")
            self.assertEqual(set(Path(tmp).iterdir()), {src, dest})
            folder = Path(tmp, "dir.csv")
            folder.mkdir()
            for mode, query in [("-c", "length"), ("-c", "."), ("-nc", "inputs"), ("-cs", ".")]:
                p = run(self.program, [*flags, mode, query, folder.name], cwd=tmp)
                event = json.loads(p.stderr)
                self.assertEqual((p.returncode, event["category"], event["file"]), (2, "io", folder.name))
                self.assertTrue(event.keys().isdisjoint({"line", "byte", "code"}))

            def constrain():
                resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
                resource.setrlimit(resource.RLIMIT_AS, (320 << 20, 320 << 20))

            # A sparse unfinished field is larger than the process budget.
            with src.open("wb") as f:
                f.write(b'7,"')
                f.truncate(512 << 20)
            for query in ("length", ".[0]", ".[1]", "."):
                p = subprocess.run([self.program, *flags, query, src], capture_output=True,
                                   stdin=subprocess.DEVNULL, preexec_fn=constrain, timeout=5)
                self.assertEqual((p.returncode, p.stdout), (5, b""))
                self.assertEqual(json.loads(p.stderr)["byte"], 5)


    def test_shape_counts_paths_types_and_occurrences_without_samples(self):
        records = [
            {"a.b": None, "a": {"b": 1}, "rows": [{"x": "private"}, {"x": None}]},
            {"a.b": False, "a": {}, "rows": [{"x": "secret"}, {}]},
            {"rows": [], "": [], "pr": [[], [True, 1]]},
        ]
        data = b"".join(json.dumps(row).encode() + b"\n" for row in records)
        p = run(self.program, ["--shape", "-c"], data)
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        rows = [json.loads(line) for line in p.stdout.splitlines()]
        self.assertEqual(rows, [dict(path=path, type=kind, count=n) for path, kind, n in [
            ([], "object", 3), (["a.b"], "null", 1), (["a.b"], "boolean", 1),
            (["a"], "object", 2), (["a", "b"], "number", 1), (["rows"], "array", 3),
            (["rows", None], "object", 4), (["rows", None, "x"], "string", 2),
            (["rows", None, "x"], "null", 1), ([""], "array", 1), (["pr"], "array", 1),
            (["pr", None], "array", 2), (["pr", None, None], "boolean", 1),
            (["pr", None, None], "number", 1),
        ]])
        # A duplicate object key has the same last-value semantics as jq.
        p = run(self.program, ["-ce", "--shape"], b'{"id":0,"id":"x"}\nnull\nfalse\n')
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        self.assertEqual([json.loads(l)["type"] for l in p.stdout.splitlines()],
                         ["object", "null", "boolean", "string"])
        for flags, status in [([], 0), (["-e"], 4)]:
            p = run(self.program, [*flags, "--shape"])
            self.assertEqual((p.returncode, p.stdout, p.stderr), (status, b"", b""))

    def test_shape_merges_files_reports_bad_input_and_preserves_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "one").write_bytes(b'{"id":1}')
            (root / "two").write_bytes(b'{"id":2}\n')
            p = run(self.program, ["-c", "--shape", "one", "-", "two"], b'{"id":3}', cwd=directory)
            self.assertEqual((p.returncode, p.stderr), (0, b""))
            self.assertEqual(p.stdout, b'{"path":[],"type":"object","count":3}\n'
                                       b'{"path":["id"],"type":"number","count":3}\n')
            (root / "two").write_bytes(b'{}\n[2,]\n')
            (root / "summary").write_bytes(b"old\n")
            for extra in ([], ["-o", "summary"]):
                p = run(self.program, ["--json-errors", *extra, "--shape", "one", "two"], cwd=directory)
                self.assertEqual((p.returncode, p.stdout), (5, b""))
                event = json.loads(p.stderr)
                self.assertEqual((event["file"], event["line"], event["byte"]), ("two", 2, 3))
                self.assertEqual((root / "summary").read_bytes(), b"old\n")
        for extra in (["-i"], ["-n"], ["-s"], ["--stream"], ["-R"], ["--seq"],
                      ["--from", "csv"], ["a.yaml"], ["--run-tests"], ["-f"]):
            p = run(self.program, ["--shape", *extra])
            self.assertEqual((p.returncode, p.stdout), (2, b""), (extra, p))
            self.assertIn(b"--shape", p.stderr)
        p = self.run_unread(["--shape", "--explain", "missing.jsonl"], b"0\n")
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        self.assertEqual(json.loads(p.stdout)["plan"], "shape")

    def test_shape_bounds_schema_growth_independently_of_row_count(self):
        rows = b'{"id":1}\n' * 40000
        p = run(self.program, ["--shape", "-c"], rows)
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        self.assertEqual([json.loads(row)["count"] for row in p.stdout.splitlines()], [40000, 40000])
        for data, expected in [
            (b"".join(b'{\"k%d\":1}\n' % n for n in range(32768)), b"32768 paths"),
            (b'{"' + b'x' * 2097153 + b'":true}\n', b"2097152 field name bytes"),
        ]:
            p = run(self.program, ["--json-errors", "--shape", "-c"], data)
            self.assertEqual((p.returncode, p.stdout), (5, b""))
            self.assertIn(expected, p.stderr)
            self.assertLess(len(p.stderr), 512)

    def test_output_bytes_preserve_result_boundaries(self):
        opt = "--max-output-bytes"
        for flags, query, data in [
            (["-c"], ".a", b'{"a":1}\n{"a":false}\n'),
            (["-c"], "try (.,.,.) catch 5", b'"hi"\n'),
            (["-C"], ".", b'{"a":1}\n{"b":2}\n'),
            (["-ac"], ".", '"雪"\n"🍏"\n'.encode()),
            (["-c", "--seq"], ".", b"\x1e2\n\x1e3\n"),
            (["-r"], ".", '"雪"\n"🍏"\n'.encode()),
            (["--raw-output0"], ".", b'"x"\n"' + b"y" * 300000 + b'"\n'),
            (["-j"], ".", b'"x"\n"y"\n'),
            (["-R"], ".", b'one\ntwo\n'),
            (["--from", "csv", "-c"], ".", b'one,two\nthree,four\n'),
        ]:
            full = run(self.program, [*flags, query], data)
            self.assertEqual((full.returncode, full.stderr), (0, b""))
            first = run(self.program, [*flags, f"first({query})"], data.splitlines(keepends=True)[0])
            self.assertTrue(full.stdout.startswith(first.stdout) and len(first.stdout) < len(full.stdout))
            for n, prefix in [(0, b""), (len(first.stdout) - 1, b""), (len(first.stdout), first.stdout),
                              (len(full.stdout), full.stdout)]:
                with self.subTest(flags=flags, query=query, n=n):
                    p = run(self.program, ["--json-errors", opt, str(n), *flags, query], data)
                    self.assertEqual((p.returncode, p.stdout), (0 if prefix == full.stdout else 5, prefix))
                    if p.returncode:
                        event = json.loads(p.stderr)
                        self.assertEqual((event["code"], event["category"]), ("output_limit_exceeded", "evaluation"))
                        self.assertIn(f"{opt} {n}", event["message"])
                    else:
                        self.assertEqual(p.stderr, b"")
        p = run(self.program, ["--raw-output0", opt, "300000", "."], b'"' + b"x" * 300000 + b'"')
        self.assertEqual((p.returncode, p.stdout), (5, b""))
        self.assertIn(b"--max-output-bytes 300000", p.stderr)
        p = run(self.program, [opt, "0", "-nej", '""'])
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))
        p = run(self.program, [opt, "0", "--json-errors", "-n", 'error("--max-output-bytes 0 exceeded")'])
        self.assertEqual(p.returncode, 5)
        self.assertNotIn("code", json.loads(p.stderr))
        for extra in [[], ["-1"], ["1.5"], ["2MiB"], ["1", "--run-tests"], [str(1 << 64)]]:
            p = run(self.program, [opt, *extra])
            self.assertEqual((p.returncode, p.stdout), (2, b""))
        p = self.run_unread([opt, "1", "--explain", ".", "missing"], b"null\n")
        self.assertEqual(json.loads(p.stdout)["max_output_bytes"], 1)

    def test_output_bytes_apply_across_files_and_to_staged_replacements(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "one").write_bytes(b"1\n")
            (root / "two").write_bytes(b"2\n3\n")
            (root / "out").write_bytes(b"saved\n")
            for flags, query, expected in [
                ([], [".", "one", "two"], b"1\n"),
                (["-n"], ["inputs", "one", "two"], b"1\n"),
                (["-i"], [".+1", "two"], b""),
                (["-o", "out"], [".", "one", "two"], b""),
                (["--shape"], ["one", "two"], b""),
            ]:
                args = ["--json-errors", "--max-output-bytes", "3", "-c", *flags, *query]
                p = run(self.program, args, cwd=root)
                self.assertEqual((p.returncode, p.stdout), (5, expected), p)
                self.assertEqual(json.loads(p.stderr)["code"], "output_limit_exceeded")
                self.assertEqual((root / "out").read_bytes(), b"saved\n")
                self.assertEqual((root / "two").read_bytes(), b"2\n3\n")
                self.assertEqual(sorted(x.name for x in root.iterdir()), ["one", "out", "two"])

    def test_output_bytes_stop_at_the_last_group_in_memory_and_on_disk(self):
        query = "group_by(.k) | map(map(.v) | add)"
        data = b"".join((b'{"k":%d,"v":"' % i + b"x" * 128 + b'"}\n') * 32 for i in range(3))
        item = b'"' + b"x" * 4096 + b'"\n'
        with tempfile.TemporaryDirectory() as directory:
            for budget in ["2048", "1048576"]:
                args = ["--json-errors", "-cs", "--max-group-bytes", budget, "--spill-dir", directory]
                for expr, n, expected, status in [(query, len(item) * 2, b"", 5),
                                                  (query + " | .[]", len(item) * 2 - 1, item, 5),
                                                  (query + " | .[]", len(item) * 2, item * 2, 5),
                                                  (query + " | .[]", len(item) * 3, item * 3, 0)]:
                    p = run(self.program, [*args, "--max-output-bytes", str(n), expr], data)
                    self.assertEqual((p.returncode, p.stdout), (status, expected), p.stderr)
                    if status:
                        self.assertEqual(json.loads(p.stderr)["code"], "output_limit_exceeded")
                    else:
                        self.assertEqual(p.stderr, b"")
                    self.assertFalse(list(Path(directory).iterdir()))

    def test_string_previews_are_applied_only_at_the_output_boundary(self):
        args = ["--truncate-strings", "3"]
        data = '{"long_key":["雪🍏ab","aa","éa","123","1234","…"],"foobar":"01234"}\n'.encode()
        query = 'select(.foobar == "01234") | . + {size:(.foobar|length)}'
        expected = {"long_key": ["雪🍏…", "aa", "éa", "123", "12…", "…"], "foobar": "01…", "size": 5}
        for style in ([], ["-c"], ["-Sa"], ["--tab"]):
            p = run(self.program, [*args, *style, query], data)
            self.assertEqual((p.returncode, p.stderr), (0, b""))
            self.assertEqual(json.loads(p.stdout), expected)
            if "-Sa" in style:
                self.assertTrue(p.stdout.isascii())
        for style, ending in [("-r", b"\n"), ("-j", b""), ("--raw-output0", b"\0")]:
            p = run(self.program, [*args, style, ".long_key[0]"], data)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "雪🍏…".encode() + ending, b""))
        p = run(self.program, ["--truncate-strings", "1", "-r", ".foobar"], data)
        self.assertEqual((p.returncode, p.stdout), (0, "…\n".encode()))
        for n, code in [(5, 5), (6, 0)]:
            p = run(self.program, [*args, "-r", "--max-output-bytes", str(n), ".foobar"], data)
            self.assertEqual((p.returncode, p.stdout), (code, b"" if code else "01…\n".encode()))
        p = run(self.program, [*args, "--to", "tsv", "[.foobar,42]"], data)
        self.assertEqual((p.returncode, p.stdout), (0, "01…\t42\n".encode()))
        p = run(self.program, [*args, "--raw-output0", "."], b'"1234\\u0000"\n')
        self.assertEqual((p.returncode, p.stdout), (2, b""))
        for extra in [[], ["0"], ["-1"], ["2", "--shape"], ["2", "--run-tests"], ["1a"]]:
            p = run(self.program, ["--truncate-strings", *extra])
            self.assertEqual((p.returncode, p.stdout), (2, b""))
        p = self.run_unread([*args, "--explain", ".foobar"], b"null\n")
        self.assertEqual(json.loads(p.stdout)["truncate_strings"], 3)

    def test_string_previews_across_spilled_fragments(self):
        query = "group_by(.k) | map(map(.v) | add)"
        records = [{"k": i, "v": "雪🍏" * 16} for _ in range(40) for i in (0, 1)]
        records.extend([{"k": 0, "v": ""}, {"k": 1, "v": "!"}])
        data = b"".join(json.dumps(v, ensure_ascii=False).encode() + b"\n" for v in records)
        whole = "雪🍏" * 640
        expected = [whole, whole[:-1] + "…"]
        args = ["--truncate-strings", str(len(whole)), "-cs"]
        for style in ([], ["-a"], ["-r"], ["--raw-output0"]):
            expr = query + (" | .[]" if style else "")
            ref = run(self.program, [*args, *style, expr], data)
            self.assertEqual((ref.returncode, ref.stderr), (0, b""))
            if not style:
                self.assertEqual(json.loads(ref.stdout), expected)
            for budget in ("2048", "1048576"):
                p = run(self.program, [*args, *style, "--max-group-bytes", budget, expr], data)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, ref.stdout, b""))

    def test_input_line_number_tracks_the_cursor_and_each_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a").write_bytes(b'1\n\n2\n')
            (root / "b").write_bytes(b'{\n"k":3\n}\n4\n')
            (root / "empty").write_bytes(b"")
            entry = "[input_filename,input_line_number,.]"
            for flags, query, files in [
                ("-c", entry, ["a", "b"]),
                ("-nc", f"[input_line_number,(inputs|{entry}),input_line_number]", ["a", "b"]),
                ("-sc", entry, ["a", "b"]),
                ("-sc", entry, ["a", "empty"]),
                ("-Rnc", f"[input_line_number,(inputs|{entry}),input_line_number]", ["a", "b"]),
                ("-Rsc", entry, ["a", "b"]),
                ("-c", f"{entry},(input|{entry})", ["a", "b"]),
                ("-sc", "group_by(.) | map(length) | [input_line_number,.]", ["a"]),
            ]:
                args = [flags, query, *files]
                p = run(self.program, args, cwd=root)
                self.assertEqual((p.returncode, p.stderr), (0, b""), args)
                if self.jq:
                    control = run(self.jq, args, cwd=root)
                    self.assertEqual((control.returncode, control.stdout, control.stderr), (0, p.stdout, b""), args)
            p = run(self.program, ["-c", "--stream", "[input_line_number,.]", "a"], cwd=root)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b'[1,[[],1]]\n[3,[[],2]]\n', b''))
            p = run(self.program, ["-c", "-o", "hits", "select(input_line_number==3)", "a"], cwd=root)
            self.assertEqual((p.returncode, (root / "hits").read_bytes()), (0, b"2\n"))
            p = run(self.program, ["-ci", "input_line_number", "b"], cwd=root)
            self.assertEqual((p.returncode, (root / "b").read_bytes()), (0, b"3\n4\n"))

    def test_destructuring_alternatives_in_modules(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "lookup.jq").write_text(
                'def key: "data"; def lookup: . as {(key):[$x]} ?// '
                '{key:$field,($field):$v} | [$x,$v];\n')
            for program in filter(None, [self.program, self.jq]):
                p = run(program, ["-c", "-L", folder, 'import "lookup" as m; m::lookup'],
                        b'{"data":[3]}\n{"data":1,"key":"v","v":4}\n')
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"[3,null]\n[null,4]\n", b""))

    def test_pattern_alternatives_keep_jumps_stops_and_path_origins(self):
        # The release can swallow a lexical jump or lose the path root.
        # Pin both observations separately from the corrected upstream behavior.
        for flags, code, data, expected, pinned in (
            ("-ec", "label $out | . as $a ?// $b | if $a then break $out else 2 end",
             b"1\n", (4, b"", False), (0, b"2\n", False)),
            ("-c", "first(. as $a ?// $b | if $a then 7,error(1) else 8 end)",
             b"1\n", (0, b"7\n", False), (0, b"7\n8\n", False)),
            ("-c", "(. as [$x] ?// {$x} | .[$x]) = 7", b'{"x":"a","a":2}\n',
             (0, b'{"x":"a","a":7}\n', False), (5, b"", True)),
        ):
            for program, target in ((self.program, expected), (self.jq, pinned)):
                if program:
                    with self.subTest(code=code, program=program):
                        p = run(program, [flags, code], data)
                        self.assertEqual((p.returncode, p.stdout, bool(p.stderr)), target)

    def test_pattern_alternatives_cannot_recover_from_output_or_updater_failure(self):
        query = ". as $a ?// $b | if $a then 1,22 else 3 end"
        p = run(self.program, ["-c", "--max-output-bytes", "2", "--json-errors", query], b"1\n")
        self.assertEqual((p.returncode, p.stdout), (5, b"1\n"))
        self.assertEqual(json.loads(p.stderr)["code"], "output_limit_exceeded")
        code = ('(. as $a ?// $b | if $a then .x else .y end) '
                '|= if . == 1 then error("bad") else .+1 end')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "data.json"
            original = b'{"x":1,"y":2}\n'
            path.write_bytes(original)
            before = path.stat()
            p = run(self.program, ["-ci", code, str(path)])
            self.assertEqual((p.returncode, p.stdout), (5, b""))
            self.assertIn(b"bad", p.stderr)
            self.assertEqual((path.stat().st_ino, path.read_bytes()), (before.st_ino, original))
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_incomplete_patterns_retain_locations_and_actionable_hints(self):
        for query in (". as [] | null", ". as {} | null",
                      ". as [$x,] | $x", ". as {$x,} | $x"):
            p = run(self.program, ["--json-errors", "-nc", query])
            event = json.loads(p.stderr)
            self.assertEqual((p.returncode, p.stdout, event["byte"]),
                             (3, b"", query.index("|") - 2))
            self.assertIn("trailing comma", event["hint"])

    def test_jq_requires_grouping_for_chained_comparisons_and_updates(self):
        for op in ("==", "!=", "<", "<=", ">", ">=", "=", "|=", "+=", "-=", "*=", "/=", "%=", "//="):
            lead = "1 < 2" if op in ("==", "!=", "<", "<=", ">", ">=") else ".x = .y"
            query = f"{lead} {op} 1"
            for program in filter(None, [self.program, self.jq]):
                with self.subTest(query=query, program=program):
                    p = run(program, ["-nc", query])
                    self.assertEqual((p.returncode, p.stdout), (3, b""))
                    self.assertTrue(p.stderr)
                    if program == self.jq:
                        self.assertEqual(p.stderr, run(self.program, ["-nc", query]).stderr)

        p = run(self.program, ["--json-errors", "-nc", '"雪" < 2 == 3'])
        event = json.loads(p.stderr)
        self.assertEqual((p.returncode, p.stdout, event["byte"]), (3, b"", 10))
        self.assertIn("parentheses", event["hint"])
        for suffix in ("x" * 2048, "\x1b[1m"):
            p = run(self.program, ["-nc", "1 < 2 == 3 # " + suffix])
            self.assertEqual((p.returncode, p.stdout), (3, b""))
            self.assertNotIn(suffix.encode(), p.stderr)
            self.assertLess(len(p.stderr), 120)

    def test_json_bom_applies_once_per_file(self):
        with tempfile.TemporaryDirectory() as directory:
            for n in (1, 2):
                Path(directory, f"{n}.json").write_bytes(f"\ufeff{n}\n".encode())
            # jq 1.8.2 only accepts the first BOM. Keep the observation
            # separate from the corrected per-file behavior in jq's shtest.
            for flags, query, expected in [("-c", ".", b"1\n2\n"), ("-cs", ".", b"[1,2]\n"),
                                           ("-nc", "[inputs]", b"[1,2]\n")]:
                args = [flags, query, "1.json", "2.json"]
                actual = run(self.program, args, cwd=directory)
                self.assertEqual((actual.returncode, actual.stdout, actual.stderr), (0, expected, b""))
                if self.jq:
                    ref = run(self.jq, args, cwd=directory)
                    prefix = b"error (at 2.json:1)" if flags == "-nc" else b"parse error"
                    message = b"jq: " + prefix + b": Invalid numeric literal at line 3, column 0\n"
                    self.assertEqual((ref.returncode, ref.stdout, ref.stderr),
                                     (5, b"1\n" if flags == "-c" else b"", message))
        row = b'\xef\xbb\xbf{"id":1}\n'
        p = run(self.program, ["-c", "--json-errors", "--skip-invalid", ".id"],
                row + row + b'{"id":3}\n')
        self.assertEqual((p.returncode, p.stdout), (0, b"1\n3\n"))
        self.assertEqual(json.loads(p.stderr), dict(kind="warning", code="invalid_jsonl",
                                                   skipped=1, locations=[dict(file="<stdin>", line=2)]))

    def test_input_line_number_counts_the_unterminated_last_line(self):
        # jq 1.8.2 counts only LFs. Later jq counts the physical line.
        for flags in ("-c", "-Rc"):
            for program, expected in [(self.program, b"1\n2\n"), (self.jq, b"1\n1\n")]:
                if program:
                    p = run(program, [flags, "input_line_number"], b"1\n2")
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""))
        p = run(self.program, ["-nc", "first(inputs | select(input_line_number==3))"], b'0\n\n{"id":7}\nbad')
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b'{"id":7}\n', b""))

    def test_skip_invalid_excludes_the_entire_line_before_any_processing(self):
        data = (b'{"k":"a"}\r\n{"k":"wrong"} damaged\n\n{"k":"b"} {"k":3}\n'
                b'{"k":"c","hidden":"\\q"}\n{"k":"\xff"}\n{"k":"b"}')
        flags = ["--json-errors", "--skip-invalid", "-c"]
        for args, want in [
            (["[input_line_number,.k]"], [[1, "a"], [7, "b"]]),
            (['select(.k=="b")|.k'], ["b"]),
            (["-n", "inputs | [input_line_number,.k]"], [[1, "a"], [7, "b"]]),
            (["-s", "map(.k)"], [["a", "b"]]),
            (["-s", "--max-group-bytes", "2048", "group_by(.k)|map(length)"], [[1, 1]]),
            (["--shape"], [dict(path=[], type="object", count=2), dict(path=["k"], type="string", count=2)]),
        ]:
            p = run(self.program, [*flags, *args], data)
            self.assertEqual(p.returncode, 0, (args, p.stderr))
            self.assertEqual([json.loads(s) for s in p.stdout.splitlines()], want)
            self.assertEqual(json.loads(p.stderr), dict(kind="warning", code="invalid_jsonl", skipped=5,
                             locations=[dict(file="<stdin>", line=i) for i in range(2, 7)]))
        # The extension never suppresses filter errors or output failures.
        p = run(self.program, [*flags, "1/."], b"2\nbad\n0\n1\n")
        self.assertEqual((p.returncode, p.stdout), (5, b"0.5\n1\n"))
        self.assertEqual([json.loads(v)["kind"] for v in p.stderr.splitlines()], ["diagnostic", "warning"])
        p = run(self.program, [*flags, "--max-output-bytes", "1", "."], b"1\nbad\n")
        self.assertEqual((p.returncode, p.stdout), (5, b""))
        self.assertEqual(json.loads(p.stderr)["code"], "output_limit_exceeded")
        p = run(self.program, [*flags, "-e", "."], b"no\n")
        self.assertEqual((p.returncode, p.stdout, json.loads(p.stderr)["skipped"]), (4, b"", 1))
        p = run(self.program, ["-c", "."], b"1\nbad\n2\n")
        self.assertEqual((p.returncode, p.stdout), (5, b"1\n"))
        p = run(self.program, [*flags, "-n", "first(inputs)"], b"4\nprivate\n")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"4\n", b""))

    def test_skip_invalid_bounds_warnings_and_preserves_coordinates_across_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a").write_bytes(b'1\nbroken')
            (root / "b").write_bytes(b'{\n"private":"secret"\n}\n2\n')
            flags = ["--skip-invalid", "-c"]
            args = ["[input_filename,input_line_number,.]", "a", "b"]
            p = run(self.program, [*flags, *args], cwd=root)
            self.assertEqual((p.returncode, p.stdout), (0, b'["a",1,1]\n["b",4,2]\n'))
            self.assertIn(b"skipped 4 JSONL lines", p.stderr)
            self.assertNotIn(b"secret", p.stderr)
            p = run(self.program, [*flags, "--json-errors", *args], cwd=root)
            self.assertEqual(json.loads(p.stderr)["locations"], [
                dict(file="a", line=2), *[dict(file="b", line=i) for i in (1, 2, 3)]])
            p = run(self.program, [*flags, ".", "a", "missing"], cwd=root)
            self.assertEqual(p.returncode, 2)
            for extra in [["-i", ".", "a"], ["-R"], ["--stream"], ["--seq"], ["--run-tests"],
                          ["--from", "csv"], [".", "log.yaml"]]:
                p = run(self.program, [*flags, *extra], cwd=root)
                self.assertEqual((p.returncode, p.stdout), (2, b""), extra)
                self.assertIn(b"--skip-invalid", p.stderr)
            self.assertEqual((root / "a").read_bytes(), b"1\nbroken")
        data = b"secret\n" * 1000 + b'{"id":7,"long":"' + b"x" * 300000 + b'"}\n'
        p = run(self.program, [*flags, "--json-errors", ".id"], data)
        self.assertEqual((p.returncode, p.stdout), (0, b"7\n"))
        msg = json.loads(p.stderr)
        self.assertEqual((msg["skipped"], len(msg["locations"])), (1000, 8))
        self.assertNotIn(b"secret", p.stderr)
        p = self.run_unread([*flags, "--explain", ".", "missing.jsonl"], b"0\n")
        self.assertIs(json.loads(p.stdout)["skip_invalid"], True)

    def test_no_env_provides_empty_objects_even_in_modules_and_test_files(self):
        # Pass only a synthetic environment, including a name repeated as an explicit argument.
        with tempfile.TemporaryDirectory() as directory:
            program = os.path.abspath(shutil.which(self.program))
            root = Path(directory)
            (root / "inspect.jq").write_text("def inspect: [$ENV, env];\n")
            (root / "query.jq").write_text('import "inspect" as log; [log::inspect,env,$ENV]\n')

            def invoke(*args, data=b""):
                return subprocess.run([program, *args], cwd=root, input=data, env={"RJAQ_EXAMPLE": "fixture"},
                                      capture_output=True, timeout=5)

            query = '[$ENV.RJAQ_EXAMPLE,env.RJAQ_EXAMPLE]'
            for program_args, expected in [
                (["-nc", query], ["fixture", "fixture"]),
                (["-nc", query, "--no-env"], [None, None]),
                (["--no-env", "-nc", "[$ENV,env]"], [{}, {}]),
                (["--no-env", "-nc", "-L", ".", "-f", "query.jq"], [[{}, {}], {}, {}]),
                (["--no-env", "-nc", "--arg", "ENV", "arg", "--arg", "RJAQ_EXAMPLE", "ok",
                  "[$ARGS.named.ENV,$RJAQ_EXAMPLE,$ENV,env]"], ["arg", "ok", {}, {}]),
                (["--no-env", "-nc", '"local" as $ENV | [$ENV,env]'], ["local", {}]),
                (["--no-env", "-nc", 'def env: 1; [env,$ENV]'], [1, {}]),
                (["--no-env", "-nc", 'def call(f): f; call([env,$ENV])'], [{}, {}]),
            ]:
                p = invoke(*program_args)
                self.assertEqual((p.returncode, p.stderr), (0, b""), program_args)
                self.assertEqual(json.loads(p.stdout), expected, program_args)
            p = invoke("--no-env", "--json-errors", "-nc", "error(env)")
            self.assertEqual((p.returncode, p.stdout), (5, b""))
            self.assertNotIn(b"fixture", p.stderr)
            p = invoke("--no-env", "--explain", "env")
            self.assertIs(json.loads(p.stdout)["no_env"], True)
            self.assertNotIn(b"fixture", p.stdout)
            p = invoke("--no-env", "--run-tests", data=b"[$ENV,env]\nnull\n[{},{}]\n")
            self.assertEqual((p.returncode, p.stderr), (0, b""))
            self.assertIn(b"1 out of 1 tests passed", p.stdout)

    def test_hints_are_separate_from_jq_messages_and_caught_values(self):
        for query, status, message, hint in [
            ("lenght", 3, "undefined filter: lenght/0", "length"),
            ("seelct(true)", 3, "undefined filter: seelct/1", "select"),
            (".a", 5, 'Cannot index array with string ("a")', ".[].a"),
        ]:
            data = b"[]\n"
            p = run(self.program, ["--json-errors", "-c", query], data)
            self.assertEqual((p.returncode, p.stdout), (status, b""))
            event = json.loads(p.stderr)
            self.assertEqual((event["message"], event["status"]), (message, status))
            self.assertIn(hint, event["hint"])
            # Piped stderr is part of the jq comparison. A terminal can
            # offer the same correction an agent sees in the hint field.
            plain = run(self.program, ["-c", query], data)
            self.assertEqual((plain.returncode, plain.stdout), (status, b""))
            self.assertIn(message.encode(), plain.stderr)
            self.assertNotIn(b"Hint:", plain.stderr)
            master, slave = os.openpty()
            try:
                interactive = subprocess.run([self.program, "-c", query], input=data, stdout=subprocess.PIPE,
                                             stderr=slave, timeout=5)
                self.assertEqual((interactive.returncode, interactive.stdout), (status, b""))
                # A pty may split the diagnostic and the hint even after
                # the child exits. Exercise partial reads on every run.
                terminal = b""
                while terminal.count(b"\n") < 2:
                    self.assertTrue(select.select([master], [], [], 1)[0], terminal)
                    chunk = os.read(master, 7)
                    self.assertTrue(chunk, terminal)
                    terminal += chunk
                self.assertIn(b"Hint: ", terminal)
                self.assertIn(hint.encode(), terminal)
            finally:
                os.close(slave)
                os.close(master)
        for query in ["man", "length(1)", "unknown::lenght", "other_filter",
                      r'error("Cannot index array with string (\"a\")")']:
            p = run(self.program, ["--json-errors", "-nc", query])
            self.assertNotIn("hint", json.loads(p.stderr), query)
        p = run(self.program, ["--json-errors", "-c", "try .a catch ."], b"[]\n")
        self.assertEqual((p.returncode, p.stderr, json.loads(p.stdout)), (0, b"", 'Cannot index array with string ("a")'))
        p = run(self.program, ["--json-errors", '-c', '.["a | halt"]'], b"[]\n")
        self.assertNotIn("halt", json.loads(p.stderr)["hint"])

    def test_documented_offline_log_workflows(self):
        cases = [
            ("claude-code", "-c", 'select(.type=="result" and .is_error) | {line:input_line_number,subtype,duration_ms}',
             b'{"line":4,"subtype":"error_max_turns","duration_ms":4890}\n'),
            ("codex", "-c", 'select(.type=="turn.completed") | {line:input_line_number,tokens:.usage.output_tokens}',
             b'{"line":4,"tokens":80}\n{"line":6,"tokens":27}\n'),
            ("server", "-c", 'select(.status>=500) | {line:input_line_number,request_id,status,message}',
             b'{"line":2,"request_id":"r-5","status":504,"message":"Upstream timeout while waiting for index"}\n'),
            ("server", "-nc", 'first(inputs | select(input_line_number==2))',
             b'{"service":"search","request_id":"r-5","status":504,"latency_ms":1000,"message":"Upstream timeout while waiting for index"}\n'),
        ]
        for name, flags, query, expected in cases:
            path = f"examples/ai/{name}.jsonl"
            for program in filter(None, [self.program, self.jq]):
                p = run(program, [flags, query, path])
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""), (name, program))
        log = "examples/ai/server.jsonl"
        p = run(self.program, ["-c", "--shape", log])
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        self.assertIn(dict(path=["status"], type="number", count=3), [json.loads(x) for x in p.stdout.splitlines()])
        p = run(self.program, ["--no-env", "--max-output-bytes", "512", "--truncate-strings", "16",
                               "-c", cases[2][2], log])
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        self.assertEqual(json.loads(p.stdout), dict(line=2, request_id="r-5", status=504, message="Upstream timeou…"))

    def test_capabilities(self):
        names = OPTIONS
        p = self.run_unread(["--capabilities"], b'{"private":')
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        expected = json.dumps({"schema": 1, "options": names}, separators=(",", ":"))
        self.assertEqual(p.stdout, expected.encode() + b"\n")

        # Check the entire help inventory, then exercise each spelling with
        # operands. --version exits after parsing, before loading bindings.
        help_text = run(self.program, ["--help"]).stdout.decode()
        flags = re.findall(r"^  (?:(-\w), |    )(--[\w-]+)\s", help_text, re.M)
        self.assertEqual(sorted(long for _, long in flags), names)
        aliases = {
            "-n": "--null-input", "-R": "--raw-input", "-s": "--slurp",
            "-a": "--ascii-output", "-c": "--compact-output", "-r": "--raw-output",
            "-j": "--join-output", "-S": "--sort-keys", "-C": "--color-output",
            "-M": "--monochrome-output", "-o": "--output", "-i": "--in-place",
            "-f": "--from-file", "-L": "--library-path", "-e": "--exit-status",
            "-h": "--help", "-V": "--version",
        }
        self.assertCountEqual([(short, long) for short, long in flags if short], aliases.items())
        values = {
            "--arg": ["x", "text"], "--argjson": ["x", "1"], "--from": ["json"],
            "--from-file": ["query.jq"], "--indent": ["2"], "--library-path": ["."],
            "--max-group-bytes": ["4096"], "--max-groups": ["2"], "--output": ["out.json"],
            "--rawfile": ["x", "raw"], "--slurpfile": ["x", "rows"], "--spill-dir": ["."],
            "--jobs": ["2"], "--truncate-strings": ["4"], "--max-output-bytes": ["12"], "--max-row-bytes": ["5"], "--to": ["json"],
        }
        version = run(self.program, ["--version"]).stdout
        for short, long in flags:
            if long in ("--capabilities", "--run-tests"):
                continue  # Standalone discovery above, test-file operands in test_option_shaped_operands.
            for flag in filter(None, [short, long]):
                with self.subTest(flag=flag):
                    args = [flag, *values.get(long, [])]
                    if long in ("--group-stats", "--no-spill", "--spill-dir"):
                        args.extend(["--max-group-bytes", "4096"])
                    p = self.run_unread([*args, "--version"], b"1\n")
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, version, b""))

    def test_capability_consumer(self):
        # The scripting guide reads only fields it understands. No result
        # means the caller should try the harmless compatibility probe.
        query = ('select(length == 1) | .[0] '
                 '| select(type == "object" and (.schema | tojson == "1") '
                 'and (.options | type == "array")) '
                 '| .options '
                 '| select(all(.[]; type == "string" and test("^--[a-z][a-z0-9]*(-[a-z0-9]+)*$"))) '
                 '| any(. == "--ascii-output")')
        present = b'{"schema":1,"options":["--ascii-output"],"future":true}\n'
        absent = b'{"schema":1,"options":["--other"]}\n'
        for data, expected in [
            (present, b"true\n"), (absent, b"false\n"), (b'{"schema":1,"options":[]}', b"false\n"),
            (present + absent, b""), (b"", b""), (b'{"schema":2,"options":[]}', b""),
            (b'{"schema":1.00000000000000001,"options":["--help"]}', b""),
            (b'{"schema":1.0,"options":[]}', b""), (b'{"schema":1e0,"options":[]}', b""),
            (b'{"schema":"1","options":[]}', b""),
            (b'{"schema":1}', b""), (b'{"schema":1,"options":[null]}', b""),
            (b'{"schema":1,"options":["--ascii-output","bad"]}', b""),
        ]:
            with self.subTest(data=data):
                p = run(self.program, ["-sc", query], data)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""))

    def test_capabilities_must_be_standalone(self):
        flag = "--capabilities"
        message = "--capabilities must be used alone"
        with tempfile.TemporaryDirectory() as tmp:
            os.mkfifo(Path(tmp, "pipe"))
            dest = Path(tmp, "out.json")
            dest.write_bytes(b"keep\n")
            # Everything following --run-tests is a filename. Discovery
            # followed by --run-tests is a mode conflict.
            cases = [[flag, flag], [flag, "--"], [flag, "--run-tests", "pipe"],
                     [flag, "--json-errors"], ["--json-errors", flag],
                     ["--json-errors", flag, flag], ["--json-errors", flag, "--run-tests", "pipe"]]
            for other in (["--version"], ["--help"], ["--check"], ["--explain"],
                          ["."], ["-n", 'error("private")'], ["-f", "pipe"], ["-o", "out.json"],
                          ["-i", ".", "out.json"], ["--arg", "x", "private"],
                          ["--rawfile", "x", "pipe"], ["--slurpfile", "x", "pipe"]):
                cases.extend([[flag, *other], [*other, flag], ["--json-errors", *other, flag],
                              ["--json-errors", flag, *other]])
            for args in cases:
                with self.subTest(args=args):
                    p = self.run_unread(args, b"1\n", cwd=tmp)
                    self.assertEqual((p.returncode, p.stdout), (2, b""))
                    if args[0] == "--json-errors":
                        self.assertEqual(json.loads(p.stderr), dict(
                            kind="diagnostic", category="usage", message=message, status=2))
                    else:
                        self.assertEqual(p.stderr, f"Error: {message}\n".encode())
                    self.assertEqual(dest.read_bytes(), b"keep\n")
                    self.assertEqual(sorted(os.listdir(tmp)), ["out.json", "pipe"])


    @unittest.skipUnless(sys.platform == "linux", "Linux byte arguments")
    def test_non_utf8_arguments(self):
        def disable_core():
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

        program = os.path.abspath(self.program) if os.path.dirname(self.program) else self.program
        with tempfile.TemporaryDirectory() as tmp:
            def invoke(args, data=b""):
                return subprocess.run([program, *args], cwd=tmp, input=data,
                                      capture_output=True, timeout=5, preexec_fn=disable_core)

            def files():
                return {p.name: (p.stat().st_ino, p.read_bytes()) for p in Path(tmp).iterdir()}

            # Lossy decoding would select a different, existing file.
            bad = b"row-\xff.json"
            valid = {"row-\ufffd.json": b"37\n", "雪.json": b"41\n", "a\nb.json": b"43\n"}
            csv = b"1,2\n"
            bad_csv = b"row-\xff.csv"
            good_csv = "row-\ufffd.csv".encode()
            fixtures = {**valid, os.fsdecode(bad): b"23\n", "in.json": b"47\n",
                        os.fsdecode(bad_csv): csv, os.fsdecode(good_csv): csv}
            for name, data in fixtures.items():
                Path(tmp, name).write_bytes(data)
            before = files()
            invalid = "command-line argument is not valid UTF-8"

            def usage(args, message, machine, data=b""):
                flags = [b"--json-errors"] if machine else []
                with self.subTest(args=args, flags=flags):
                    p = invoke(flags + args, data)
                    self.assertEqual((p.returncode, p.stdout), (2, b""), p.stderr)
                    if machine:
                        self.assertEqual(len(p.stderr.splitlines()), 1)
                        event = json.loads(p.stderr, object_pairs_hook=unique, parse_constant=invalid_constant)
                        self.assert_diagnostic_fields(event, dict(
                            kind="diagnostic", category="usage", status=2, message=message))
                    else:
                        self.assertEqual(p.stderr, f"Error: {message}\n".encode())
                    self.assertEqual(files(), before)

            for args, message in [
                ([bad, "--json-errors"], invalid),
                ([".", bad], invalid),
                ([".", "--", bad], invalid),
                (["--arg", "k", bad, "."], invalid),
                (["--args", ".", bad], invalid),
                (["--jsonargs", ".", bad], invalid),
                (["--run-tests", "--json-errors", bad], invalid),
                (["-o", bad, ".", "in.json"], invalid),
                (["-o", "row-\ufffd.json", ".", bad], invalid),
                (["-o", "new.json", ".", bad], invalid),
                (["-i", ". + 1", "in.json", bad], invalid),
                (["--bad-option", "--json-errors", bad], "unknown option: bad-option"),
                (["--indent", "x", bad], "--indent expects an integer"),
            ]:
                for machine in (False, True):
                    usage(args, message, machine)

            # An invalid option value and a bad path after a valid limit
            # reach different parts of the argument parser.
            limit = [b"--max-row-bytes"]
            query = [b"--from", b"csv", b"."]
            usage(limit + [b"\xff"] + query, invalid, True, csv)
            usage(limit + [b"bad"] + query, "--max-row-bytes expects a positive byte count", True, csv)
            args = limit + [b"8"] + query
            usage(args + [bad_csv], invalid, True)
            p = invoke([b"--json-errors"] + args + [good_csv])
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"[\n  1,\n  2\n]\n", b""))
            self.assertEqual(files(), before)

            for name, data in valid.items():
                p = invoke([".", name])
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, data, b""), name)

    def test_option_shaped_operands(self):
        # Global scans for mode switches can misinterpret values and filenames.
        for name in ("--version", "--capabilities"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp, name)

                def check(args, expected):
                    p = self.run_unread(args, b'{"unfinished":', cwd=tmp)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""), args)

                check(["-nc", "--args", "$ARGS.positional", "--", name], f'["{name}"]\n'.encode())
                check(["-nc", "--arg", "k", name, "$k"], f'"{name}"\n'.encode())

                check(["-nc", "-o", name, "[1,2]"], b"")
                self.assertTrue(path.is_file(), name)
                self.assertEqual(path.read_bytes(), b"[1,2]\n")
                check(["-c", "length", "--", name], b"2\n")
                check(["-nc", "--rawfile", "k", name, "$k"], b'"[1,2]\\n"\n')
                check(["-nc", "--slurpfile", "k", name, "$k"], b"[[1,2]]\n")

                path.write_bytes(b". | length\n[1,2]\n2\n\n")
                check(["--run-tests", name], b"Testing . | length\n1 out of 1 tests passed\n")

                path.unlink()
                path.mkdir()
                (path / "probe.jq").write_text("def value: 42;")
                check(["-nc", "--library-path", name, 'import "probe" as p; p::value'], b"42\n")

    def test_standalone_help_and_version(self):
        # Appending --version in the inventory check masks standalone help.
        def output(flag):
            p = self.run_unread([flag], b"1\n")
            self.assertEqual((p.returncode, p.stderr), (0, b""), flag)
            return p.stdout

        help_text = output("--help")
        self.assertIn(b"Usage: rjaq", help_text)
        self.assertEqual(output("-h"), help_text)
        version = output("--version")
        self.assertRegex(version, rb"^rjaq \d+\.\d+\.\d+\n\Z")
        self.assertEqual(output("-V"), version)

    def test_version_precedes_help(self):
        version = self.run_unread(["--version"], b"1\n")
        self.assertRegex(version.stdout, rb"^rjaq \d+\.\d+\.\d+\n\Z")
        self.assertEqual((version.returncode, version.stderr), (0, b""))
        for args in (["--version", "--help"], ["--help", "--version"]):
            with self.subTest(args=args):
                p = self.run_unread(args, b"1\n")
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, version.stdout, b""))

    def test_arguments(self):
        for args, expected in [
            (["--jsonargs", "$ARGS.positional", '"a"', "1", "-3", "true", "null", "[]", '{"k":2}'],
             b'["a",1,-3,true,null,[],{"k":2}]\n'),
            (["--args", "$ARGS.positional", "1", "--jsonargs", "2", "false", "--args", "3"],
             b'["1",2,false,"3"]\n'),
            (["--jsonargs", "--argjson", "n", "[2]", "[$n,$ARGS.positional]", "--", "-1", '"--args"'],
             b'[[2],[-1,"--args"]]\n'),
            (["--args", "--argjson", "n", "[1]", "[$ARGS.positional,$n]", "a", "3"],
             b'[["a","3"],[1]]\n'),
        ]:
            programs = [self.program, self.jq]
            if "--jsonargs" not in args:
                programs.append(self.reference)
            for program in filter(None, programs):
                with self.subTest(program=program, args=args):
                    p = run(program, ["-nc", *args])
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""))
        for invalid in ["[", "1 2", ""]:
            for program in filter(None, [self.program, self.jq]):
                with self.subTest(program=program, invalid=invalid):
                    p = run(program, ["-nc", "--jsonargs", "42", invalid])
                    self.assertEqual((p.returncode, p.stdout), (2, b""))
                    self.assertIn(b"--jsonargs", p.stderr)

    def test_object_join(self):
        # jq JOIN binds each index once and collects only the two-argument form.
        rows = b'[{"id":"a"},{"id":"b"}]'
        for program in filter(None, [self.program, self.jq]):
            for query, data, want in [
                ('JOIN({"a":9};.id)', rows, b'[[{"id":"a"},9],[{"id":"b"},null]]\n'),
                ('JOIN({"a":9};.[];.id)', rows, b'[{"id":"a"},9]\n[{"id":"b"},null]\n'),
                ('JOIN({"a":9};.[];.id;.[1])', rows, b'9\nnull\n'),
                ('JOIN({"a":9};empty;error("unused"))', rows, b''),
                ('JOIN({};.)', b'[]', b'[]\n'),
                ('JOIN({};.[];empty)', b'[1,2]', b'[1]\n[2]\n'),
                ('JOIN({a:9};.,2; "a","b")', b'1', b'[1,9,null]\n[2,9,null]\n'),
                ('JOIN({a:9};.[];.id;empty)', rows, b''),
                ('JOIN({a:9};.[];.id;.[1],.[0].id)', rows, b'9\n"a"\nnull\n"b"\n'),
                ('JOIN({a:9},{a:8};.[];.id;.[1])', rows, b'9\nnull\n8\nnull\n'),
                ('JOIN(input; .[]; .id; .[1])', rows + b' {"a":4}', b'4\nnull\n'),
                ('JOIN({"7":"yes"};.id|tostring)', b'[{"id":7}]', b'[[{"id":7},"yes"]]\n'),
                ('first(JOIN({a:9}; .[0],error("late"); .id))', rows, b'[{"id":"a"},9]\n'),
                ('def JOIN(i;k): 8; JOIN(error;error)', rows, b'8\n'),
                ('join(",")', b'["a","b"]', b'"a,b"\n'),
            ]:
                with self.subTest(program=program, query=query):
                    p = run(program, ["-c", query], data)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, want, b""))
            for query, data, status, output, message in [
                ('JOIN({"7":"yes"};.id)', b'[{"id":7}]', 5, b'', b'number'),
                ('JOIN({};.[];null)', rows, 5, b'', b'null'),
                ('JOIN({a:9}; .[0],error("late"); .id)', rows, 5, b'[{"id":"a"},9]\n', b'late'),
                ('JOIN({a:9}; .id,error("key"))', rows, 5, b'', b'key'),
                ('JOIN({})', rows, 3, b'', b'JOIN/1'),
                ('JOIN({};.;.;.;.)', rows, 3, b'', b'JOIN/5'),
            ]:
                with self.subTest(program=program, query=query):
                    p = run(program, ["-c", query], data)
                    self.assertEqual((p.returncode, p.stdout), (status, output))
                    self.assertIn(message, p.stderr)

    def assert_diagnostic_fields(self, event, expected):
        for key, value in expected.items():
            self.assertTrue(same(event[key], value), f"{key}: expected {value!r}, got {event[key]!r}")

    def test_diagnostic_field_types(self):
        expected = dict(line=1, column=9, status=5, path=["a", 1])
        self.assert_diagnostic_fields(json.loads('{"line":1,"column":9,"status":5,"path":["a",1]}'), expected)
        for key, value in [
            ("line", True), ("line", 1.0), ("column", 9.0), ("status", 5.0),
            ("path", ["a", True]), ("path", ["a", 1.0]), ("path", ["a", "1"]), ("path", ["a", 2]),
        ]:
            with self.subTest(key=key, value=value), self.assertRaisesRegex(AssertionError, key):
                self.assert_diagnostic_fields({**expected, key: value}, expected)
        self.assert_diagnostic_fields({"byte": 4}, {"byte": 4})
        with self.assertRaisesRegex(AssertionError, "byte"):
            self.assert_diagnostic_fields({"byte": 4.0}, {"byte": 4})

    def test_diagnostics(self):
        for args, data, category, code, extra in [
            (["--bad"], b"", "usage", 2, {}),
            (["-nc", "--jsonargs", ".", "["], b"", "usage", 2, {}),
            (["--argjson", "n", "["], b"", "usage", 5, {}),
            (["-n", "  [."], b"", "compile", 3, {"byte": 4}),
            (["-n", "undefined"], b"", "compile", 3, {}),
            (["-c", ".x"], b'{"x":2}\n{bad}', "input", 5, {"line": 2, "byte": 2}),
            (["-nc", "inputs"], b'{"k":}', "input", 5, {"line": 1}),
            (["--from", "toml", "."], b'a = [', "input", 5, {}),
            (["-c", "--stream", "."], b'{"a":[1,]}', "input", 5,
             {"line": 1, "column": 9, "path": ["a", 1]}),
            (["-nc", "--stream", "input"], b'{"x":}', "input", 5, {"path": ["x"]}),
            (["-nc", 'try input catch error("later")'], b'bad', "evaluation", 5, {}),
            (["-c", ".x"], b'2', "evaluation", 5, {"file": "<stdin>"}),
            (["-nc", 'error("x\\ny")'], b"", "evaluation", 5, {}),
            (["--max-group-bytes", "1024", "."], b"", "usage", 2, {}),
        ]:
            with self.subTest(args=args):
                default = run(self.program, args, data)
                p = run(self.program, ["--json-errors", *args], data)
                self.assertEqual((p.returncode, p.stdout), (code, default.stdout))
                self.assertEqual(p.returncode, default.returncode)
                self.assertEqual(len(p.stderr.splitlines()), 1)
                event = json.loads(p.stderr)
                if category == "evaluation":
                    at = "<stdin>:1" if data else "<unknown>"
                    detail = event["message"]
                    if detail.startswith('"'):
                        detail = json.loads(detail)
                    expected = f"jq: error (at {at}): {detail}\n"
                else:
                    expected = f"Error: {event['message']}\n"
                self.assertEqual(default.stderr, expected.encode())
                self.assert_diagnostic_fields(event, dict(kind="diagnostic", category=category, status=code, **extra))
                if category == "evaluation":
                    self.assertNotIn("line", event)
                    self.assertNotIn("path", event)
                    self.assertNotIn("code", event)
                if category in ("input", "compile"):
                    self.assertEqual(event["code"], "invalid_input" if category == "input" else "invalid_filter")

    def test_record_read_failures(self):
        # On Linux opening a directory succeeds and the first read fails.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "dir").mkdir()
            (root / "dir" / "keep").write_bytes(b"original")
            (root / "first.csv").write_bytes(b"1\n")
            (root / "keep.json").write_bytes(b"original\n")

            def failure(args, stdout=b"", status=2, category="io"):
                plain = run(self.program, args, cwd=tmp)
                structured = run(self.program, ["--json-errors", *args], cwd=tmp)
                for p in (plain, structured):
                    self.assertEqual((p.returncode, p.stdout), (status, stdout), p.stderr)
                self.assertEqual(len(structured.stderr.splitlines()), 1)
                event = json.loads(structured.stderr)
                message = event.pop("message")
                self.assertTrue(message)
                self.assertEqual(event, dict(kind="diagnostic", file="dir", category=category, status=status))
                if args[:2] == ["--from", "json"] and category == "evaluation":
                    expected = f"jq: error (at dir:0): {json.loads(message)}\n"
                else:
                    expected = f"Error: dir: {message}\n"
                self.assertEqual(plain.stderr, expected.encode())
                return message

            for codec in ("json", "raw", "raw0", "csv", "tsv", "logfmt"):
                flags = ["--from", codec]
                for mode, query in [("-c", "."), ("-cs", "."), ("-ncs", "input"), ("-nc", "inputs"),
                                    ("-nc", "reduce inputs as $x (0; . + 1)")]:
                    with self.subTest(codec=codec, mode=mode, query=query):
                        failure([*flags, mode, query, "dir"])
                with self.subTest(codec=codec):
                    lazy = run(self.program, [*flags, "-nc", "1", "dir"], cwd=tmp)
                    self.assertEqual((lazy.returncode, lazy.stdout, lazy.stderr), (0, b"1\n", b""))
                    message = failure([*flags, "-nc", "input", "dir"])
                    later = failure([*flags, "-nc", "try input catch error(.)", "dir"],
                                    status=5, category="evaluation")
                    self.assertEqual(json.loads(later), message)

            args = ["--from", "csv", "-nc", "inputs", "first.csv", "dir"]
            failure(args, b"[1]\n")
            failure(["-o", "keep.json", *args])
            failure(["-i", "--from", "csv", "-c", ".", "dir"])
            self.assertEqual({p.name for p in root.iterdir()}, {"dir", "first.csv", "keep.json"})
            self.assertEqual(list((root / "dir").iterdir()), [root / "dir" / "keep"])
            self.assertEqual((root / "dir" / "keep").read_bytes(), b"original")
            self.assertEqual((root / "first.csv").read_bytes(), b"1\n")
            self.assertEqual((root / "keep.json").read_bytes(), b"original\n")

    def test_last_line_without_newline_has_a_positive_location(self):
        for program in filter(None, [self.program, self.jq]):
            for data in (b"0", b"0\n"):
                result = run(program, ["-c", "1 / ."], data)
                line = 0 if program == self.jq and data == b"0" else 1
                self.assertEqual((result.returncode, result.stdout), (5, b""))
                self.assertIn(f"(at <stdin>:{line})".encode(), result.stderr)

    def test_truncated_records_are_input_errors(self):
        for codec, data in [("json", b"["), ("json", b'{"n":'), ("json", b'"\\u123')]:
            with self.subTest(codec=codec, data=data), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp, "bad")
                path.write_bytes(data)
                for mode, query in [("-ci", "."), ("-nc", "inputs")]:
                    args = ["--from", codec, mode, query, "bad"]
                    p = run(self.program, ["--json-errors", *args], cwd=tmp)
                    self.assertEqual((p.returncode, p.stdout), (5, b""))
                    event = json.loads(p.stderr)
                    self.assertEqual((event["kind"], event["file"], event["status"], event["category"],
                                      event["code"]), ("diagnostic", "bad", 5, "input", "invalid_input"))
                    plain = run(self.program, args, cwd=tmp)
                    expected = f"Error: bad: {event['message']}\n".encode()
                    if mode == "-nc" and data.startswith((b"[", b"{")):
                        expected = (f"jq: error (at bad:0): Unfinished JSON term at EOF at line 1, "
                                    f"column {len(data)}\n").encode()
                    self.assertEqual((plain.returncode, plain.stdout, plain.stderr), (5, b"", expected))
                    self.assertEqual(list(Path(tmp).iterdir()), [path])
                    self.assertEqual(path.read_bytes(), data)

    def test_caught_input_does_not_label_later_errors(self):
        def failure(codec, data, query):
            args = ["--from", codec, "-nc", query]
            p = run(self.program, ["--json-errors", *args], data)
            self.assertEqual((p.returncode, p.stdout), (5, b""))
            self.assertEqual(len(p.stderr.splitlines()), 1)
            event = json.loads(p.stderr)
            self.assertEqual((event["kind"], event["status"]), ("diagnostic", 5))
            plain = run(self.program, args, data)
            expected = "Error: " + event["message"]
            if codec == "json" and event["category"] == "input":
                expected = "jq: error (at <stdin>:0): Unfinished JSON term at EOF at line 1, column 1"
            if codec == "json" and event["category"] == "evaluation":
                at = "<stdin>:1" if "input" in query else "<unknown>"
                expected = f"jq: error (at {at}): {json.loads(event['message'])}"
            self.assertEqual((plain.returncode, plain.stdout, plain.stderr), (5, b"", (expected + "\n").encode()))
            return event

        for codec, text in [("yaml", "["), ("toml", "x = [")]:
            with self.subTest(codec=codec):
                data = text.encode()
                parse = f"{json.dumps(text)} | from{codec}"
                direct = failure(codec, data, "input")
                self.assertEqual((direct["category"], direct["code"]), ("input", "invalid_input"))
                local = failure(codec, data, parse)
                self.assertEqual(local["message"], direct["message"])
                self.assertEqual(local["category"], "evaluation")
                self.assertNotIn("code", local)
                for read in ("input", "inputs", "reduce inputs as $x (0; . + $x)"):
                    if read != "input":
                        self.assertEqual(failure(codec, data, read), direct)
                    self.assertEqual(failure(codec, data, f"(try {read} catch empty), ({parse})"), local)
                p = run(self.program, ["--json-errors", "--from", codec, "-nc", 'try input catch "ok"'], data)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b'"ok"\n', b""))

        direct = failure("json", b"[", "input")
        self.assertEqual((direct["line"], direct["byte"], direct["code"]), (1, 1, "invalid_input"))
        later = failure("json", b"[", 'try input catch error("other")')
        self.assertEqual(later, failure("json", b"[", 'error("other")'))
        for field in ("code", "line", "byte", "column", "path"):
            self.assertNotIn(field, later)

    def test_suspended_pattern_keys_share_the_recursion_limit(self):
        message = b"recursion depth limit exceeded (256)"
        def pattern(count):
            return ". as [" + ",".join(f"$x{i}" for i in range(count)) + "] | $x0"

        p = run(self.program, ["-c", pattern(256)], b"[1]\n")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"1\n", b""))
        p = run(self.program, ["-c", "try (" + pattern(257) + ") catch ."], b"[]\n")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b'"' + message + b'"\n', b""))
        # A flat list can consume the process stack without deep syntax.
        code = "if . then (" + pattern(8000) + ") else ([2] | . as [$v] | $v) end"
        p = run(self.program, ["-c", code], b"[]\nfalse\n")
        self.assertEqual((p.returncode, p.stdout, p.stderr),
                         (5, b"2\n", b"jq: error (at <stdin>:1): " + message + b"\n"))

    def test_recursive_update_rejects_changed_parents_and_keeps_other_records(self):
        query = ".. |= {a:.}"
        data = b"[1]\n2\n"
        p = run(self.program, ["-c", query], data)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (
            5, b'{"a":2}\n', b"jq: error (at <stdin>:1): Cannot index object with number (0)\n",
        ))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rows"
            path.write_bytes(data)
            p = run(self.program, ["-ic", query, path])
            self.assertEqual((p.returncode, p.stdout, path.read_bytes()), (5, b"", data))
            self.assertIn(b"Cannot index object with number (0)", p.stderr)

    def test_recursive_calls_report_errors_and_reuse_tail_frames(self):
        message = b"recursion depth limit exceeded (256)"
        for query in [
            "def f($n): if $n==0 then 0 else 1+f($n-1) end; f(10000)",
            "def f(g): if .==0 then . else .-1|f(g) end; 3000|f(.)",
            "def f: f; path(f)",
            "def f: f; f |= .",
            "path(recurse(.)) | empty",
            "path(while(true;.)) | empty",
            "recurse(.) |= .",
            "while(true;.) |= .",
            "def f: [f]; f",
            "def f($n): f(f($n)); f(1)",
        ]:
            with self.subTest(query=query):
                p = run(self.program, ["-nc", query])
                self.assertEqual((p.returncode, p.stdout), (5, b""))
                self.assertIn(message, p.stderr)
        p = run(self.program, ["-nc", "def f: f, .; first(f)"])
        self.assertEqual((p.returncode, p.stdout), (5, b""))
        self.assertIn(b"pending branch limit exceeded (16384)", p.stderr)
        for program in filter(None, [self.program, self.jq]):
            query = 'def f: "f", def g: "g", f, g; g; nth(10000; f)'
            p = run(program, ["-nc", query])
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b'"f"\n', b""))
        query = "def f: [f]; if . == 0 then f else . end"
        p = run(self.program, ["-c", query], b"0\n1\n0\n2\n")
        self.assertEqual((p.returncode, p.stdout, p.stderr.count(message)), (5, b"1\n2\n", 2))
        p = run(self.program, ["-nc", "def f: [f]; (try f catch .), 42"])
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b'"' + message + b'"\n42\n', b""))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rows"
            original = b"1\n0\n"
            path.write_bytes(original)
            p = run(self.program, ["-ic", query, path])
            self.assertEqual((p.returncode, path.read_bytes()), (5, original))
        for program in filter(None, [self.program, self.jq]):
            query = "def f($n): if $n==0 then . else f($n-1) end; 9|f(50000)"
            p = run(program, ["-nc", query])
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"9\n", b""))

    def test_empty_prefix_preserves_fold_updates_and_shadowing(self):
        for program in filter(None, [self.program, self.jq]):
            for query, expected in [
                ("reduce range(100000) as $x ([]; empty, . + [$x]) | [length,first,last]",
                 b"[100000,0,99999]\n"),
                ("[foreach range(3) as $x ([]; empty, . + [$x])]", b"[[0],[0,1],[0,1,2]]\n"),
                ("def empty: 9; [foreach (1,2) as $x (0; empty, . + $x)]", b"[9,1,9,3]\n"),
                ("try reduce (1,2) as $n ({}; empty, .a /= 0) catch type", b'"string"\n'),
            ]:
                with self.subTest(program=program, query=query):
                    p = run(program, ["-nc", query])
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""))

    def test_counter_updates_match_ordinary_evaluation(self):
        rows = b'{"k":"a","v":3}\n{"k":"b","v":0}\n{"k":"a","v":1}\n'
        for op in ("reduce", "foreach"):
            for seed, update, data in [
                ("{}", ".[$r.k] += 1", rows),
                ("{}", ".[$r.k].n += 1", rows),
                ("{}", ".[$r.k] //= $r.v", rows),
                ("{}", ".[$r.k] = ((.[$r.k] // 0) + 1)", rows),
                ("{}", ".[$r.k] |= ((. // 0) + 1)", rows),
                ("{}", ".[$r.k] |= (. + 1, error(4))", rows),
                ("{a:1,b:2}", ".[$r.k] |= empty", rows),
                ("{}", ".[$r.k] = .", rows),
                ("{}", ".[$r.k] = $r.v", rows),
                ("{a:false,b:0}", ".[$r.k] //= $r.v", rows),
                ("{}", ".[$r.k] = (1 / $r.v)", b'{"k":false,"v":0}\n'),
                ("{a:9,b:4}", ".[$r.k] /= $r.v", rows),
                ("{}", ".[$r.k] += 1", rows + b'{}\n'),
                ("{}", ".[$r.k]? += 1", rows + b'{}\n'),
                ("{}", ".[$r.k] = (0, 1)", rows),
            ]:
                with self.subTest(op=op, update=update, seed=seed, data=data):
                    def observe(program, step):
                        p = run(program, ["-nc", f"{op} inputs as $r ({seed}; {step})"], data)
                        return p.returncode, p.stdout, p.stderr
                    direct = observe(self.program, update)
                    # A user-defined identity forces the ordinary update.
                    self.assertEqual(direct, observe(self.program, f"def id: .; id | ({update})"))
                    if self.jq:
                        self.assertEqual(direct, observe(self.jq, update))
        for step in [".a[$r] = 2", ".a[$r] += 1", ".a[$r].v += 1"]:
            # An array key has different read and write semantics.
            def capture(body):
                p = run(self.program, ["-nc", f"reduce inputs as $r ({{a:[1]}}; {body})"], b'[1]\n')
                return p.returncode, p.stdout, p.stderr
            self.assertEqual(capture(step), capture(f"def id: .; id | ({step})"))

    def test_fold_prefetch_failure(self):
        data = b"[1,]"
        message = "input starting at line 1: expected JSON value at byte 3"
        files = {"bad.json": data, "keep.json": b"KEEP\n"}

        def check(query, source, edit=()):
            for flags in ([], ["--json-errors"]):
                case = self.subTest(query=query, source=source, edit=edit, flags=flags)
                with case, tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    for name, content in files.items():
                        (root / name).write_bytes(content)
                    args = [*flags, *edit, "-nc", query]
                    if source != "<stdin>":
                        args.append(source)
                    p = run(self.program, args, data if source == "<stdin>" else b"", cwd=tmp)
                    final = files.copy()
                    if init == "empty" and edit:
                        final[source if edit[0] == "-i" else edit[1]] = b""
                    self.assertEqual({f.name: f.read_bytes() for f in root.iterdir()}, final)
                    if init == "empty":
                        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))
                        continue
                    io = source == "."
                    status = 2 if io else 5
                    self.assertEqual((p.returncode, p.stdout), (status, b""), p.stderr)
                    if flags:
                        event = json.loads(p.stderr)
                        expected = dict(kind="diagnostic", status=status, file=source)
                        if io:
                            self.assertTrue(event.pop("message"))
                            expected.update(category="io")
                        else:
                            expected.update(category="input", code="invalid_input",
                                            line=1, byte=3, message=message)
                        self.assertEqual(event, expected)
                    elif io:
                        self.assertTrue(p.stderr.startswith(b"Error: .: "), p.stderr)
                    else:
                        prefix = "" if source == "<stdin>" else source + ": "
                        self.assertEqual(p.stderr, f"Error: {prefix}{message}\n".encode())

        for op in ("reduce", "foreach"):
            for init in ("input", "inputs", "empty", "0"):
                query = f"{op} input as $r ({init}; [.,$r])"
                check(query, "<stdin>")
                check(query, ".")
                for edit in ([], ["-i"], ["-o", "keep.json"], ["-o", "new.json"]):
                    check(query, "bad.json", edit)

    def test_fold_prefetch_order_and_laziness(self):
        for op in ("reduce", "foreach"):
            query = f"{op} input as $r (input; [.,$r])"
            for code, data, prefix in [
                (query, b"", b""),
                (f"{op} input as $r (inputs; [.,$r])", b"1 2 3\n", b"[1,2]\n"),
            ]:
                for program in filter(None, [self.program, self.jq]):
                    with self.subTest(program=program, code=code, data=data):
                        p = run(program, ["-nc", code], data)
                        self.assertEqual((p.returncode, p.stdout), (5, prefix))
                        self.assertTrue(p.stderr.endswith(b"): break\n"), p.stderr)
                p = run(self.program, ["--json-errors", "-nc", code], data)
                event = json.loads(p.stderr)
                self.assertEqual((p.returncode, p.stdout, event["category"], event["message"]),
                                 (5, prefix, "evaluation", "break"))
            for code, data, expected in [
                (query, b"1\n2\n", b"[1,2]\n"),
                (f'try ({query}) catch "caught"', b"[1,]", b'"caught"\n'),
                (f"def input: 7; {query}", b"[1,]", b"[7,7]\n"),
                (f"{op} inputs as $r (empty; .)", b"[1,]", b""),
                (f"{op} (input | .) as $r (empty; .)", b"[1,]", b""),
            ]:
                for flags in ([], ["--json-errors"]):
                    with self.subTest(code=code, data=data, flags=flags):
                        p = run(self.program, [*flags, "-nc", code], data)
                        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""))

    def test_leaf_validates_the_whole_record_before_emitting(self):
        path = ".usage.total_tokens"
        ordinary = ". as $r | $r.usage.total_tokens"
        for query, kind in [(path, "path"), (ordinary, "records")]:
            plan = run(self.program, ["--explain", "-ce", query])
            self.assertEqual(json.loads(plan.stdout)["plan"], kind)
        prefix = br'{"usage":{"total_tokens":1,"total_\u0074okens":2},"tail":'
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "log.jsonl"
            for tail, offset in [(b'[1]', 0), (b'[1,]', 60), (br'"\q"', 59)]:
                data = prefix + tail + b"}\n"
                source.write_bytes(data)
                for files in [[], [source.name]]:
                    with self.subTest(tail=tail, files=files):
                        results = []
                        for query in (path, ordinary):
                            p = run(self.program, ["--json-errors", "-ce", query, *files],
                                    b"" if files else data, cwd=tmp)
                            results.append((p.returncode, p.stdout, p.stderr))
                        self.assertEqual(*results)
                        if not offset:
                            self.assertEqual(results[0], (0, b"2\n", b""))
                        else:
                            self.assertEqual(results[0][:2], (5, b""))
                            error = json.loads(results[0][2])
                            self.assertEqual((error["line"], error["byte"], error["file"]),
                                             (1, offset, source.name if files else "<stdin>"))

    def test_leaf_last_ancestor_wins_across_refills(self):
        rows = [b'{"usage":[], "usage":{"total_tokens":123}}',
                br'{"usage":{"total_tokens":7},"\u0075sage":{}}',
                br'{"usage":{"total_tokens":true},"usage":null}',
                b'{"usage":{"total_tokens":123456789012345678901234567890}}',
                b'{"usage":{"total_tokens":"' + b"x" * 65539 + b'"}}',
                b'{"usage":false}', b'{"usage":{"total_tokens":91}}']
        data = b"\n".join(rows) + b"\n"
        for flags in [["-ce"], ["--json-errors", "-ce"]]:
            args = ".usage.total_tokens"
            p = run(self.program, [*flags, args], data)
            whole = run(self.program, [*flags, ". as $r | $r" + args], data)
            self.assertEqual((p.returncode, p.stdout, p.stderr),
                             (whole.returncode, whole.stdout, whole.stderr))
            self.assertEqual(p.returncode, 5)
            self.assertEqual(p.stdout.splitlines()[:3], [b"123", b"null", b"null"])
            self.assertTrue(p.stdout.endswith(b'"\n91\n'))
        if self.jq:
            valid = b"\n".join(rows[:5]) + b"\n"
            expected = run(self.jq, ["-ce", args], valid)
            self.assertEqual((expected.returncode, expected.stderr), (0, b""))
            self.assertEqual(expected.stdout + b"91\n", p.stdout)

    def test_path_alternative_input_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = {"bad.json": b"[1,]", "prefix.json": b'"a"\n[1,]',
                     "keep.json": b"KEEP\n"}
            for name, data in files.items():
                (root / name).write_bytes(data)

            def check(name, query, *, edit=(), stdout=b""):
                flags = ["--from", "csv"] if name == "." else []
                args = [*flags, *edit, "-nc", query, name]
                status = 2 if name == "." else 5

                def failed(command):
                    p = run(self.program, command, cwd=tmp)
                    self.assertEqual((p.returncode, p.stdout), (status, stdout), p.stderr)
                    self.assertEqual({p.name: p.read_bytes() for p in root.iterdir()}, files)
                    return p.stderr

                plain = failed(args)
                event = json.loads(failed(["--json-errors", *args]))
                message = event.pop("message")
                self.assertTrue(message)
                expected = dict(kind="diagnostic", status=status, file=name, category="io")
                if status == 5:
                    expected.update(category="input", code="invalid_input")
                    if name.endswith(".json"):
                        expected.update(line=2 if name == "prefix.json" else 1, byte=3)
                self.assertEqual(event, expected)
                self.assertEqual(plain, f"Error: {name}: {message}\n".encode())
                return message

            for name in ("bad.json", "."):
                direct = check(name, "path(.[input])")
                for read in ("input", "inputs"):
                    left = f".[{read}] // .x"
                    for query in (f"path({left})", f"({left}) = 1", f"({left}) |= ."):
                        with self.subTest(file=name, query=query):
                            self.assertEqual(check(name, query), direct)
                            for target in ("keep.json", "new.json"):
                                self.assertEqual(check(name, query, edit=("-o", target)), direct)
                            if name != ".":
                                self.assertEqual(check(name, query, edit=("-i",)), direct)

            # A successful output may precede the failing probe. The keys
            # inspected by the probe itself must not leak onto stdout.
            check("prefix.json", "input, path(.[input] // .x)", stdout=b'"a"\n')
            check("prefix.json", "path(.[inputs] // .x)")
            check("prefix.json", "input, path(.[input] // .x)", edit=("-o", "keep.json"))
            check("prefix.json", "(.[inputs] // .x) |= .", edit=("-i",))

    def test_path_alternative_catches_and_selection(self):
        for query, data, output in [
            ('try path(.[input] // .x) catch "caught"', b"[1,]", b'"caught"\n'),
            ('try ((.[inputs] // .x) = 1) catch "caught"', b"[1,]", b'"caught"\n'),
            ('try ((.[input] // .x) |= .) catch "caught"', b"[1,]", b'"caught"\n'),
            ('path(.[try input catch "b"] // .x)', b"[1,]", b'["x"]\n'),
            ('{"a":false,"x":7} | (.a // .x) |= .+1', b"", b'{"a":false,"x":8}\n'),
            ('{"a":null,"x":7} | (.a // .x) = 1', b"", b'{"a":null,"x":1}\n'),
            ('{"a":1,"b":2,"x":3} | path(.[input] // .x), input', b'"a" "b" "c"', b'["a"]\n"b"\n'),
        ]:
            for flags in ([], ["--json-errors"]):
                with self.subTest(query=query, flags=flags):
                    p = run(self.program, [*flags, "-nc", query], data)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, output, b""))

    def test_group_failure_preserves_the_destination_and_reports_the_input(self):
        data = b"1 2 1\n" * 64
        query = "group_by(.) | map(length)"
        flags = ["-cs", "--json-errors", "--group-stats", "--max-group-bytes", "1024", "-o", "old.json"]
        for rows, args, expr, status, category, code in [
            (data, ["--no-spill"], query, 5, "evaluation", "spill_disabled"),
            (data, ["--spill-dir", "missing"], query, 2, "io", "spill_io_error"),
            (data + b"[1,]", ["--no-spill"], query, 5, "input", "invalid_input"),
            (data + b"[1,]", ["--spill-dir", "missing"], query, 2, "io", "spill_io_error"),
            (b'"bad"', [], "group_by(.v) | map(length)", 5, "evaluation", None),
        ]:
            with self.subTest(args=args, code=code, bad_tail=rows.endswith(b"]")), tempfile.TemporaryDirectory() as tmp:
                Path(tmp, "logs.json").write_bytes(rows)
                output = Path(tmp, "old.json")
                output.write_bytes(b"old\n")
                output.chmod(0o640)
                p = run(self.program, [*flags, *args, expr, "logs.json"], cwd=tmp)
                self.assertEqual((p.returncode, p.stdout), (status, b""))
                self.assertEqual(output.read_bytes(), b"old\n")
                self.assertEqual(output.stat().st_mode & 0o777, 0o640)
                self.assertEqual(sorted(os.listdir(tmp)), ["logs.json", "old.json"])
                event = json.loads(p.stderr)
                self.assertEqual(event["kind"], "diagnostic")
                self.assertEqual(event["file"], "logs.json")
                self.assertEqual((event["category"], event["status"]), (category, status))
                if code is None:
                    self.assertNotIn("code", event)
                    self.assertEqual(event["message"], 'Cannot index string with string ("v")')
                else:
                    self.assertEqual(event["code"], code)
                if category == "input":
                    self.assertEqual((event["line"], event["byte"]), (65, 3))

    def test_group_error_codes(self):
        query = "group_by(.) | map(length)"
        budget = ["-cs", "--max-group-bytes", "1024"]
        large = json.dumps("x" * 2048).encode()
        small = b"1 2 1\n" * 64
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp, "missing")
            for args, data, status, category, code, expected_stdout in [
                ([*budget, "."], b"", 2, "usage", "unsupported_group_plan", b""),
                ([*budget, "length"], b"", 2, "io", "unsupported_group_plan", b""),
                (["-cs", "--max-groups", "1", query], b"1 1 2", 5, "evaluation", "group_limit_exceeded", b""),
                ([*budget, "--max-groups", "1", query], small, 5, "evaluation", "group_limit_exceeded", b""),
                ([*budget, query], large, 5, "evaluation", "group_budget_exceeded", b""),
                ([*budget, "--no-spill", query], large, 5, "evaluation", "group_budget_exceeded", b""),
                ([*budget, "--no-spill", query], small, 5, "evaluation", "spill_disabled", b""),
                ([*budget, "--spill-dir", missing, query], small, 2, "io", "spill_io_error", b""),
                ([*budget, "--no-spill", query], small + b"[1,]", 5, "input", "invalid_input", b""),
                (["-ne", "length(1)"], b"", 3, "compile", "invalid_filter", b""),
                (["-ce", "."], b"1\n[1,]", 5, "input", "invalid_input", b"1\n"),
            ]:
                with self.subTest(args=args, code=code):
                    plain = run(self.program, args, data)
                    p = run(self.program, ["--json-errors", *args], data)
                    self.assertEqual((plain.returncode, plain.stdout), (status, expected_stdout))
                    self.assertEqual((p.returncode, p.stdout), (status, expected_stdout))
                    event = json.loads(p.stderr)
                    self.assertEqual((event["status"], event["category"], event["code"]), (status, category, code))
                    if category == "input":
                        line = data.count(b"\n") + 1
                        expected = f"jq: parse error: Expected another array element at line {line}, column 4\n"
                    else:
                        expected = f"Error: {event['message']}\n"
                    self.assertEqual(plain.stderr, expected.encode())
                    # Reuse the exact message in a user error and in a catch.
                    source = f"error({json.dumps(event['message'])})"
                    for expr in (source, "try input catch " + source):
                        fake = run(self.program, ["--json-errors", "-n", expr], b"[1,]")
                        self.assertEqual(fake.returncode, 5)
                        err = json.loads(fake.stderr)
                        self.assertEqual(err["category"], "evaluation")
                        self.assertNotIn("code", err)
        for flags, data, expected in [
            (["-cs", "--max-groups", "1"], b"1 1", b"[2]\n"),
            (budget, small, b"[128,64]\n"),
        ]:
            p = run(self.program, ["--json-errors", *flags, query], data)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""))

    def test_distinct_group_limit_and_input_priority(self):
        query = "group_by(.) | map(length)"
        for budget in ([], ["--max-group-bytes", "128"]):
            args = ["--json-errors", "-cs", *budget, "--max-groups"]
            # At the cap, both the last key and an earlier key must still match.
            for limit, data, expected in [
                ("0", b"", b"[]\n"),
                ("1", b"1 1\n", b"[2]\n"),
                ("2", b"2 1 2\n", b"[1,2]\n"),
            ]:
                p = run(self.program, [*args, limit, query], data)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""))
            for data, details in [
                (b"1 1 2\n", dict(category="evaluation", code="group_limit_exceeded",
                                  message="streaming group limit exceeded (--max-groups 1)")),
                (b"1 2 [1,]\n", dict(category="input", code="invalid_input", line=1, byte=7,
                                     message="input starting at line 1: expected JSON value at byte 7")),
            ]:
                p = run(self.program, [*args, "1", query], data)
                self.assertEqual((p.returncode, p.stdout), (5, b""))
                self.assertEqual(json.loads(p.stderr), dict(kind="diagnostic", file="<stdin>", status=5, **details))

    def test_group_cap_unbounded_zero_and_below_limit(self):
        query = "group_by(.) | map(length)"
        for budget in ([], ["--max-group-bytes", "1024"]):
            for cap, data, output in [
                (None, b"1 2", b"[1,1]\n"),
                ("0", b"1", b""),
                ("2", b"1 1", b"[2]\n"),
            ]:
                limit = [] if cap is None else ["--max-groups", cap]
                with self.subTest(budget=budget, cap=cap, data=data):
                    p = run(self.program, ["--json-errors", "-cs", *budget, *limit, query], data)
                    self.assertEqual((p.returncode, p.stdout), (5 if cap == "0" else 0, output))
                    if cap == "0":
                        self.assertEqual(json.loads(p.stderr), dict(
                            kind="diagnostic", file="<stdin>", status=5, category="evaluation",
                            code="group_limit_exceeded", message="streaming group limit exceeded (--max-groups 0)"))
                    else:
                        self.assertEqual(p.stderr, b"")

    def test_single_row_byte_boundary(self):
        query = "group_by(.) | length"
        flags = ["--json-errors", "-cs", "--group-stats", "--max-group-bytes"]
        sample = run(self.program, [*flags, "4096", query], b"1")
        unit = json.loads(sample.stderr)["peak_bytes"]
        for policy in ([], ["--no-spill"]):
            fit = run(self.program, [*flags, str(unit), *policy, query], b"1")
            self.assertEqual((fit.returncode, fit.stdout), (0, b"1\n"))
            self.assertNotIn("code", json.loads(fit.stderr))
            short = run(self.program, [*flags, str(unit - 1), *policy, query], b"1")
            self.assertEqual((short.returncode, short.stdout), (5, b""))
            self.assertEqual(json.loads(short.stderr)["code"], "group_budget_exceeded")

    def test_downstream_group_uses_the_shared_budget(self):
        first = "group_by(.id) | map(.[0].x)"
        both = first + " | group_by(.) | map(length)"
        flags = ["-cs", "--json-errors", "--group-stats", "--max-group-bytes"]
        data = "".join('{"id":%d,"x":%d}\n' % (i, i % 3) for i in range(8))
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "logs.json").write_text(data)
            for limit, policy, query, status, expected in [
                (1024, ["--no-spill"], first, 0, b"[0,1,2,0,1,2,0,1]\n"),
                (1024, ["--no-spill"], both, 5, b""),
                (1024, ["--spill-dir", "missing"], both, 2, b""),
                (1024, ["--spill-dir", "."], both, 0, b"[3,3,2]\n"),
                (4096, ["--no-spill"], both, 0, b"[3,3,2]\n"),
            ]:
                with self.subTest(limit=limit, policy=policy, query=query):
                    p = run(self.program, [*flags, str(limit), *policy, query, "logs.json"], cwd=tmp)
                    self.assertEqual((p.returncode, p.stdout), (status, expected))
                    self.assertEqual(os.listdir(tmp), ["logs.json"])
                    event = json.loads(p.stderr)
                    self.assertEqual(event["file"], "logs.json")
                    if status:
                        reason = ("io", "spill_io_error") if status == 2 else ("evaluation", "spill_disabled")
                        self.assertEqual((event["kind"], event["status"]), ("diagnostic", status))
                        self.assertEqual((event["category"], event["code"]), reason)
                        continue
                    self.assertEqual(event["kind"], "group-stats")
                    self.assertEqual(event["group_count"], 8)
                    self.assertEqual(event["output_rows"], 1)
                    self.assertEqual(event["output_bytes"], len(expected))
                    self.assertEqual(event["limit_bytes"], limit)
                    self.assertLessEqual(event["peak_bytes"], limit)
                    if query == both:
                        self.assertGreater(event["peak_pipeline_bytes"], 0)
                    else:
                        self.assertEqual(event["peak_pipeline_bytes"], 0)
                    if policy == ["--spill-dir", "."]:
                        self.assertGreater(event["spill_bytes"], 0)
                    else:
                        self.assertEqual(event["spill_bytes"], 0)

    def test_nested_group_remaining_budget(self):
        query = "group_by(.k) | map({key:.[0].k, items: (group_by(.s)|map(.[0].n))}) | .[]"
        flags = ["-cs", "--max-group-bytes", "512", "--group-stats"]
        for width, code, message in [
            (84, "group_budget_exceeded", "group accumulator exceeds --max-group-bytes 512 (--no-spill)"),
            (86, "spill_disabled", "group buffer exceeds --max-group-bytes 512 (--no-spill)"),
            (1024, "group_budget_exceeded", "projected row exceeds --max-group-bytes 512"),
        ]:
            digits = b"0" * width
            data = b'{"k":"a","s":1,"n":"' + digits + b'"}\n'
            for policy in ([], ["--no-spill"]):
                with self.subTest(width=width, policy=policy):
                    args = [*flags, *policy, query]
                    p = run(self.program, ["--json-errors", *args], data)
                    event = json.loads(p.stderr)
                    if not policy and width < 1024:
                        self.assertEqual((p.returncode, p.stdout), (0, b'{"key":"a","items":["' + digits + b'"]}\n'))
                        self.assertEqual(event["kind"], "group-stats")
                        self.assertNotIn("code", event)
                        self.assertGreater(event["spill_bytes"], 0)
                    else:
                        self.assertEqual((p.returncode, p.stdout), (5, b""))
                        self.assertEqual(event, dict(kind="diagnostic", file="<stdin>", category="evaluation",
                                                     message=message, status=5, code=code))
                        plain = run(self.program, args, data)
                        self.assertEqual((plain.returncode, plain.stdout, plain.stderr),
                                         (5, b"", f"Error: {message}\n".encode()))

    def test_module_syntax_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            broken = root / "broken.jq"
            driver = root / "driver.jq"
            include = 'include "broken"; answer'
            driver.write_text(include + "\n")
            body = b"def answer:             [1,;\n"
            broken.write_bytes(body)
            (root / "good.jq").write_text("def value: 42;")
            (root / "middle.jq").write_text('include "broken"; def wrapper: answer;')

            def check(args, message, *, io_error=False, **position):
                with self.subTest(args=args, position=position):
                    failure = dict(category="io", status=2) if io_error else dict(
                        category="compile", status=3, code="invalid_filter")
                    flags = ["-n", "-L", ".", *args]
                    plain = run(self.program, flags, cwd=tmp)
                    structured = run(self.program, ["--json-errors", *flags], cwd=tmp)
                    for result in (plain, structured):
                        self.assertEqual((result.returncode, result.stdout), (failure["status"], b""))
                    self.assertEqual(plain.stderr, f"Error: {message}\n".encode())
                    self.assertEqual(len(structured.stderr.splitlines()), 1)
                    self.assertEqual(json.loads(structured.stderr), dict(
                        kind="diagnostic", message=message, **failure, **position))

            error = "expected identifier at byte 27"
            for args in [["-f", "./driver.jq"], [include], ['import "broken" as b; b::answer'],
                         ['include "good"; include "broken"; answer']]:
                check(args, f"{broken}: {error}", file=str(broken), byte=27)
            check(["-f", "./broken.jq"], error, file="./broken.jq", byte=27)

            # The message retains the parser's body offset. The structured byte includes the header.
            header = "# 雪\nmodule {};\n".encode()
            broken.write_bytes(header + body)
            check(['import "middle" as m; m::wrapper'], f"{broken}: {error}", file=str(broken), byte=44)
            check(["-f", "./broken.jq"], error, file="./broken.jq", byte=44)

            # A missing terminator can take the parser past EOF into the appended newline and dot.
            broken.write_bytes(header + b"def answer:")
            check([include], f"{broken}: expected ';' at byte 13", file=str(broken), byte=28)

            # Keep the parser's message, but locate the failure in the original module.
            for declaration, message, byte in [
                ('module {broken: };\ndef answer: 2;\n', "expected identifier at byte 9", 22),
                ('include "good" {error: };', "expected identifier at byte 8", 29),
                ('import "good" as ;', "expected a module alias", 23),
                ('import "good";', "expected 'as' after import", 19),
                ('include "good"', "missing ';' after module declaration", 20),
                ('include "bad;', "unterminated string at byte 19", 19),
                (r'include "\uD800";', "unpaired surrogate at byte 17", 17),
                (r'module {title:"\uD800"};', "unpaired surrogate at byte 23", 23),
                ('include -In;', "expected digit at byte 15", 15),
                ('include 0;', "expected a module path string", 14),
            ]:
                source = "# 雪\n" + declaration
                broken.write_text(source, encoding="utf-8")
                for mode in [[], ["--check"], ["--explain"]]:
                    check(mode + [source], message, byte=byte)
                    check(mode + ["-f", "./broken.jq"], message, file="./broken.jq", byte=byte)
                for args in [["--check", "-f", "./driver.jq"], ["--explain", include],
                             ['import "middle" as m; m::wrapper'],
                             ['include "good"; import "broken" as b; b::answer']]:
                    check(args, message, file=str(broken), byte=byte)

            # Once an include succeeds, a subsequent declaration still belongs to the entry.
            query = 'include "good"; import "good" as ;'
            check([query], "expected a module alias", byte=query.rindex(";"))

            # Lookup and cycle errors have no syntax position in a dependency.
            broken.write_text('include "absent";')
            check([include], f"module 'absent' not found (from {broken})")
            broken.write_text('include "broken";')
            check(["-f", "./driver.jq"], f"cyclic module import: {broken}", file="./driver.jq")

            # A module read failure occurs before the parser can supply a byte offset.
            broken.write_bytes(b"# \xff\ndef answer: 42;\n")
            driver.write_text('include "middle"; wrapper')
            reason = "stream did not contain valid UTF-8"
            for mode in [[], ["--check"], ["--explain"]]:
                for caller in [[include], ['import "middle" as m; m::wrapper'], ["-f", "./driver.jq"]]:
                    check(mode + caller, f"{broken}: {reason}", file=str(broken))
                check(mode + ["-f", "./broken.jq"], f"./broken.jq: {reason}",
                      io_error=True, file="./broken.jq")

            # A successful import must leave later errors in the caller's own context.
            driver.write_text('include "good"; [1,;')
            check(["-f", "./driver.jq"], "expected identifier at byte 3", file="./driver.jq", byte=19)
            check(['include "good"; missing'], "undefined filter: missing/0")
            success = run(self.program, ["--json-errors", "-n", "-L", ".", 'import "good" as g; g::value'], cwd=tmp)
            self.assertEqual((success.returncode, success.stdout, success.stderr), (0, b"42\n", b""))

            # A failed data import has its own filename and no filter byte.
            library = root / "lib: 雪"
            library.mkdir()
            data = library / "data.json"
            data.write_bytes(b'{"ok":1}\n{"x":]\n')
            (root / "ok.json").write_bytes(b'1\n')
            load = 'import "data" as $cfg; '
            (root / "config.jq").write_text(load + 'def config: $cfg;')
            for query in [load + '$cfg', 'import "ok" as $ok; include "config"; config']:
                driver.write_text(query)
                for mode in [[], ["--check"], ["--explain"]]:
                    for caller in [[query], ["-f", "./driver.jq"]]:
                        check(["-L", library.name, *mode, *caller],
                              f"{data}: expected JSON value at byte 14", file=str(data))

            # No data location should leak into lookup, caller or imported filter errors.
            check(['import "absent" as $cfg; $cfg'], "module 'absent' not found (from <inline>)")
            driver.write_text('import "ok" as $cfg; [1,;')
            check(["-f", "./driver.jq"], "expected identifier at byte 3", file="./driver.jq", byte=24)
            broken.write_bytes(body)
            check(['import "ok" as $cfg; ' + include], f"{broken}: {error}", file=str(broken), byte=27)

    def test_builtin_inventory(self):
        from filters import reference_signatures
        from upstream.registry import probe

        p = run(self.program, ["-nc", "builtins"])
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        entries = json.loads(p.stdout)
        self.assertEqual(entries, sorted(set(entries)))
        found = set()
        for entry in entries:
            self.assertRegex(entry, r"^@?[A-Za-z][A-Za-z0-9_]*/(0|[1-9][0-9]*)$")
            name, arity = entry.split("/")
            found.add((name, int(arity)))
            # Resolve every reported signature without running input, halt, etc.
            probe(self.program, name, int(arity), True)
        for stable in (True, False):
            self.assertFalse(reference_signatures(stable) - found)
        self.assertTrue({"builtins/0", "trimstr/1", "sum/0", "sum/1", "fromstream/1",
                         "tostream/0", "truncate_stream/1", "@html/0", "recurse/2",
                         "true/0", "false/0", "null/0", "empty/0", "input_line_number/0"} <= set(entries))
        for name, arity in [("builtins", 1), ("length", 1), ("range", 4), ("rjaq_missing", 0)]:
            probe(self.program, name, arity, False)

        for query in ["builtins", "def extra(f): f; def length: 3; builtins",
                      "def wrapper(f): f; wrapper(builtins)", "1 as $private | builtins"]:
            result = run(self.program, ["-nc", query])
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, p.stdout, b""))
        with tempfile.TemporaryDirectory() as root:
            Path(root, "demo.jq").write_text("def helper: 42; def catalog: builtins;")
            result = run(self.program, ["-nc", "-L", root, 'import "demo" as d; d::catalog'])
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, p.stdout, b""))
        with tempfile.TemporaryFile() as source:
            source.write(b'{"unread":true}\n')
            source.seek(0)
            result = subprocess.run([self.program, "-nc", "builtins"], stdin=source,
                                    capture_output=True, timeout=5)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, p.stdout, b""))
            self.assertEqual(source.tell(), 0)

        for program in filter(None, [self.program, self.jq]):
            query = 'builtins | [length > 10, any(.=="builtins/0"), any(.[:1]=="_")]'
            result = run(program, ["-nc", query])
            self.assertEqual((result.returncode, result.stdout, result.stderr),
                             (0, b"[true,true,false]\n", b""))

    def assert_group_counts(self, stats, counts, size):
        for key, expected in zip(("input_rows", "group_count", "output_rows", "output_bytes"), (*counts, size)):
            self.assertIn(key, stats)
            self.assertTrue(same(stats[key], expected), f"{key}: expected {expected!r}, got {stats[key]!r}")

    def test_group_count_types(self):
        for n in (0, 1):
            counts = (n, n, n)
            stats = dict(input_rows=n, group_count=n, output_rows=n, output_bytes=n)
            self.assert_group_counts(stats, counts, n)
            for key in stats:
                for value in (bool(n), float(n)):
                    with self.subTest(key=key, value=value), self.assertRaisesRegex(AssertionError, key):
                        self.assert_group_counts({**stats, key: value}, counts, n)

    def test_logical_group_counts(self):
        group = "group_by(.) | map(length)"
        for data, tail, extra, output, counts, status in [
            (b"", "", [], b"[]\n", (0, 0, 1), 0),
            (b"", " | .[]", ["-e"], b"", (0, 0, 0), 4),
            (b"1 2 1", "", [], b"[2,1]\n", (3, 2, 1), 0),
            (b"1 2 1", " | .[]", ["-j"], b"21", (3, 2, 2), 0),
            (b"1 " * 10 + b"2", " | .[]", ["-j"], b"101", (11, 2, 2), 0),
            (b"1 2 3 1", " | " + group, [], b"[2,1]\n", (4, 3, 1), 0),
            (b"1 2 1", " | reverse | .[], false", ["-e"], b"1\n2\nfalse\n", (3, 2, 3), 1),
        ]:
            with self.subTest(data=data, tail=tail):
                args = ["-cs", "--max-group-bytes", "4096", *extra, group + tail]
                quiet = run(self.program, args, data)
                self.assertEqual((quiet.returncode, quiet.stdout, quiet.stderr), (status, output, b""))
                p = run(self.program, ["--json-errors", "--group-stats", *args], data)
                self.assertEqual((p.returncode, p.stdout), (status, output))
                stats = json.loads(p.stderr)
                self.assertEqual((stats["kind"], stats["file"], stats["plan"]),
                                 ("group-stats", "<stdin>", "aggregate"))
                self.assert_group_counts(stats, counts, len(output))

    def assert_plain_statistics_error(self, stderr, path, message):
        # The filename in the final diagnostic contains a literal newline.
        first, second, tail = stderr.split(b"\n", 2)
        # A bare CR cannot hide a suffix of either JSON record.
        for record in (first, second):
            self.assertIsInstance(json.loads(record), dict)
        self.assertIsInstance(message, str)
        self.assertTrue(message)
        self.assertEqual(tail, f"Error: {path}: {message}\n".encode())

    def test_plain_statistics_error_tail(self):
        prefix = b'{"n":1}\n{"n":2}\n'
        path = 'b"\n.json'
        tail = b'Error: b"\n.json: bad input\n'
        self.assert_plain_statistics_error(prefix + tail, path, "bad input")
        for suffix in (b"\rbroken", b'\r{"ignored":1}'):
            for row in (0, 1):
                lines = prefix.split(b"\n")
                lines[row] += suffix
                with self.subTest(row=row, suffix=suffix), self.assertRaises(json.JSONDecodeError):
                    self.assert_plain_statistics_error(b"\n".join(lines) + tail, path, "bad input")
        for wrong in (b"", tail * 2, b"Error: other.json: bad input\n", tail[:-1],
                      tail.replace(b"bad input", b""), tail.replace(b"bad input", b"unrelated")):
            with self.subTest(tail=wrong), self.assertRaises(AssertionError):
                self.assert_plain_statistics_error(prefix + wrong, path, "bad input")

    def test_joined_json_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "a").write_bytes(b"1\n2\n")
            Path(tmp, "empty").write_bytes(b"")
            Path(tmp, "b").write_bytes(b"3\n")
            for flags, query, expected in [
                ("-sc", ".", b"[1,2,4,3]\n"),
                ("-sc", "length", b"4\n"),
                ("-nc", "[inputs]", b"[1,2,4,3]\n"),
                ("-nc", "reduce inputs as $x (0; .+$x)", b"10\n"),
                ("-nsc", "[inputs]", b"[[1,2,4,3]]\n"),
                ("-nc", "[input_filename, (inputs | [input_filename,.])]",
                 b'[null,["a",1],["a",2],["<stdin>",4],["b",3]]\n'),
                ("-sc", "[input_filename, .]", b'["b",[1,2,4,3]]\n'),
                ("-Rsc", ".", b'"1\\n2\\n4\\n3\\n"\n'),
            ]:
                for program in filter(None, [self.program, self.jq]):
                    with self.subTest(query=query, flags=flags, program=program):
                        p = run(program, [flags, query, "a", "empty", "-", "b"], b"4\n", cwd=tmp)
                        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""))

    def test_evaluation_failure_keeps_results_and_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first, last, keep = (root / name for name in ("start.jsonl", "end.jsonl", "keep.jsonl"))
            first.write_bytes(b'{"a":1}\n3\n{"a":2}\n')
            last.write_bytes(b'{"a":4}\n')
            keep.write_bytes(b"original\n")
            message = b'Cannot index number with string ("a")'
            for flags in ("-c", "-ec"):
                args = [flags, ".a", first.name, last.name]
                for program in filter(None, [self.program, self.jq]):
                    result = run(program, args, cwd=tmp)
                    self.assertEqual(result.stdout, b"1\n2\n4\n")
                    self.assertEqual(result.stderr, b"jq: error (at start.jsonl:2): " + message + b"\n")
                    # jq 1.8.2 loses the earlier error. Follow jqlang/jq#3753.
                    self.assertEqual(result.returncode, 5 if program == self.program else 0)
                p = run(self.program, ["--json-errors", *args], cwd=tmp)
                self.assertEqual((p.returncode, p.stdout), (5, b"1\n2\n4\n"))
                self.assertEqual(json.loads(p.stderr), dict(kind="diagnostic", file=first.name,
                                 category="evaluation", status=5, message=message.decode()))

            def snapshot():
                return {p.name: (p.stat().st_ino, p.read_bytes()) for p in root.iterdir()}

            before = snapshot()
            for flags in (["-i"], ["-o", keep.name], ["-o", "new.json"]):
                edited = run(self.program, ["-c", *flags, ".a", first.name, last.name], cwd=tmp)
                self.assertEqual((edited.returncode, edited.stdout), (5, b""))
                self.assertEqual(edited.stderr, b"Error: start.jsonl: " + message + b"\n")
                self.assertEqual(snapshot(), before)

    def test_files_and_statistics(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp, 'a"\n.json')
            other = Path(tmp, 'other.json')
            bad = Path(tmp, 'b"\n.json')
            good.write_bytes(b'1 2 1')
            other.write_bytes(b'1 1')
            bad.write_bytes(b'1\n[1,]')
            args = ["-cs", "--max-group-bytes", "1024", "--group-stats",
                    "group_by(.) | map(length)", good, other, bad]
            old = run(self.program, args)
            new = run(self.program, ["--json-errors", *args])
            self.assertEqual((new.returncode, new.stdout), (5, b""))
            self.assertEqual((old.returncode, old.stdout), (5, new.stdout))
            error = json.loads(new.stderr)
            self.assertEqual(error["code"], "invalid_input")
            self.assertEqual((error["kind"], error["category"], error["file"], error["line"], error["byte"]),
                             ("diagnostic", "input", str(bad), 2, 3))
            self.assertEqual(old.stderr, b"jq: parse error: Expected another array element at line 2, column 4\n")
            plain = run(self.program, args[:-1])
            combined = run(self.program, ["--json-errors", *args[:-1]])
            for p in (plain, combined):
                self.assertEqual((p.returncode, p.stdout), (0, b"[4,1]\n"))
            stats = json.loads(combined.stderr)
            self.assertEqual(stats.pop("kind"), "group-stats")
            self.assertNotIn("code", stats)
            self.assertEqual(stats, json.loads(plain.stderr))
            self.assertEqual((stats["file"], stats["plan"]), ("<multiple>", "aggregate"))
            self.assert_group_counts(stats, (5, 2, 1), 6)
            missing = Path(tmp, "missing")
            for arg in [[".", missing], ["-f", missing]]:
                p = run(self.program, ["--json-errors", *arg])
                self.assertEqual(p.returncode, 2)
                self.assertEqual(json.loads(p.stderr)["file"], str(missing))
                self.assertEqual(json.loads(p.stderr)["category"], "io")

    def test_group_limits_follow_each_input_format(self):
        args = ["-cs", "--max-groups", "2", "--max-group-bytes", "1024", "group_by(.) | length"]
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "first.json").write_bytes(b"1 2 1\n")
            Path(tmp, "second.csv").write_bytes(b"3 3\n")
            Path(tmp, "broken.json").write_bytes(b"1 [")
            # Open and process each file before checking the next file's format.
            for first, second, status, output, category, failed in [
                ("first.json", "second.csv", 2, b"2\n", "usage", "second.csv"),
                ("first.json", "missing.csv", 2, b"2\n", "io", "missing.csv"),
                ("broken.json", "second.csv", 5, b"", "input", "broken.json"),
            ]:
                with self.subTest(first=first, second=second):
                    plain = run(self.program, [*args, first, second], cwd=tmp)
                    p = run(self.program, ["--json-errors", *args, first, second], cwd=tmp)
                    self.assertEqual((plain.returncode, plain.stdout), (status, output))
                    self.assertEqual((p.returncode, p.stdout), (status, output))
                    error = json.loads(p.stderr)
                    self.assertEqual((error["category"], error["file"]), (category, failed))
                    want = (b"jq: parse error: Unfinished JSON term at EOF at line 1, column 3\n"
                            if category == "input" else f"Error: {failed}: {error['message']}\n".encode())
                    self.assertEqual(plain.stderr, want)
            p = run(self.program, ["--from", "json", *args, "first.json", "second.csv"], cwd=tmp)
            self.assertEqual((p.returncode, p.stdout), (5, b""))
            self.assertIn(b"streaming group limit exceeded", p.stderr)
            p = run(self.program, ["--from", "json", *args[:2], "3", *args[3:], "first.json", "second.csv"], cwd=tmp)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"3\n", b""))

    def test_expected_status_and_recovery(self):
        for args, status, output in [
            (["-ne", "false"], 1, b"false\n"),
            (["-ne", "empty"], 4, b""),
            (["-n", "halt(7)"], 7, b""),
            (["-nc", "--args", "$ARGS.positional", "--", "--json-errors"], 0, b'["--json-errors"]\n'),
        ]:
            for flags in ([], ["--json-errors"]):
                with self.subTest(args=args, flags=flags):
                    p = run(self.program, [*flags, *args])
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (status, output, b""))

        # The error is a stream value. The final recovered value determines -e.
        events = (b'[[0],1]\n'
                  b'["Expected another array element at line 1, column 4",[1]]\n'
                  b'[[],2]\n')
        for data, query, output, status in [(b"[1,]\n2", ".", events, 0),
                                            (b"[1,]\nfalse", ".[1]", b"1\n[1]\nfalse\n", 1)]:
            for flags in ([], ["--json-errors"]):
                with self.subTest(query=query, flags=flags):
                    p = run(self.program, [*flags, "-ce", "--stream-errors", query], data)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (status, output, b""))

    def test_check_leaves_open_stdin_unread(self):
        self.assertIn(b"--check", run(self.program, ["--help"]).stdout)
        budget = ["-s", "--max-group-bytes", "1048576"]
        for args, status, category in [
            (["-e", "false"], 0, None),
            (["-n", "halt(7)"], 0, None),
            (['error("must not run")'], 0, None),
            ([*budget, "--group-stats", "-f", "examples/ai/trace-latest.jq"], 0, None),
            ([*budget, "length"], 2, "io"),
            (["--run-tests"], 2, "usage"),
            (["[."], 3, "compile"),
        ]:
            with self.subTest(args=args):
                p = self.run_unread(["--json-errors", "--check", *args], b'1\n{"unfinished":')
                self.assertEqual((p.returncode, p.stdout), (status, b""), p.stderr)
                if category:
                    self.assertEqual(json.loads(p.stderr)["category"], category)
                else:
                    self.assertEqual(p.stderr, b"")

    def test_check_plans_names_without_file_io(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            os.mkfifo(root / "pipe.json")  # Opening this for reading would block.
            (root / "bad.json").write_bytes(b"[1,]")
            (root / "keep.json").write_bytes(b"unchanged")
            args = ["-s", "--max-group-bytes", "4096", "--group-stats", "--spill-dir", tmp,
                    "group_by(.) | map(length)"]
            names = ["missing.json", "second.csv"]
            for flags, inputs, failed in [
                (["-i", "-o", "keep.json"], ["pipe.json", "bad.json"], None),
                (["-o", "new.json"], ["pipe.json", "second.csv"], "second.csv"),
                (["-o", "absent/out.json"], names, "second.csv"),
                (["--from", "json", "-o", "new.json"], names, None),
            ]:
                with self.subTest(flags=flags):
                    before = root.stat().st_mtime_ns
                    p = run(self.program, ["--json-errors", "--check", *flags, *args, *inputs], cwd=tmp)
                    self.assertEqual(root.stat().st_mtime_ns, before)
                    self.assertEqual(set(os.listdir(tmp)), {"pipe.json", "bad.json", "keep.json"})
                    self.assertEqual((root / "bad.json").read_bytes(), b"[1,]")
                    self.assertEqual((root / "keep.json").read_bytes(), b"unchanged")
                    if failed:
                        self.assertEqual((p.returncode, p.stdout), (2, b""))
                        error = json.loads(p.stderr)
                        self.assertEqual((error["category"], error["file"]), ("usage", failed))
                        self.assertIn("--max-group-bytes", error["message"])
                    else:
                        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))
            p = run(self.program, ["--json-errors", *args, *names], cwd=tmp)
            self.assertEqual(p.returncode, 2)
            self.assertEqual(json.loads(p.stderr)["file"], "missing.json")

    @unittest.skipUnless(sys.platform == "linux", "Linux byte environment")
    def test_non_utf8_environment(self):
        def disable_core():
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

        program = os.path.abspath(shutil.which(self.program))
        with tempfile.TemporaryDirectory() as tmp:
            def invoke(args, entries):
                return subprocess.run([program, *args], input=b"", cwd=tmp, env=dict(entries),
                                      capture_output=True, timeout=5, preexec_fn=disable_core)

            bad_key = (b"RQCHECK\xff", b"invalid")
            bad_value = (b"RQCHECK", b"x\xffy")
            valid = ("RQCHECK\ufffd".encode(), b"kept")
            later = [(b"UNICODE", "雪".encode()), (b"EMPTY", b""), (b"NEXT", b"ok")]
            query = '[$ENV, env] | map([has("RQCHECK"), .RQCHECK, .])'
            for entries in [[bad_value], [bad_key], [bad_key, valid], [valid, bad_key]]:
                with self.subTest(entries=entries):
                    p = invoke(["-nc", query], entries + later)
                    self.assertEqual((p.returncode, p.stderr), (0, b""))
                    expected = {"UNICODE": "雪", "EMPTY": "", "NEXT": "ok"}
                    if valid in entries:
                        expected["RQCHECK\ufffd"] = "kept"
                    actual = json.loads(p.stdout.decode("utf-8"), object_pairs_hook=unique,
                                        parse_constant=invalid_constant)
                    self.assertTrue(same(actual, [[False, None, expected]] * 2))

            bindings = "[$RQCHECK, $ARGS.named.RQCHECK, $ENV.RQCHECK, env.RQCHECK]"
            p = invoke(["-nc", "--arg", "RQCHECK", "--json-errors", bindings], [bad_value, *later])
            self.assertEqual((p.returncode, p.stdout, p.stderr),
                             (0, b'["--json-errors","--json-errors",null,null]\n', b""))

            for args, status in [(["--json-errors", "-n", "."], 0), (["--check", "-n", "true"], 0),
                                 (["--json-errors", "--not-an-option"], 2), (["--version"], 0)]:
                with self.subTest(args=args):
                    clean = invoke(args, later)
                    self.assertEqual(clean.returncode, status)
                    p = invoke(args, [bad_key, bad_value, *later])
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (status, clean.stdout, clean.stderr))

    def test_binding_error_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing = "./missing: 雪.txt"
            bad = "./bad: 雪.json"
            directory = "./dir: 雪"
            (root / bad).write_bytes(b"1\n[1,]\n")
            (root / directory).mkdir()
            (root / "ok").write_bytes(b"1\n")
            out = root / "out"
            out.write_bytes(b"original")
            original = set(root.iterdir())
            for args, path, category, status in [
                (["--rawfile", "x", missing, "$x"], missing, "io", 2),
                (["--slurpfile", "x", missing, "$x"], missing, "io", 2),
                (["--rawfile", "x", directory, "$x"], directory, "io", 2),
                (["--slurpfile", "x", directory, "$x"], directory, "io", 2),
                (["--slurpfile", "x", bad, "$x"], bad, "io", 2),
                (["--rawfile", "a", "ok", "--slurpfile", "x", bad, "$x"], bad, "io", 2),
                # Raw bindings are loaded before slurp bindings, even in reverse argument order.
                (["--slurpfile", "a", bad, "--rawfile", "x", missing, "$x"], missing, "io", 2),
                (["--rawfile", "a", "ok", "--argjson", "x", "[", "."], None, "usage", 5),
                (["--slurpfile", "a", "ok", "missing"], None, "compile", 3),
                (["--rawfile", "a", "ok", "-f", "missing.jq"], "missing.jq", "io", 2),
            ]:
                for mode in (["-o", "out"], ["--check", "-o", "out"], ["--explain"]):
                    with self.subTest(args=args, mode=mode):
                        flags = [*mode, *args]
                        plain = run(self.program, flags, cwd=tmp)
                        p = run(self.program, ["--json-errors", *flags], cwd=tmp)
                        for result in (plain, p):
                            self.assertEqual((result.returncode, result.stdout), (status, b""))
                        self.assertEqual(len(p.stderr.splitlines()), 1)
                        event = json.loads(p.stderr)
                        self.assertEqual((event["kind"], event["category"], event["status"]),
                                         ("diagnostic", category, status))
                        self.assertEqual(plain.stderr, ("Error: " + event["message"] + "\n").encode())
                        if path is None:
                            self.assertNotIn("file", event)
                        else:
                            self.assertEqual(event["file"], path)
                            self.assertTrue(event["message"].startswith(path + ": "))
                        self.assertEqual(out.read_bytes(), b"original")
                        self.assertEqual(set(root.iterdir()), original)

    def test_check_matches_normal_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "broken.jq").write_text("def bad: [.;")
            Path(tmp, "data.csv").write_bytes(b"")
            for args, status in [
                (["--argjson", "x", "[", "$x"], 5),
                (["--rawfile", "x", "missing", "$x"], 2),
                (["--slurpfile", "x", "missing", "$x"], 2),
                (["-f", "missing.jq"], 2),
                (["-L", ".", 'include "broken"; .'], 3),
                (["length(1)"], 3),
                (["$unbound"], 3),
                (["--from", "unknown", "."], 2),
                (["-a", "-o", "out.yaml", "."], 2),
                (["--seq", ".", "data.csv"], 2),
                (["-s", "--max-group-bytes", "1024", "length"], 2),
                (["-s", "--max-groups", "1", "."], 2),
            ]:
                for flags in ([], ["--json-errors"]):
                    with self.subTest(args=args, flags=flags):
                        normal = run(self.program, [*flags, *args], cwd=tmp)
                        preflight = run(self.program, [*flags, "--check", *args], cwd=tmp)
                        for mode, result in (("normal", normal), ("--check", preflight)):
                            with self.subTest(mode=mode):
                                self.assertEqual((result.returncode, result.stdout), (status, b""), result.stderr)
                                self.assertTrue(result.stderr.strip())
                                if flags:
                                    self.assertEqual(len(result.stderr.splitlines()), 1)
                                    try:
                                        event = json.loads(result.stderr.decode("utf-8"),
                                                           object_pairs_hook=unique, parse_constant=invalid_constant)
                                    except ValueError as error:
                                        self.fail(f"Invalid diagnostic JSON: {error}")
                                    self.assertIsInstance(event, dict)
                                    self.assertEqual(event.get("kind"), "diagnostic")
                                    self.assertIsInstance(event.get("message"), str)
                                    self.assertTrue(event["message"].strip())
                                    self.assertIs(type(event.get("status")), int)
                                    self.assertEqual(event["status"], status)
                        self.assertEqual(preflight.stderr, normal.stderr)
            Path(tmp, "--check").write_text(".\n1\n1\n")
            p = run(self.program, ["--run-tests", "--check"], cwd=tmp)
            self.assertEqual((p.returncode, p.stderr), (0, b""))
            self.assertIn(b"1 out of 1 tests passed", p.stdout)
        p = run(self.program, ["-nc", "--args", "$ARGS.positional", "--", "--check"])
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b'["--check"]\n', b""))

    def test_trace_plan_and_observed_groups(self):
        path = "examples/ai/trace.jsonl"
        query = ["-f", "examples/ai/trace-latest.jq", path]
        expected = "8c319d00b6e7b8a8cac13aa1e7f4b2ed53adc4db23887ea29fa1ea3e05cf5d4d"
        for limit in (1048576, 4096):
            flags = ["--json-errors", "-cs", "--max-group-bytes", str(limit)]
            check = run(self.program, [*flags, "--check", *query])
            self.assertEqual((check.returncode, check.stdout, check.stderr), (0, b"", b""))
            explain = run(self.program, [*flags, "--explain", *query])
            self.assertEqual((explain.returncode, explain.stderr), (0, b""))
            plan = json.loads(explain.stdout)
            self.assertEqual(plan, dict(file=path, format="json", plan="aggregate", streaming=True,
                                        group_limits=True, max_groups=None, max_group_bytes=limit,
                                        spill_allowed=True))
            for field in ("streaming", "group_limits", "spill_allowed"):
                self.assertIs(plan[field], True, field)
            for extra in ([], ["--group-stats"]):
                p = run(self.program, [*flags, *extra, *query])
                self.assertEqual((p.returncode, len(p.stdout)), (0, 281))
                self.assertEqual(hashlib.sha256(p.stdout).hexdigest(), expected)
                if not extra:
                    self.assertEqual(p.stderr, b"")
                    continue
                stats = json.loads(p.stderr)
                self.assertEqual((stats["kind"], stats["file"], stats["plan"], stats["limit_bytes"]),
                                 ("group-stats", path, plan["plan"], limit))
                self.assertEqual((stats["input_rows"], stats["group_count"], stats["output_rows"]), (10, 6, 1))
                self.assertEqual(stats["spill_bytes"] > 0, limit == 4096)
            for mode in ([], ["--check"], ["--explain"]):
                p = run(self.program, [*flags, *mode, "length", path])
                self.assertEqual((p.returncode, p.stdout), (2, b""))
                event = json.loads(p.stderr)
                self.assertEqual((event["file"], event["status"], event["category"], event["code"]),
                                 (path, 2, "io", "unsupported_group_plan"))

    def check_explain_plan(self, output, expected):
        actual = json.loads(output)
        self.assertEqual(actual, expected)
        # Dictionary equality alone accepts 0 and 1 in place of JSON booleans.
        for field in ("streaming", "group_limits", "spill_allowed"):
            self.assertIs(type(actual[field]), bool, field)

    def test_explain_readers(self):
        # Keep these routes aligned with the native planner tests.
        self.assertIn(b"--explain", run(self.program, ["--help"]).stdout)
        for flags, query, plan, streaming, limits in [
            ([], ".[.key]", "records", True, False),
            ([], ".usage.total", "path", True, False),
            ([], ".messages[0].usage.total_tokens // 0", "path", True, False),
            ([], ".messages[0].usage.total_tokens // empty", "path", True, False),
            ([], "def empty: 9; .messages[0] // empty", "records", True, False),
            ([], ".messages[0] // .tail", "records", True, False),
            ([], "select(.ok) | .n + 1", "fields", True, False),
            ([], "select(.ok) | .n", "direct", True, False),
            ([], "{count: (.rows | length), id}", "summary", True, False),
            (["--seq"], ".[1]", "events", True, False),
            (["--stream"], ".[1]", "projected-events", True, False),
            (["-s"], "group_by(.k) | length", "aggregate", True, True),
            (["-s"], "length", "aggregate", True, False),
            (["-s"], "map(.usage.total_tokens // 0) | add // 0", "aggregate", True, False),
            (["-s"], "map(.n) | add // length", "records", False, False),
            (["-s"], "group_by(.k) | . | length", "aggregate", True, False),
            (["-s"], ".", "records", False, False),
            (["-n"], 'error("private filter")', "records", False, False),
        ]:
            with self.subTest(flags=flags, query=query):
                p = run(self.program, ["--explain", *flags, query])
                self.assertEqual((p.returncode, p.stderr), (0, b""))
                self.check_explain_plan(p.stdout, dict(
                    file="<stdin>", format="json", plan=plan, streaming=streaming, group_limits=limits,
                    max_groups=None, max_group_bytes=None, spill_allowed=False))

    def test_slurped_add_default(self):
        query = "map(.usage.total_tokens // 0) | add // 0"
        for data, expected in [
            (b"", b"0\n"),
            (b'{} {"usage":{"total_tokens":false}} {"usage":{"total_tokens":7}}', b"7\n"),
            (b'{"usage":{"total_tokens":"a"}} {"usage":{"total_tokens":"b"}}', b'"ab"\n'),
        ]:
            p = run(self.program, ["-ces", query], data)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""))

        # The original query was rejected before reading any input. A plain
        # add has a different legacy category for this same byte limit.
        for flags in ([], ["--explain"]):
            p = run(self.program, [*flags, "-cs", "--json-errors", "--max-group-bytes", "1024", query], b"[")
            self.assertEqual((p.returncode, p.stdout, p.stderr), (2, b"",
                b'{"kind":"diagnostic","file":"<stdin>","category":"usage",'
                b'"message":"--max-group-bytes requires -s and a streamable JSON group or distinct count",'
                b'"status":2,"code":"unsupported_group_plan"}\n'))

    def test_explain_limits_on_open_pipe(self):
        for policy in (["--spill-dir", "private-dir"], ["--no-spill"]):
            args = ["--json-errors", "--explain", "-cse", "--max-groups", "9", "--group-stats",
                    "--max-group-bytes", "4194304", *policy,
                    "group_by(.id) | map(length)"]
            p = self.run_unread(args, b'{"unfinished":')
            self.assertEqual((p.returncode, p.stderr), (0, b""))
            self.check_explain_plan(p.stdout, dict(
                file="<stdin>", format="json", plan="aggregate", streaming=True, group_limits=True,
                max_groups=9, max_group_bytes=4194304, spill_allowed="--no-spill" not in policy))

    def test_explain_files_and_conflicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            os.mkfifo(root / "pipe.json")
            (root / "keep.json").write_bytes(b"[1,]")
            names = ["pipe.json", 'q"\\\n雪.csv', "missing.yaml", "keep.json"]
            before = root.stat().st_mtime_ns
            p = run(self.program, ["--explain", "--arg", "marker", "private-marker", "$marker", *names], cwd=tmp)
            self.assertEqual((p.returncode, p.stderr), (0, b""))
            rows = list(map(json.loads, p.stdout.splitlines()))
            self.assertEqual([r["file"] for r in rows], names)
            self.assertEqual([r["format"] for r in rows], ["json", "csv", "yaml", "json"])
            for row, expected in zip(rows, (True, True, False, True)):
                self.assertIs(row["streaming"], expected, row["file"])
            self.assertNotIn(b"private-marker", p.stdout)
            self.assertNotIn(b"$marker", p.stdout)
            limits = ["-s", "--max-group-bytes", "4096"]
            group = "group_by(.id) | map(length)"
            p = run(self.program, ["--explain", "--from", "json", *limits, group, *names], cwd=tmp)
            self.assertEqual((p.returncode, p.stderr), (0, b""))
            self.assertEqual([json.loads(line)["plan"] for line in p.stdout.splitlines()], ["aggregate"] * 4)
            for args in [[*limits, group, *names], [*limits, "length"], ["[."], ["-f", "absent.jq"]]:
                for flags in ([], ["--json-errors"]):
                    check = run(self.program, [*flags, "--check", *args], cwd=tmp)
                    p = run(self.program, [*flags, "--explain", *args], cwd=tmp)
                    self.assertNotEqual(check.returncode, 0)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (check.returncode, b"", check.stderr))
            for args in [["--check"], ["--run-tests"], ["-o", "keep.json"], ["-i", ".", "keep.json"]]:
                p = run(self.program, ["--json-errors", "--explain", *args], cwd=tmp)
                self.assertEqual((p.returncode, p.stdout), (2, b""))
                self.assertEqual(json.loads(p.stderr)["category"], "usage")
            self.assertEqual(root.stat().st_mtime_ns, before)
            self.assertEqual((root / "keep.json").read_bytes(), b"[1,]")

    def test_batches_flush_before_a_blocking_read(self):
        for argv, feed, want, tail in [
            (["-c", ".usage.n"], b'{"usage":{"n":1}}\n{"usage":{"n":2}}\n', b"1\n2\n", b""),
            (["-c", "select(.ok) | .n"], b'{"ok":true,"n":1}\n{"ok":true,"n":2}\n', b"1\n2\n", b""),
            (["-nrc", '1,2,inputs'], b"", b"1\n2\n", b""),
            (["-nrc", '1,2,inputs', "-"], b"3\n4\n", b"1\n2\n3\n4\n", b""),
            (["-jc", ".[]"], b'["a","bc","d"]\n', b"abcd", b""),
            (["--skip-invalid", "-c", "."], b"1\n2\n", b"1\n2\n", b""),
            (["-Rr", "."], b"ab\ncd\n", b"ab\ncd\n", b""),
            (["--unbuffered", "-c", ".[]"], b"[1,2,3]\n", b"1\n2\n3\n", b""),
            (["-c", "."], b"1\n2\n[3,", b"1\n2\n", b"4]\n"),
        ]:
            with self.subTest(argv=argv), subprocess.Popen(
                [self.program, *argv], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, bufsize=0,
            ) as p:
                try:
                    if feed:
                        p.stdin.write(feed)
                    visible = bytearray()
                    while len(visible) < len(want):
                        self.assertTrue(select.select([p.stdout], [], [], 5)[0], visible)
                        piece = p.stdout.read(3)
                        self.assertTrue(piece)
                        visible += piece
                    self.assertEqual(bytes(visible), want)
                    self.assertIsNone(p.poll())
                    self.assertEqual(p.communicate(tail, timeout=5), (b"[3,4]\n" if tail else b"", b""))
                    self.assertEqual(p.returncode, 0)
                finally:
                    if p.poll() is None:
                        p.kill()

    def test_batch_publishes_prefix_before_diagnostics_and_exit(self):
        for flags, query, data, prefix, status, reason in [
            ([], ".", b"1\n2\n[1,]", b"1\n2\n", 5, b"parse error"),
            ([], ".n", b'{"n":1}\n{"n":2}\n[]\n{"n":3}\n', b"1\n2\n", 5, b"Cannot index array"),
            (["--max-output-bytes", "4"], ".", b"1\n2\n3\n", b"1\n2\n", 5, b"output"),
            (["-n"], "1,2,halt", b"", b"1\n2\n", 0, b""),
            (["-n"], '1,2,("stop" | halt_error(7))', b"", b"1\n2\n", 7, b"stop"),
            (["-n"], "1,2,(3|debug)", b"", b"1\n2\n", 0, b"DEBUG"),
        ]:
            with self.subTest(query=query, flags=flags):
                p = subprocess.run([self.program, *flags, "-c", query], input=data, timeout=10,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                self.assertEqual(p.returncode, status, p.stdout)
                self.assertTrue(p.stdout.startswith(prefix), p.stdout)
                self.assertIn(reason, p.stdout[len(prefix):])
                if b"Cannot" in reason:
                    self.assertTrue(p.stdout.endswith(b"3\n"))

    def test_open_pipe(self):
        for program in filter(None, [self.program, self.jq]):
            with self.subTest(program=program), subprocess.Popen(
                [program, "--unbuffered", "-j", ".[]"], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
            ) as p:
                try:
                    p.stdin.write(b'["first"]\n')
                    self.assertTrue(select.select([p.stdout], [], [], 5)[0])
                    self.assertEqual(os.read(p.stdout.fileno(), 32), b"first")
                    self.assertIsNone(p.poll())
                    self.assertEqual(p.communicate(b'["next"]\n', timeout=5), (b"next", b""))
                    self.assertEqual(p.returncode, 0)
                finally:
                    if p.poll() is None:
                        p.kill()

    def test_unsupported_limits_fail_with_stdin_still_open(self):
        for args, flag, category in [
            (["--max-groups", "2", "select(.ok) | .id"], "--max-groups", "usage"),
            (["--stream", "--max-groups", "2", ".[1]"], "--max-groups", "usage"),
            (["-s", "--max-groups", "2", "length"], "--max-groups", "usage"),
            (["-s", "--max-group-bytes", "1024", "."], "--max-group-bytes", "usage"),
            (["-s", "--max-group-bytes", "1024", "length"], "--max-group-bytes", "io"),
            (["-s", "--max-groups", "2", "--max-group-bytes", "1024", "length"],
             "--max-group-bytes", "usage"),
            (["-s", "--max-groups", "2", "--max-group-bytes", "1024", "{n:length}"],
             "--max-group-bytes", "usage"),
        ]:
            for data in (b"", b'1\n{"unfinished":'):
                with self.subTest(args=args, data=data):
                    p = self.run_unread(["--json-errors", *args], data)
                    self.assertEqual((p.returncode, p.stdout), (2, b""))
                    error = json.loads(p.stderr)
                    self.assertEqual((error["category"], error["file"]), (category, "<stdin>"))
                    self.assertEqual(error["message"],
                                     f"{flag} requires -s and a streamable JSON group or distinct count")

    def test_sequence_reconstruction_after_recovery(self):
        row = "fromstream(1 | truncate_stream(inputs)) | .id"
        wrapped_row = "fromstream(1 | truncate_stream(inputs | .)) | .id"
        right_row = "fromstream(1 | truncate_stream(inputs) | .) | .id"
        left_row = "fromstream((1 | truncate_stream(inputs)) | .) | .id"
        root = "fromstream(inputs)"
        wrapped_root = "fromstream(inputs | .)"
        right_root = "fromstream(inputs | . | .)"
        left_root = "fromstream((inputs | .) | .)"
        constructed = ('fromstream(inputs | if . == [["stale"],1] '
                       'then [["a"],1] else . end | .)')
        alias_row = "def events: inputs; fromstream(1 | truncate_stream(events)) | .id"
        combined_row = ('def events: inputs; fromstream(1 | '
                        'truncate_stream(def copy: events; copy | .) | .) | .id')
        alias_root = "def events: inputs; fromstream(events)"
        forwarded = ('def read($n; source): def copy: source; '
                     'if $n == 0 then fromstream(copy) else read($n - 1; copy) end; ')
        bad = b'\x1e[{"id":77,}]\n'
        good = b'\x1e[{"ok":1}]\n'
        stale = b'\x1e{"stale":1,}\n'

        def message(line, column):
            return f"Expected another key:value pair at line {line}, column {column} (need RS to resync)"

        def warning(line, column):
            return f"jq: ignoring parse error: {message(line, column)}\n".encode()

        for query, data, status, output, errors in [
            (row, bad + good, 1, b"\x1enull\n", warning(1, 12)),
            (wrapped_row, bad + good, 1, b"\x1enull\n", warning(1, 12)),
            (right_row, bad + good, 1, b"\x1enull\n", warning(1, 12)),
            (left_row, bad + good, 1, b"\x1enull\n", warning(1, 12)),
            (alias_row, bad + good, 1, b"\x1enull\n", warning(1, 12)),
            (combined_row, bad + good, 1, b"\x1enull\n", warning(1, 12)),
            (row, bad, 4, b"", warning(1, 12)),
            (wrapped_row, bad, 4, b"", warning(1, 12)),
            (row, b'\x1e[{"id":3},{"id":77,}]\n' + bad + good,
             1, b"\x1e3\n\x1enull\n", warning(1, 21) + warning(2, 12)),
            (alias_row, b'\x1e[{"id":3},{"id":77,}]\n' + bad + good,
             1, b"\x1e3\n\x1enull\n", warning(1, 21) + warning(2, 12)),
            (wrapped_row, b'\x1e[{"id":3},{"id":77,}]\n' + bad + good,
             1, b"\x1e3\n\x1enull\n", warning(1, 21) + warning(2, 12)),
            (right_row, b'\x1e[{"id":3},{"id":77,}]\n' + bad + good,
             1, b"\x1e3\n\x1enull\n", warning(1, 21) + warning(2, 12)),
            (left_row, b'\x1e[{"id":3},{"id":77,}]\n' + bad + good,
             1, b"\x1e3\n\x1enull\n", warning(1, 21) + warning(2, 12)),
            (row, bad + b"\x1e[]\n" + good, 1, b"\x1enull\n", warning(1, 12)),
            (root, stale + b'\x1e{"live":2}\n', 0, b'\x1e{"live":2}\n', warning(1, 13)),
            (alias_root, stale + b'\x1e{"live":2}\n',
             0, b'\x1e{"live":2}\n', warning(1, 13)),
            (root, stale + b"\x1e[2]\n", 0, b"\x1e[2]\n", warning(1, 13)),
            (wrapped_root, stale + b"\x1e[2]\n", 0, b"\x1e[2]\n", warning(1, 13)),
            (right_root, stale + b"\x1e[2]\n", 0, b"\x1e[2]\n", warning(1, 13)),
            (left_root, stale + b"\x1e[2]\n", 0, b"\x1e[2]\n", warning(1, 13)),
            (constructed, stale + b'\x1e{"live":2}\n', 0,
             b'\x1e{"a":1,"live":2}\n', warning(1, 13)),
            (alias_root, stale + b"\x1e[2]\n", 0, b"\x1e[2]\n", warning(1, 13)),
            ('def events: empty; fromstream(def events: inputs; events | .)',
             stale + b'\x1e{"live":2}\n', 0, b'\x1e{"live":2}\n', warning(1, 13)),
            ('def events: inputs; fromstream(def events: [["x"],1], (inputs | empty), '
             '[["y"],2], [["y"]]; events | .)',
             stale + b'\x1e{"live":2}\n', 0, b'\x1e{"x":1,"y":2}\n', warning(1, 13)),
            ('def events: empty | events; fromstream(events | .)', stale, 4, b"", b""),
            (forwarded + 'read(2; inputs)', stale + b'\x1e{"live":2}\n',
             0, b'\x1e{"live":2}\n', warning(1, 13)),
            (forwarded + 'read(2; [["x"],1], (inputs | empty), [["y"],2], [["y"]])',
             stale + b'\x1e{"live":2}\n', 0, b'\x1e{"x":1,"y":2}\n', warning(1, 13)),
            (root, b'\x1e{"a":1', 4, b"",
             b"jq: ignoring parse error: Unfinished JSON term at EOF at line 1, column 7\n"),
            ('fromstream([["a"],1], (inputs | empty), [["b"],2], [["b"]])',
             bad + good, 0, b'\x1e{"a":1,"b":2}\n', warning(1, 12)),
            ('def events: [["a"],1], (inputs | empty), [["b"],2], [["b"]]; '
             'fromstream(events)', bad + good,
             0, b'\x1e{"a":1,"b":2}\n', warning(1, 12)),
            ('def inputs: [["x"],1], [["x"]]; fromstream(inputs)',
             stale, 0, b'\x1e{"x":1}\n', b""),
            ('def events: inputs, events; first(fromstream(events))',
             stale + b'\x1e{"live":2}\n',
             0, b'\x1e{"stale":1,"live":2}\n', warning(1, 13)),
            ('def src: inputs; def saved: src; def src: '
             '[["x"],1], (inputs | empty), [["y"],2], [["y"]]; fromstream(saved)',
             stale + b'\x1e{"live":2}\n', 0, b'\x1e{"live":2}\n', warning(1, 13)),
            ('def src: [["x"],1], (inputs | empty), [["y"],2], [["y"]]; '
             'def saved: src; def src: inputs; fromstream(saved)',
             stale + b'\x1e{"live":2}\n', 0, b'\x1e{"x":1,"y":2}\n', warning(1, 13)),
        ]:
            with self.subTest(query=query, data=data):
                p = run(self.program, ["--seq", "--stream", "-nce", query], data)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (status, output, errors))

        for query in (row, wrapped_row, alias_row, combined_row):
            p = run(self.program, ["--json-errors", "--seq", "--stream", "-nce", query],
                    bad + good)
            self.assertEqual((p.returncode, p.stdout), (1, b"\x1enull\n"))
            self.assertEqual(json.loads(p.stderr), {
                "kind": "diagnostic", "recoverable": True, "status": 0,
                "code": "invalid_input", "line": 1, "column": 12, "path": [0, None],
                "file": "<stdin>", "category": "input", "message": message(1, 12),
            })

        prefix = b'\x1e[[0,"id"],77]\n'
        tail = b'\x1e[[0,"ok"],1]\n\x1e[[0,"ok"]]\n\x1e[[0]]\n'
        event = f'\x1e["{message(1, 12)}",[0,null]]\n'.encode()
        for flag, middle, errors in [("--stream", b"", warning(1, 12)), ("--stream-errors", event, b"")]:
            p = run(self.program, ["--seq", flag, "-nce", "inputs"], bad + good)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, prefix + middle + tail, errors))

    def test_sequence_open_pipe(self):
        # Neither a completed root nor a stream error waits for the next RS.
        recover = (b"jq: ignoring parse error: Expected another key:value pair at line 1, "
                   b"column 12 (need RS to resync)\n")
        for flags, query, chunk, output, errors in [
            ([], ".", b"\x1e1\n", b"\x1e1\n", b""),
            (["--stream-errors"], ".[1]", b"\x1e[1,]", b"\x1e1\n\x1e[1]\n", b""),
            (["-n", "--stream"], "first(fromstream(1|truncate_stream(inputs)))",
             b'\x1e[{"n":1},', b'\x1e{"n":1}\n', b""),
            (["-n", "--stream"], "first(fromstream(1|truncate_stream(inputs)))",
             b'\x1e[{"id":77,}]\n\x1e[{"n":1},', b'\x1e{"n":1}\n', recover),
            (["-n", "--stream"], "first(fromstream(1|truncate_stream(inputs|.)))",
             b'\x1e[{"n":1},', b'\x1e{"n":1}\n', b""),
            (["-n", "--stream"], "first(fromstream(1|truncate_stream(inputs|.)))",
             b'\x1e[{"id":77,}]\n\x1e[{"n":1},', b'\x1e{"n":1}\n', recover),
            (["-n", "--stream"], "first(fromstream(1|truncate_stream(inputs)|.))",
             b'\x1e[{"id":77,}]\n\x1e[{"ok":1},', b'\x1e{"ok":1}\n', recover),
            (["-n", "--stream"], "first(fromstream((1|truncate_stream(inputs))|.))",
             b'\x1e[{"id":77,}]\n\x1e[{"ok":1},', b'\x1e{"ok":1}\n', recover),
            (["-n", "--stream"],
             "def events: inputs; first(fromstream(1|truncate_stream(events)))",
             b'\x1e[{"id":77,}]\n\x1e[{"n":1},', b'\x1e{"n":1}\n', recover),
        ]:
            with self.subTest(query=query), subprocess.Popen(
                [self.program, "--seq", "-c", *flags, query], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
            ) as p:
                try:
                    p.stdin.write(chunk)
                    result = b""
                    while len(result) < len(output):
                        self.assertTrue(select.select([p.stdout], [], [], 5)[0])
                        part = os.read(p.stdout.fileno(), 256)
                        self.assertTrue(part)
                        result += part
                    self.assertEqual(result, output)
                    if "-n" in flags:
                        self.assertEqual(p.wait(timeout=5), 0)
                        self.assertEqual(p.stderr.read(), errors)
                    else:
                        self.assertEqual(p.communicate(b"\x1e2\n", timeout=5),
                                         (b"\x1e2\n", errors))
                        self.assertEqual(p.returncode, 0)
                finally:
                    if p.poll() is None:
                        p.kill()

    def test_wide_object_fields(self):
        # Keep the CLI's normal stack. Both wrappers enter the ordinary
        # evaluator even if a top-level summary can use a specialized plan.
        row = {"a": {"r": [{"x": 1}, {"x": 3}]}}
        for width in (1024, 2048):
            result = {f"f{i}": 4 for i in range(width)}
            want = (json.dumps(result, separators=(",", ":")) + "\n").encode()
            identity = "def original: .; original | "
            for path in (".a.r", '.a["r"]', '.["a"].r', '.["a"]["r"]'):
                fields = ",".join(f"f{i}:({path} | map(.x) | add)" for i in range(width))
                for prefix, data in [(".data | ", {"data": row}), (identity, row)]:
                    with self.subTest(width=width, prefix=prefix, path=path):
                        p = run(self.program, ["-c", prefix + "{" + fields + "}"], json.dumps(data).encode())
                        self.assertEqual((p.returncode, p.stderr), (0, b""))
                        self.assertEqual(p.stdout, want)
            fields = ",".join(f"f{i}:.[1].x" for i in range(width))
            p = run(self.program, ["-cs", identity + "{" + fields + "}"], b'{"x":0}\n{"x":4}\n')
            self.assertEqual((p.returncode, p.stderr), (0, b""))
            self.assertEqual(p.stdout, want)
        errors = ",".join(f"f{i}:map(error({i}))" for i in range(1024))
        p = run(self.program, ["-c", "try {" + errors + "} catch ."], b"[1]")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"0\n", b""))

    def test_group_failure_emits_nothing(self):
        args = ["--unbuffered", "-cs", "--max-group-bytes", "1024",
                "group_by(.k) | map(.[0].v.n) | .[]"]
        data = b'{"k":1,"v":{"n":3}}\n{"k":2,"v":1}\n'
        p = run(self.program, args, data)
        self.assertEqual((p.returncode, p.stdout), (5, b""))
        self.assertIn(b"Cannot index", p.stderr)


class SyntheticAsciiGroupOutputChecks(unittest.TestCase):
    def _run_case(self, overrides=None, *, jq=None):
        rows = [{"k": i % 3, "v": "雪🚀\0\n" * 4, "d": {"✨": ["💡"]}} for i in range(100)]
        sums = ["".join(r["v"] for r in rows if r["k"] == k) for k in range(3)]
        objects = [{"🚀": s, "雪": rows[0]["d"]} for s in sums]
        wants = [
            json.dumps(objects, sort_keys=True, separators=(",", ":")).encode() + b"\n",
            b"".join(json.dumps(x, sort_keys=True, separators=(",", ":")).encode() for x in sums),
            b"".join(json.dumps(x, sort_keys=True, separators=(",", ":")).encode() + b"\0" for x in sums),
        ]

        def fake_run(program, args, data=b"", *, cwd=None):
            if "-acS" in args:
                mode = 0
            elif "-aj" in args:
                mode = 1
            elif "--raw-output0" in args:
                mode = 2
            else:
                raise AssertionError(f"unexpected args: {args}")
            want = wants[mode]
            if "--group-stats" not in args:
                return subprocess.CompletedProcess([program, *args], 0, want, b"")
            stats = {"materialized": False, "spill_bytes": 128, "output_bytes": len(want)}
            if overrides and mode in overrides:
                stats.update(overrides[mode](want))
            return subprocess.CompletedProcess(
                [program, *args], 0, want, json.dumps(stats).encode(),
            )

        case = AgentCLI("test_ascii_group_output")
        case.program = "rjaq"
        case.reference = None
        case.jq = jq
        with mock.patch.object(sys.modules[__name__], "run", side_effect=fake_run):
            result = unittest.TestResult()
            case.run(result)
            return result

    def test_valid_stats_and_jq_pass(self):
        for jq in (None, "jq"):
            with self.subTest(jq=jq):
                result = self._run_case(jq=jq)
                self.assertTrue(result.wasSuccessful(), result.failures + result.errors)

    def test_single_mode_invalid_stats_fail(self):
        bad_cases = [
            ("materialized_zero", lambda _want: {"materialized": 0}),
            ("materialized_null", lambda _want: {"materialized": None}),
            ("materialized_empty_list", lambda _want: {"materialized": []}),
            ("materialized_empty_str", lambda _want: {"materialized": ""}),
            ("spill_bytes_bool", lambda _want: {"spill_bytes": True}),
            ("spill_bytes_float", lambda _want: {"spill_bytes": 0.5}),
            ("output_bytes_float", lambda want: {"output_bytes": float(len(want))}),
        ]
        for mode in range(3):
            for label, make_override in bad_cases:
                with self.subTest(mode=mode, case=label):
                    result = self._run_case({mode: make_override})
                    self.assertFalse(result.wasSuccessful())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program")
    parser.add_argument("--reference", help="compare shared cases with jaq 3.2.0")
    parser.add_argument("--jq", help="compare jq-compatible cases with jq 1.8.2")
    options = parser.parse_args()
    AgentCLI.program, AgentCLI.reference, AgentCLI.jq = options.program, options.reference, options.jq
    unittest.main(argv=["agent_cli"])
