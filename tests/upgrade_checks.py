"""Offline fixtures for upgrade.py. No installed rjaq or network required."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import discovery
from upgrade import cases, cbor_edit_cases, compare, compare_discovery, differences, execute, probe_discovery, Result


class UpgradeChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="upgrade checks ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def program(self, name, body, version="0.16.0"):
        path = self.root / name
        path.write_text(f"""#!{sys.executable}
import os, sys, time
from pathlib import Path
if sys.argv[1:] == ['--version']:
    print('rjaq {version}')
    sys.exit()
assert 'PRIVATE_MARKER' not in os.environ
{body}
""")
        path.chmod(0o755)
        return path

    def check(self, before, after, case, status, *, allow=False, profile=None, delta=False):
        out = self.root / f"report {len(list(self.root.iterdir()))}"
        cmd = [sys.executable, Path(__file__).with_name("upgrade.py"), "--before", before,
               "--after", after, "--case", case, "--output", out]
        if allow:
            cmd.append("--allow-known")
        if profile:
            cmd.extend(["--agent-cli", "both", "--discovery", profile])
        p = subprocess.run(cmd, capture_output=True, timeout=15, env=dict(os.environ, PRIVATE_MARKER="secret"))
        self.assertEqual(p.returncode, status, p.stderr)
        raw = (out / "report.json").read_text()
        self.assertNotIn(str(self.root), raw)
        self.assertNotIn("secret", raw)
        report = json.loads(raw)
        self.assertEqual(report["schema"], 3 if profile else 2)
        for key, exe in [("before", before), ("after", after)]:
            self.assertEqual(report[key]["sha256"], hashlib.sha256(exe.read_bytes()).hexdigest())
            if profile:
                self.assertNotIn(b"secret", p.stdout + p.stderr)
                self.assertIs(report[key]["discovery"], profile in (key, "both"))
                self.assertIs(report[key]["agent_cli"], True)
                self.assertEqual(report[key]["version"], "0.17.0")
        row, = report["cases"]
        self.assertEqual(row["id"], case)
        replay = out / (case + ".json")
        self.assertEqual(replay.exists(), status == 1 or delta)
        return row, json.loads(replay.read_text()) if replay.exists() else None

    def discovery_program(self, name, body):
        return self.program(name, """if sys.argv[1:] == ['--check', '-n', 'true']:
    sys.exit()
assert sys.argv[1:] == ['--capabilities']
assert not list(Path('.').iterdir())
""" + body, "0.17.0")

    def inventory(self, name, options):
        obj = dict(schema=1, options=options, future="secret")
        return self.discovery_program(name, f"print({json.dumps(obj)!r})")

    def test_same_version_discovery(self):
        old = self.discovery_program("old", "print('Error: unknown option: capabilities', file=sys.stderr)\nsys.exit(2)")
        new = self.inventory("new", discovery.OPTIONS)
        self.assertEqual(self.check(old, old, "discovery", 0, profile="neither")[0]["outcome"], "pass")
        row, _ = self.check(old, new, "discovery", 0, profile="after")
        self.assertEqual(row["outcome"], "addition")
        self.assertEqual(row["inventories"], [None, discovery.evidence(discovery.OPTIONS)])
        self.assertEqual(self.check(new, new, "discovery", 0, profile="both")[0]["outcome"], "pass")
        self.check(new, old, "discovery", 1, profile="before")
        self.check(new, old, "discovery", 1, profile="both")
        self.check(new, new, "discovery", 1, profile="after")
        self.check(self.discovery_program("other error", "sys.exit(2)"), new, "discovery", 1, profile="after")

    def test_discovery_additions_removals_and_renames(self):
        new = self.inventory("new", discovery.OPTIONS)
        extra = self.inventory("extra", discovery.OPTIONS + ["--z-secret"])
        row, replay = self.check(new, extra, "discovery", 0, profile="both", delta=True)
        self.assertEqual(row["outcome"], "addition")
        self.assertEqual(replay["added"], ["--z-secret"])
        renamed = self.inventory("renamed", discovery.OPTIONS + ["--z-other"])
        for after in (new, renamed):
            row, replay = self.check(extra, after, "discovery", 1, profile="both")
            self.assertIn("removed", row["after_errors"])
            self.assertEqual(replay["removed"], ["--z-secret"])
        for missing in ("--ascii-output", "--capabilities"):
            bad = self.inventory("missing", [n for n in discovery.OPTIONS if n != missing])
            row, _ = self.check(bad, bad, "discovery", 1, profile="both")
            self.assertEqual(row["before_errors"], ["missing"])
            self.assertEqual(row["after_errors"], ["missing"])

    def test_source_inventory_can_grow_without_changing_older_profiles(self):
        prior = self.inventory("prior", discovery.BASE_OPTIONS)
        expanded = discovery.BASE_OPTIONS + ["--z-next"]
        candidate = self.inventory("candidate", expanded)
        builds = [dict(discovery=True)] * 2
        with patch.object(discovery, "OPTIONS", expanded):
            row = compare_discovery([prior, candidate], builds, self.root, 2)
            self.assertEqual(row["outcome"], "addition")
            self.assertEqual([s["count"] for s in row["inventories"]], [43, 44])
            self.assertEqual(compare_discovery([candidate, prior], builds, self.root, 2)["outcome"], "fail")
            row = compare_discovery([prior, prior], builds, self.root, 2, current=True)
            self.assertEqual(row["before_errors"], ["current-inventory"])
            self.assertEqual(row["after_errors"], row["before_errors"])
            row = compare_discovery([candidate, candidate], builds, self.root, 2, current=True)
            self.assertEqual(row["outcome"], "pass")

    def test_discovery_schema_and_framing(self):
        names = discovery.OPTIONS
        obj = dict(schema=1, options=names)
        data = json.dumps(obj).encode() + b"\n"
        invalid = [b"", b"\xff\n", b"[]\n", b"{}\n", data.rstrip(), data * 2, data + b"\n",
                   data.replace(b"{", b'{"schema":1,'), data.replace(b"{", b'{"future":NaN,')]
        for key, values in [("schema", [True, 1.0, "1", 2, None]),
                            ("options", [None, {}, "text", names[::-1], names + [names[-1]]])]:
            invalid.extend(json.dumps({**obj, key: value}).encode() + b"\n" for value in values)
        for name in (1, [], "-a", "--", "---bad", "--z-", "--z--bad", "--z_1", "--雪", "--z/private"):
            invalid.append(json.dumps(dict(obj, options=names + [name])).encode() + b"\n")
        for i, raw in enumerate(invalid):
            with self.subTest(i=i), self.assertRaises(ValueError):
                discovery.inventory(raw)

    def test_discovery_isolation_and_local_replay(self):
        good = self.inventory("good", discovery.OPTIONS)
        body = f"print({json.dumps(dict(schema=1, options=discovery.OPTIONS))!r})\n"
        for operation, error in [("sys.exit(5)", "status"), ("os.read(0, 1)", "stdin"),
                                 ("Path('secret').touch()", "files"),
                                 ("print('secret', file=sys.stderr)", "stderr")]:
            bad = self.discovery_program("bad", body + operation)
            self.assertIn(error, probe_discovery(bad, True, 2)[2])
        bad = self.discovery_program("private", "sys.stdout.buffer.write(b'secret\\xff\\n')")
        row, replay = self.check(good, bad, "discovery", 1, profile="both")
        self.assertEqual(row["after_errors"], ["json"])
        self.assertEqual(bytes.fromhex(replay["after"]["stdout_hex"]), b"secret\xff\n")
        slow = self.discovery_program("slow", "sys.stdin.read()")
        row = compare_discovery([slow, slow], [dict(discovery=True)] * 2, self.root, 0.1)
        self.assertEqual(row["outcome"], "fail")
        self.assertEqual(row["timed_out"], [True, True])

    def test_equal_wrong_outputs_and_different_builds(self):
        wrong = self.program("wrong build", "print('secret', os.getcwd())")
        right = self.program("correct build", "sys.exit(4)")
        row, replay = self.check(right, wrong, "exit-empty", 1)
        self.assertEqual(row["changed"], ["status", "stdout"])
        self.assertEqual(row["before_errors"], [])
        self.assertEqual(replay["args"], ["-ce", "empty"])
        self.assertEqual(bytes.fromhex(replay["stdin_hex"]), b"1\n")
        self.assertEqual(replay["before"]["status"], 4)
        self.assertIn(b"secret", bytes.fromhex(replay["after"]["stdout_hex"]))
        bad = self.program("both wrong", "print('wrong')")
        row, _ = self.check(bad, bad, "exit-empty", 1)
        self.assertEqual(row["changed"], [])
        self.assertEqual(row["before_errors"], ["status", "stdout"])
        self.assertEqual(row["after_errors"], row["before_errors"])
        self.assertEqual(self.check(right, right, "exit-empty", 0)[0]["outcome"], "pass")

    def test_cbor_edit_both_builds_must_match_the_fixture(self):
        group = {case.name: case for case in cbor_edit_cases()}
        self.assertEqual(len(group), 16)
        self.assertTrue(group.keys().isdisjoint(c.name for c in cases()))
        builds = [dict(version="0.17.0", agent_cli=True)] * 2

        def check(case, fault, expected):
            seen = set()

            def invoke(program, args, data, cwd, timeout):
                path = cwd / "n.cbor"
                if args == ["-c", ".", "n.cbor"]:
                    self.assertIn((program, cwd), seen)
                    output = {"missing": b"-18\n", "extra": b"-18\n10\n1\n"}.get(fault, b"-18\n10\n")
                    return subprocess.CompletedProcess(args, 0, output, b"")
                self.assertNotIn(cwd, {directory for _, directory in seen})
                seen.add((program, cwd))
                self.assertEqual(path.stat().st_mode & 0o777, 0o640)
                if "--json-errors" in args:
                    self.assertEqual(path.read_bytes(), b"\x01\x18")
                    if fault == "partial":
                        path.write_bytes(b"\x01")
                    event = dict(kind="diagnostic", message="truncated", category="input",
                                 status=5, code="invalid_input", file="n.cbor")
                    return subprocess.CompletedProcess(args, 5, b"", json.dumps(event).encode() + b"\n")
                self.assertEqual(path.read_bytes(), b"\x01")
                path.write_bytes(b"1" if fault == "bytes" else b"1\n")
                if fault == "mode":
                    path.chmod(0o600)
                if fault == "leftover":
                    (cwd / "staged").touch()
                return subprocess.CompletedProcess(args, 0, b"", b"")

            with patch("upgrade.invoke", side_effect=invoke):
                row = compare(group[case], ["before", "after"], builds, self.root, 5, False)
            self.assertEqual(len(seen), 2)
            self.assertEqual(row["changed"], [])
            self.assertEqual(row["outcome"], "fail" if fault else "pass")
            for side in ("before_errors", "after_errors"):
                self.assertEqual(row[side], expected)

        for fault, errors in [
            (None, []), ("bytes", ["files", "readback.files"]),
            ("missing", ["readback.stdout"]), ("extra", ["readback.stdout"]),
            ("mode", ["modes", "readback.modes"]),
            ("leftover", ["files", "modes", "readback.files", "readback.modes"]),
        ]:
            with self.subTest(fault=fault):
                check("cbor-edit-short-default", fault, errors)
        check("cbor-edit-long-to-truncated", None, [])
        check("cbor-edit-long-to-truncated", "partial", ["files"])

    def test_record_io_requires_a_read_failure_on_both_sides(self):
        def build(name, status, category, **extra):
            event = dict(kind="diagnostic", message="read failed", file=".", category=category, status=status,
                         **extra)
            return self.program(name, f"""if sys.argv[1:] == ['--check', '-n', 'true']:
    sys.exit()
assert sys.argv[1:] == ['--json-errors', '--from', 'csv', '-nc', 'inputs', 'first.csv', '.']
assert Path('first.csv').read_bytes() == b'1\\n'
print('[1]')
print({json.dumps(event)!r}, file=sys.stderr)
sys.exit({status})""", "0.17.0")

        good = build("fixed", 2, "io")
        self.assertEqual(self.check(good, good, "record-io", 0)[0]["outcome"], "pass")
        for bad in (build("published", 5, "input", code="invalid_input"), build("lost", 5, "evaluation"),
                    build("stale", 2, "io", code="invalid_input")):
            row, _ = self.check(good, bad, "record-io", 1)
            self.assertEqual(row["before_errors"], [])
            self.assertTrue(row["after_errors"])

    def test_transitions_only_match_exact_files_case_and_versions(self):
        def build(version, data):
            return self.program("tool " + version,
                                f"assert not Path('.csv').exists()\nPath('.csv').write_bytes({data!r})", version)
        old = build("0.14.0", b"1,2\n")
        new = build("0.15.0", b"[1,2]\n")
        row, replay = self.check(old, new, "dotfile", 1)
        self.assertEqual(row["changed"], ["files"])
        self.assertEqual(replay["before"]["files_hex"], {".csv": "312c320a"})
        self.assertEqual(replay["after"]["files_hex"], {".csv": "5b312c325d0a"})
        self.assertEqual(self.check(old, new, "dotfile", 0, allow=True)[0]["outcome"], "transition")
        self.check(old, new, "explicit-csv", 1, allow=True)
        self.check(new, old, "dotfile", 1, allow=True)
        self.check(old, build("0.15.1", b"[1,2]\n"), "dotfile", 1, allow=True)
        self.check(old, build("0.15.0", b"[1,2]"), "dotfile", 1, allow=True)

    def test_stage_replay_and_timeout(self):
        bad = self.program("leaks temporary file", "Path('leftover').touch()")
        row, replay = self.check(bad, bad, "stage-failure", 1)
        self.assertEqual(row["after_errors"], ["status", "stderr", "files"])
        self.assertEqual(replay["initial_hex"], {"keep.json": "390a"})
        self.assertIn("leftover", replay["after"]["files_hex"])
        slow = self.program("slow", "time.sleep(10)")
        self.assertIsNone(execute(slow, next(cases()), 0.1).status)

    def test_pinned_preflight_must_succeed_silently(self):
        old = self.program("old", "sys.exit(2 if '--check' in sys.argv else 4)")
        for behavior in ("sys.exit(2)", "print('noise')", "print('noise', file=sys.stderr)", "pass"):
            with self.subTest(behavior=behavior):
                new = self.program("new", f"if '--check' in sys.argv:\n    {behavior}\nelse:\n    sys.exit(4)")
                out = self.root / f"result {len(list(self.root.iterdir()))}"
                cmd = [sys.executable, Path(__file__).with_name("upgrade.py"), "--before", old,
                       "--after", new, "--agent-cli", "after", "--case", "exit-empty", "--output", out]
                p = subprocess.run(cmd, capture_output=True, timeout=15)
                if behavior == "pass":
                    self.assertEqual(p.returncode, 0, p.stderr)
                else:
                    self.assertNotEqual(p.returncode, 0)
                    self.assertIn(b"after", p.stderr)
                    self.assertIn(b"--check", p.stderr)
                    self.assertFalse((out / "report.json").exists())

    def test_same_version_preflight_profiles(self):
        old = self.program("old", """print('{"kind":"diagnostic","category":"usage","message":"unknown","status":2}', file=sys.stderr)
sys.exit(2)""")
        new = self.program("new", """if '--check' in sys.argv:
    sys.exit()
print('{"file":"<stdin>","format":"json","plan":"aggregate","streaming":true,"group_limits":true,"max_groups":null,"max_group_bytes":4096,"spill_allowed":true}')""")
        self.assertEqual(self.check(old, new, "explain", 0)[0]["outcome"], "addition")
        self.assertEqual(self.check(new, new, "explain", 0)[0]["outcome"], "pass")
        self.check(new, old, "explain", 1)
        bad = self.program("missing event", "sys.exit()")
        self.assertIn("stdout[1].count", self.check(new, bad, "explain", 1)[0]["after_errors"])


class EventChecks(unittest.TestCase):
    def setUp(self):
        self.cases = {case.name: case for case in cases()}

    def errors(self, case, data, agent=True, stream="stderr"):
        expected = self.cases[case].expected
        actual = Result(expected.status, expected.stdout, expected.stderr, expected.files)
        setattr(actual, stream, data)
        return differences(actual, expected, agent)

    @staticmethod
    def lines(*events):
        return b"".join(json.dumps(e).encode() + b"\n" for e in events)

    def test_recovery_types_and_location(self):
        event = dict(kind="diagnostic", category="input", file="<stdin>", message="different",
                     recoverable=True, status=0, line=1, column=5, path=[1], future=True)
        data = self.lines(event)
        self.assertEqual(self.errors("recovery", data, agent=False), [])
        self.assertEqual(self.errors("recovery", data), ["stderr[1].code"])
        event["code"] = "invalid_input"
        self.assertEqual(self.errors("recovery", self.lines(event)), [])
        for key, value in [("status", False), ("status", "0"), ("line", 1.0), ("column", 4),
                           ("recoverable", 1), ("path", [True]), ("category", "future"),
                           ("code", "invalid_filter"), ("message", "")]:
            with self.subTest(key=key, value=value):
                self.assertEqual(self.errors("recovery", self.lines({**event, key: value})),
                                 [f"stderr[1].{key}"])
        del event["recoverable"]
        self.assertEqual(self.errors("recovery", self.lines(event)), ["stderr[1].recoverable"])

    def test_statistics_order_and_resource_ranges(self):
        first, second, error = self.cases["stats-then-error"].expected.events["stderr"]
        counters = dict(peak_bytes=300, spill_bytes=3, merge_write_bytes=0, encoded_rows=1,
                        payload_buffers=1, peak_group_rows=1, merge_passes=0, peak_merge_bytes=0,
                        peak_accumulator_bytes=0, peak_pipeline_bytes=0, peak_output_bytes=12,
                        materialized=False)
        a = dict(first, **counters)
        b = dict(second, **counters)
        b.update(peak_bytes=320, spill_bytes=8, future=True)
        e = dict(error, message="parse failed")
        check = lambda *events: self.errors("stats-then-error", self.lines(*events))
        self.assertEqual(check(a, b, e), [])
        self.assertIn("stderr[1].file", check(b, a, e))
        self.assertIn("stderr[2].kind", check(a, e, b))
        self.assertIn("stderr[3].count", check(a, b))
        for key, value in [("peak_bytes", 4097), ("peak_output_bytes", 321), ("spill_bytes", -1),
                           ("output_rows", True), ("materialized", 0), ("code", "invalid_input"),
                           ("plan", "summary"), ("output_bytes", 6)]:
            self.assertIn(f"stderr[2].{key}", check(a, {**b, key: value}, e))
        del b["group_count"]
        self.assertIn("stderr[2].group_count", check(a, b, e))

    def test_sequence_framing_and_plan(self):
        data = b'\x1e[[0],1]\n\x1e["any text",[1]]\n\x1e[[],2]\n'
        check = lambda raw: self.errors("stream-errors", raw, stream="stdout")
        self.assertEqual(check(data), [])
        self.assertEqual(check(data[1:]), ["stdout[1].RS"])
        self.assertEqual(check(data[:-1]), ["stdout[3].LF"])
        self.assertEqual(check(data.replace(b"[1]", b"[0]")), ["stdout[2].path"])
        self.assertEqual(check(data.replace(b"2]", b"NaN]")), ["stdout[3].json"])
        plan, = self.cases["explain"].expected.events["stdout"]
        for key, value in [("group_limits", 1), ("plan", "unknown"), ("max_groups", 0)]:
            errors = self.errors("explain", self.lines({**plan, key: value}), stream="stdout")
            self.assertEqual(errors, [f"stdout[1].{key}"])


if __name__ == "__main__":
    unittest.main()
