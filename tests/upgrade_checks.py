"""Offline fixtures for upgrade.py. No installed rjaq or network required."""

import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import upgrade
import discovery
from upgrade import cases, cbor_edit_cases, compare, compare_discovery, differences, execute, identity, probe_discovery, probe_preflight, Result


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

    def legacy_program(self, name, body, version="0.16.0"):
        return self.program(name, """if sys.argv[1:] == ['--check', '-n', 'true']:
    print('Error: unknown option: check', file=sys.stderr)
    sys.exit(2)
""" + body, version)

    def check(self, before, after, case, status, *, allow=False, profile=None, delta=False, umask=-1):
        out = self.root / f"report {len(list(self.root.iterdir()))}"
        cmd = [sys.executable, Path(__file__).with_name("upgrade.py"), "--before", before,
               "--after", after, "--case", case, "--output", out]
        if allow:
            cmd.append("--allow-known")
        if profile:
            cmd.extend(["--agent-cli", "both", "--discovery", profile])
        p = subprocess.run(cmd, capture_output=True, timeout=15, umask=umask,
                           env=dict(os.environ, PRIVATE_MARKER="secret"))
        self.assertEqual(p.returncode, status, p.stderr)
        raw = (out / "report.json").read_text()
        self.assertNotIn(str(self.root), raw)
        self.assertNotIn("secret", raw)
        self.assertNotIn(b"secret", p.stdout + p.stderr)
        self.assertNotIn(os.fsencode(self.root), p.stdout + p.stderr)
        self.assertNotIn(b"secret".hex().encode(), raw.encode() + p.stdout + p.stderr)
        self.assertNotIn("stdin_unread", raw)
        report = json.loads(raw)
        self.assertEqual(report["schema"], 3 if profile else 2)
        for key, exe in [("before", before), ("after", after)]:
            self.assertEqual(report[key]["sha256"], hashlib.sha256(exe.read_bytes()).hexdigest())
            if profile:
                self.assertIs(report[key]["discovery"], profile in (key, "both"))
                self.assertIs(report[key]["agent_cli"], True)
                self.assertEqual(report[key]["version"], "0.17.0")
        if case == "stage-failure":
            self.assertNotIn("keep.json", raw)
            self.assertNotIn('"390a"', raw)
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
        for side in ("before", "after"):
            self.assertIs(replay[side]["stdin_unread"], True)
            self.assertEqual(replay[side]["files_hex"], {})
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

    def test_row_limit_adds_to_the_frozen_inventory(self):
        self.assertNotIn("--max-row-bytes", discovery.BASE_OPTIONS)
        self.assertIn("--max-row-bytes", discovery.OPTIONS)
        old = self.inventory("previous", discovery.BASE_OPTIONS)
        current = self.inventory("current", discovery.OPTIONS)
        row, replay = self.check(old, current, "discovery", 0, profile="both", delta=True)
        self.assertEqual(row["outcome"], "addition")
        self.assertIn("--max-row-bytes", replay["added"])
        self.assertEqual(replay["removed"], [])
        self.assertIn("current-inventory", probe_discovery(old, True, 2, current=True)[2])
        self.assertEqual(probe_discovery(current, True, 2, current=True)[2], [])

    def test_threads_adds_to_the_previous_inventory(self):
        previous = sorted([*discovery.BASE_OPTIONS, "--max-row-bytes"])
        self.assertNotIn("--threads", previous)
        old = self.inventory("stable", previous)
        current = self.inventory("candidate", discovery.OPTIONS)
        row, replay = self.check(old, current, "discovery", 0, profile="both", delta=True)
        self.assertEqual(row["outcome"], "addition")
        self.assertEqual(replay["added"], ["--threads"])
        self.assertEqual(replay["removed"], [])
        self.assertIn("current-inventory", probe_discovery(old, True, 2, current=True)[2])
        self.assertEqual(probe_discovery(current, True, 2, current=True)[2], [])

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

        stuck = self.discovery_program("stuck", "os.read(0, 1)\nPath('secret').write_bytes(b'x')\nsys.stdin.read()")
        row = compare_discovery([good, stuck], [dict(discovery=True)] * 2, self.root, 1)
        self.assertEqual(row["timed_out"], [False, True])
        self.assertEqual(row["after_errors"][:2], ["stdin", "files"])
        self.assertNotIn("secret", json.dumps(row))
        observed = json.loads((self.root / "discovery.json").read_text())["after"]
        self.assertIs(observed["stdin_unread"], False)
        self.assertEqual(observed["files_hex"], {"secret": "78"})

    def test_discovery_private_observations(self):
        legacy = "print('Error: unknown option: capabilities', file=sys.stderr)\nsys.exit(2)"
        listing = f"print({json.dumps(dict(schema=1, options=discovery.OPTIONS))!r})"
        write = "Path('secret').write_bytes(b'secret\\x00\\xff')"
        read = "os.read(0, 1)"
        for profile, reply, inventory in [("neither", legacy, None),
                                          ("both", listing, discovery.evidence(discovery.OPTIONS))]:
            for before, after, unread, files in [
                (write, read, (True, False), ({"secret": b"secret\x00\xff"}, {})),
                (read + "\n" + write, "Path('secret-other').write_bytes(b'x')",
                 (False, True), ({"secret": b"secret\x00\xff"}, {"secret-other": b"x"})),
            ]:
                with self.subTest(profile=profile, before=before):
                    left = self.discovery_program("left", before + "\n" + reply)
                    right = self.discovery_program("right", after + "\n" + reply)
                    row, replay = self.check(left, right, "discovery", 1, profile=profile)
                    self.assertEqual(replay["stdin_hex"], "310a")
                    errors = []
                    for side, untouched, observed in zip(("before", "after"), unread, files):
                        self.assertIs(replay[side]["stdin_unread"], untouched)
                        self.assertEqual(replay[side]["files_hex"], {k: v.hex() for k, v in observed.items()})
                        errors.append(([] if untouched else ["stdin"]) + (["files"] if observed else []))
                    self.assertEqual(row, dict(id="discovery", outcome="fail", changed=[], timed_out=[False, False],
                                               before_errors=errors[0], after_errors=errors[1],
                                               inventories=[inventory, inventory]))

    def test_discovery_skips_links_directories_and_pipes(self):
        clean = self.inventory("clean", discovery.OPTIONS)
        target = self.root / "secret-target"
        target.write_bytes(b"secret")
        # check() bounds the whole comparison even if a regression opens the FIFO.
        dirty = self.discovery_program("dirty", f"""
Path("secret-dir").mkdir()
Path("secret-dir/nested").write_bytes(b"secret")
Path("secret-link").symlink_to({str(target)!r})
os.link({str(target)!r}, "secret-hardlink")
os.mkfifo("secret-pipe")
Path("secret-empty").touch()
Path("secret-large").write_bytes(b"x" * 4097)
print({json.dumps(dict(schema=1, options=discovery.OPTIONS))!r})
""")
        row, replay = self.check(clean, dirty, "discovery", 1, profile="both")
        self.assertEqual(row["before_errors"], [])
        self.assertEqual(row["after_errors"], ["files"])
        self.assertEqual(replay["before"]["files_hex"], {})
        self.assertEqual(replay["after"]["files_hex"], {
            "secret-dir": None, "secret-link": None, "secret-hardlink": None, "secret-pipe": None,
            "secret-empty": "", "secret-large": None,
        })

    def test_discovery_bounds_each_side(self):
        def many(count):
            return self.discovery_program(str(count), f"""
for n in range({count}):
    Path(f"secret-{{n}}").write_bytes(b"x" * 4096)
print("Error: unknown option: capabilities", file=sys.stderr)
sys.exit(2)
""")

        row, replay = self.check(many(16), many(17), "discovery", 1, profile="neither")
        for side in ("before", "after"):
            self.assertEqual(row[side + "_errors"], ["files"])
            self.assertIs(replay[side]["more_files"], side == "after")
            files = replay[side]["files_hex"]
            self.assertEqual(len(files), 16)
            self.assertCountEqual(files.values(), ["78" * 4096] * 4 + [None] * 12)

    def test_program_replaced_and_restored_during_launch(self):
        # All three programs have the same version, size and observable behavior.
        explain = next(c for c in cases() if c.name == "explain")
        plan, = explain.expected.events["stdout"]
        options = dict(schema=1, options=discovery.OPTIONS)
        body = f"""
if '--check' in sys.argv:
    sys.exit()
if '--explain' in sys.argv:
    print({json.dumps(plan)!r})
elif '--capabilities' in sys.argv:
    print({json.dumps(options)!r})
elif '-i' in sys.argv:
    Path('n.cbor').write_bytes(b'1\\n')
elif sys.argv[1:] == ['-c', '.', 'n.cbor']:
    print('-18\\n10')
else:
    assert sys.argv[1:] == ['-ce', 'empty']
    sys.exit(4)
"""
        before, after, spare = [self.program(label, body + "# " + label, "0.17.0") for label in "ABC"]
        saved = self.root / "saved"
        launch = subprocess.run
        edit = next(cbor_edit_cases())

        def replace(command, **kwargs):
            if command[0] != target or command[1:] != trigger:
                return launch(command, **kwargs)
            calls.append(command)
            target.rename(saved)
            spare.rename(target)
            try:
                return launch(command, **kwargs)
            finally:
                target.rename(spare)
                saved.rename(target)

        for case, trigger, phase in [
            ("exit-empty", ["--version"], "version"),
            ("exit-empty", ["--check", "-n", "true"], "preflight"),
            ("exit-empty", ["-ce", "empty"], "exit-empty"),
            ("explain", explain.args, "explain"),
            ("cbor-edit", edit.readback, edit.name + " readback"),
            ("discovery", ["--capabilities"], "discovery"),
        ]:
            for side, target in (("before", before), ("after", after)):
                with self.subTest(phase=phase, side=side):
                    calls = []
                    out = self.root / f"{side} {phase}"
                    argv = ["upgrade.py", "--before", str(before), "--after", str(after), "--output", str(out),
                            "--case", case, "--agent-cli", "both", "--discovery", "both"]
                    with patch.object(sys, "argv", argv), patch.object(subprocess, "run", replace), \
                            patch.object(upgrade, "cbor_edit_cases", return_value=[edit]), \
                            patch("sys.stderr", new_callable=StringIO) as err, patch("sys.stdout", StringIO()), \
                            self.assertRaises(SystemExit) as stopped:
                        upgrade.main()
                    self.assertEqual(stopped.exception.code, 2)
                    self.assertEqual(len(calls), 1)
                    self.assertIn(f"{side}: program changed during {phase}", err.getvalue())
                    self.assertNotIn(str(self.root), err.getvalue())
                    self.assertFalse((out / "report.json").exists())
        self.check(before, after, "exit-empty", 0)
        self.check(before, before, "discovery", 0, profile="both")

    def test_equal_wrong_outputs_and_different_builds(self):
        wrong = self.legacy_program("wrong build", "print('secret', os.getcwd())")
        right = self.legacy_program("correct build", "sys.exit(4)")
        row, replay = self.check(right, wrong, "exit-empty", 1)
        self.assertEqual(row["changed"], ["status", "stdout"])
        self.assertEqual(row["before_errors"], [])
        self.assertEqual(replay["args"], ["-ce", "empty"])
        for key in ("before", "after", "expected_before", "expected_after"):
            self.assertNotIn("stdin_unread", replay[key])
        self.assertEqual(bytes.fromhex(replay["stdin_hex"]), b"1\n")
        self.assertEqual(replay["before"]["status"], 4)
        self.assertEqual(set(replay["before"]), {"status", "stdout_hex", "stderr_hex", "files_hex", "events"})
        self.assertIn(b"secret", bytes.fromhex(replay["after"]["stdout_hex"]))
        bad = self.legacy_program("both wrong", "print('wrong')")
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

    def message_program(self, name, case, message, *, legacy=False, escaped=False):
        if case == "invalid_filter":
            event = dict(kind="diagnostic", category="compile", code="invalid_filter",
                         byte=2, status=3, message=message, future="secret")
            payload = (json.dumps(event, ensure_ascii=escaped) + "\n").encode()
            body = f"sys.stderr.buffer.write({payload!r})\nsys.exit(3)"
        else:
            self.assertEqual(case, "stream-errors")
            line = json.dumps([message, [1]], ensure_ascii=escaped).encode()
            payload = b"\x1e[[0],1]\n\x1e" + line + b"\n\x1e[[],2]\n"
            body = f"sys.stdout.buffer.write({payload!r})"
        if legacy:
            return self.legacy_program(name, body), payload
        check = "if sys.argv[1:] == ['--check', '-n', 'true']: sys.exit()\n"
        return self.program(name, check + body, "0.17.0"), payload

    def test_blank_messages_and_private_prose(self):
        for case, stream, field, translated in [
            ("invalid_filter", "stderr", "stderr[1].message", " \tエラー: 無効なフィルタ\u3000 "),
            ("stream-errors", "stdout", "stdout[2].message", " \t错误：无效输入\u3000 "),
        ]:
            good, raw = self.message_program("good", case, "secret failure")
            intl, _ = self.message_program("intl", case, translated)
            self.assertEqual(self.check(good, intl, case, 0)[0]["outcome"], "pass")
            blank, _ = self.message_program("blank", case, " \t\u3000")
            row, replay = self.check(good, blank, case, 1)
            self.assertEqual(row["before_errors"], [])
            self.assertEqual(row["after_errors"], [field])
            self.assertEqual(bytes.fromhex(replay["before"][stream + "_hex"]), raw)

    def test_decoded_message_surrogates(self):
        for case, stream, field in [("invalid_filter", "stderr", "stderr[1].message"),
                                    ("stream-errors", "stdout", "stdout[2].message")]:
            # Exercise legacy and agent validation on opposite sides of each replay.
            for text, escaped in [("🚀", True), ("🚀", False), ("输入错误", False), (r"\ud800", False)]:
                with self.subTest(case=case, text=text, escaped=escaped):
                    before, _ = self.message_program("before", case, text, legacy=True, escaped=escaped)
                    after, _ = self.message_program("after", case, text, escaped=escaped)
                    self.assertEqual(self.check(before, after, case, 0)[0]["outcome"], "pass")

            for shape, bad in [("high", "\ud800"), ("low", "\udc00"),
                               ("embedded", "secret\ud800text"), ("reversed", "\udc00\ud800")]:
                for affected in ("before", "after", "both"):
                    with self.subTest(case=case, shape=shape, affected=affected):
                        left = affected in ("before", "both")
                        right = affected in ("after", "both")
                        before, first = self.message_program("before", case, bad if left else "secret",
                                                             legacy=True, escaped=True)
                        after, second = self.message_program("after", case, bad if right else "secret",
                                                             escaped=True)
                        row, replay = self.check(before, after, case, 1)
                        self.assertEqual(row["before_errors"], [field] if left else [])
                        self.assertEqual(row["after_errors"], [field] if right else [])
                        self.assertNotIn(json.dumps(bad), json.dumps(row))
                        self.assertEqual(bytes.fromhex(replay["before"][stream + "_hex"]), first)
                        self.assertEqual(bytes.fromhex(replay["after"][stream + "_hex"]), second)

    def test_transitions_only_match_exact_files_case_and_versions(self):
        def build(version, data):
            return self.legacy_program("tool " + version,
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

    def test_stage_failure_permissions(self):
        def program(name, effect):
            body = r"""
assert sys.argv[1:] == ["-c", "-o", "keep.json", "."]
assert sys.stdin.buffer.read() == b"1\n[1,]\n"
target = Path("keep.json")
assert target.read_bytes() == b"9\n"
print("Error: input starting at line 2: expected JSON value at byte 3", file=sys.stderr)
"""
            return self.legacy_program(name, body + effect + "\nsys.exit(5)")

        good = program("preserved", "")
        mode = program("permission change", "target.chmod(0o600)")
        short = program("missing LF", "target.write_bytes(b'9')")
        for mask in (0o022, 0o077):
            for before, after, left, right in [
                (good, good, [], []),
                (mode, good, ["modes"], []),
                (good, mode, [], ["modes"]),
                (mode, mode, ["modes"], ["modes"]),
                (good, short, [], ["files"]),
            ]:
                with self.subTest(mask=oct(mask), before=before.name, after=after.name):
                    failed = bool(left or right)
                    row, replay = self.check(before, after, "stage-failure", int(failed), umask=mask)
                    self.assertEqual(row["outcome"], "fail" if failed else "pass")
                    self.assertEqual(row["changed"], [] if left == right else left + right)
                    self.assertEqual(row["before_errors"], left)
                    self.assertEqual(row["after_errors"], right)
                    if failed:
                        self.assertEqual(replay.get("initial_modes"), {"keep.json": 0o640})
                        for side, errors in (("before", left), ("after", right)):
                            actual = replay[side]
                            self.assertEqual(replay["expected_" + side]["modes"], {"keep.json": 0o640})
                            mode_seen = 0o600 if "modes" in errors else 0o640
                            content = "39" if "files" in errors else "390a"
                            self.assertEqual(actual["modes"], {"keep.json": mode_seen})
                            self.assertEqual(actual["files_hex"], {"keep.json": content})

    def test_stage_replay_and_timeout(self):
        bad = self.legacy_program("leaks temporary file", "Path('leftover').touch()")
        row, replay = self.check(bad, bad, "stage-failure", 1)
        self.assertEqual(row["after_errors"], ["status", "stderr", "files", "modes"])
        self.assertEqual(replay["initial_hex"], {"keep.json": "390a"})
        self.assertIn("leftover", replay["after"]["files_hex"])
        self.assertIn("leftover", replay["after"]["modes"])
        slow = self.program("slow", "time.sleep(10)")
        self.assertIsNone(execute(slow, next(cases()), 0.1).status)

    def test_pinned_preflight_must_succeed_silently(self):
        old = self.legacy_program("old", "sys.exit(4)")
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

    def test_version_probe_rejects_input_waits_and_leftovers(self):
        clean = self.program("clean", "sys.exit(0 if '--check' in sys.argv else 4)")
        self.assertEqual(identity(clean, 2)["version"], "0.16.0")
        self.check(clean, clean, "exit-empty", 0)
        faults = [
            ("stdin", "os.read(0, 1)", "read stdin"),
            ("timeout", "sys.stdin.buffer.read()", "timed out"),
            ("files", "Path('secret').touch()", "left files"),
        ]
        for label, body, reason in faults:
            bad = self.root / label
            bad.write_text(f"#!{sys.executable}\nimport os, sys\nfrom pathlib import Path\n"
                           "if sys.argv[1:] == ['--version']:\n"
                           f"    {body}\n    print('rjaq 0.16.0')\n    sys.exit()\n"
                           "sys.exit(0 if '--check' in sys.argv else 4)\n")
            bad.chmod(0o755)
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, reason):
                identity(bad, 0.5)
            for left, right, side in ((bad, clean, "before"), (clean, bad, "after"), (bad, bad, "before")):
                with self.subTest(label=label, left=left.name, right=right.name):
                    out = self.root / f"probe {left.name} {right.name}"
                    cmd = [sys.executable, Path(__file__).with_name("upgrade.py"), "--before", left,
                           "--after", right, "--agent-cli", "both", "--case", "exit-empty", "--output", out]
                    p = subprocess.run(cmd, capture_output=True, timeout=15)
                    self.assertEqual(p.returncode, 2)
                    self.assertEqual(p.stdout, b"")
                    self.assertTrue(p.stderr.endswith(f"{side}: rjaq --version {reason}\n".encode()), p.stderr)
                    self.assertNotIn(os.fsencode(self.root), p.stderr)
                    self.assertNotIn(b"secret", p.stderr)
                    self.assertFalse((out / "report.json").exists())

    def test_same_version_preflight_profiles(self):
        old = self.legacy_program("old", """print('{"kind":"diagnostic","category":"usage","message":"unknown","status":2}', file=sys.stderr)
sys.exit(2)""")
        new = self.program("new", """if '--check' in sys.argv:
    sys.exit()
print('{"file":"<stdin>","format":"json","plan":"aggregate","streaming":true,"group_limits":true,"max_groups":null,"max_group_bytes":4096,"spill_allowed":true}')""")
        self.assertEqual(self.check(old, new, "explain", 0)[0]["outcome"], "addition")
        self.assertEqual(self.check(new, new, "explain", 0)[0]["outcome"], "pass")
        self.check(new, old, "explain", 1)
        bad = self.program("missing event", "sys.exit()")
        self.assertIn("stdout[1].count", self.check(new, bad, "explain", 1)[0]["after_errors"])

    def test_unknown_preflight_rejected_on_either_side(self):
        legacy = self.legacy_program("legacy", "sys.exit(4)")
        modern = self.program("modern", "sys.exit(0 if '--check' in sys.argv else 4)")
        for label, behavior in [
            ("wrong-status", "sys.exit(12)"),
            ("wrong-option", "print('Error: unknown option: private', file=sys.stderr); sys.exit(2)"),
            ("no-diagnostic", "sys.exit(2)"),
            ("extra-stdout", "print('private'); print('Error: unknown option: check', file=sys.stderr); sys.exit(2)"),
            ("extra-stderr", "print('Error: unknown option: check\\nprivate', file=sys.stderr); sys.exit(2)"),
            ("signal", "os.kill(os.getpid(), 15)"),
        ]:
            bad = self.program(label, f"if '--check' in sys.argv:\n    {behavior}\nsys.exit(4)")
            for side, other, flag in [("before", legacy, []), ("after", modern, []),
                                      ("before", modern, ["--agent-cli", "after"]),
                                      ("after", modern, ["--agent-cli", "before"])]:
                with self.subTest(label=label, side=side, flag=flag):
                    before, after = (bad, other) if side == "before" else (other, bad)
                    out = self.root / f"report-{len(list(self.root.iterdir()))}"
                    cmd = [sys.executable, Path(__file__).with_name("upgrade.py"), "--before", before,
                           "--after", after, *flag, "--case", "exit-empty", "--output", out]
                    p = subprocess.run(cmd, capture_output=True, timeout=15)
                    self.assertEqual(p.returncode, 2, p.stderr)
                    self.assertIn(side.encode(), p.stderr)
                    self.assertIn(b"--check", p.stderr)
                    self.assertNotIn(b"private", p.stderr)
                    self.assertFalse(out.exists())

    def test_preflight_isolation_and_replay(self):
        plan = json.dumps(dict(file="<stdin>", format="json", plan="aggregate", streaming=True,
                               group_limits=True, max_groups=None, max_group_bytes=4096, spill_allowed=True))

        def build(name, *, check="", explain=""):
            return self.program(name, f"""if '--check' in sys.argv:
    {check or 'pass'}
    sys.exit()
{explain}
print({plan!r})""")

        clean = build("clean")
        self.assertEqual(probe_preflight(clean, 2)[1], [])
        self.assertEqual(self.check(clean, clean, "explain", 0)[0]["outcome"], "pass")

        for label, operation, expected in [
            ("stdin", "os.read(0, 1)", "stdin"),
            ("files", "Path('secret').touch()", "files"),
        ]:
            with self.subTest(probe="check", case=label):
                bad = build(f"check-{label}", check=operation)
                self.assertEqual(probe_preflight(bad, 2)[1], [expected])
                out = self.root / f"check-{label}-report"
                cmd = [sys.executable, Path(__file__).with_name("upgrade.py"), "--before", clean,
                       "--after", bad, "--agent-cli", "both", "--case", "explain", "--output", out]
                p = subprocess.run(cmd, capture_output=True, timeout=15)
                self.assertNotEqual(p.returncode, 0)
                self.assertIn(b"after", p.stderr)
                self.assertIn(b"--check", p.stderr)
                self.assertIn(expected.encode(), p.stderr)
                self.assertNotIn(b"secret", p.stderr)
                self.assertFalse((out / "report.json").exists())

        one = build("one", explain="os.read(0, 1)")
        full = build("full", explain="os.read(0, 2)")
        file_only = build("file", explain="Path('secret').touch()")
        errors = {clean: [], one: ["stdin"], full: ["stdin"], file_only: ["files"]}
        for left, right, changed in [
            (one, clean, ["stdin"]), (full, clean, ["stdin"]),
            (clean, one, ["stdin"]), (clean, full, ["stdin"]),
            (one, full, []), (clean, file_only, ["files"]),
        ]:
            with self.subTest(before=left.name, after=right.name):
                row, replay = self.check(left, right, "explain", 1)
                self.assertEqual(row, dict(id="explain", outcome="fail", changed=changed,
                                           before_errors=errors[left], after_errors=errors[right],
                                           timed_out=[False, False]))
                self.assertEqual(bytes.fromhex(replay["stdin_hex"]), b"1\n")
                for side, program in (("before", left), ("after", right)):
                    unread = program in (clean, file_only)
                    files = {"secret": ""} if program == file_only else {}
                    self.assertNotIn("stdin_unread", replay["expected_" + side])
                    actual = replay[side]
                    self.assertIs(actual["stdin_unread"], unread)
                    self.assertEqual(actual["status"], 0)
                    self.assertEqual(bytes.fromhex(actual["stdout_hex"]), (plan + "\n").encode())
                    self.assertEqual(actual["stderr_hex"], "")
                    self.assertEqual(actual["files_hex"], files)

        slow_check = build("check-eof", check="sys.stdin.read()")
        result, errors = probe_preflight(slow_check, 0.1)
        self.assertIsNone(result.status)
        self.assertIn("stdin", errors)
        self.assertIn("status", errors)

        explain_case = next(c for c in cases() if c.name == "explain")
        slow_explain = build("explain-eof", explain="sys.stdin.read()")
        builds = [dict(version="0.16.0", agent_cli=True)] * 2
        row = compare(explain_case, [clean, slow_explain], builds, self.root, 0.5, False)
        self.assertEqual(row["timed_out"], [False, True])
        self.assertEqual(row["changed"], ["stdin", "status"])
        self.assertEqual(row["before_errors"], [])
        self.assertEqual(row["after_errors"], ["stdin", "status", "stdout[1].count"])
        replay = json.loads((self.root / "explain.json").read_text())
        self.assertIs(replay["before"]["stdin_unread"], True)
        self.assertIs(replay["after"]["stdin_unread"], False)
        self.assertIsNone(replay["after"]["status"])
        self.assertEqual(replay["after"]["stdout_hex"], "")
        self.assertEqual(replay["after"]["stderr_hex"], "")

    def test_preflight_isolation_rejected_on_auto_and_unselected_sides(self):
        legacy = self.legacy_program("legacy-clean", "sys.exit(4)")
        modern = self.program("modern-clean", "sys.exit(0 if '--check' in sys.argv else 4)")

        # Exercise automatic detection (no --agent-cli) and the unselected side
        # of both pinned modes (--agent-cli after / before).
        cases_to_check = [
            ("auto", [], "before", legacy),
            ("unselected-before", ["--agent-cli", "after"], "before", modern),
            ("unselected-after", ["--agent-cli", "before"], "after", modern),
        ]
        for label, op, expected_label in [
            ("stdin", "os.read(0, 1)", b"stdin"),
            ("files", "Path('secret').touch()", b"files"),
            ("timeout", "sys.stdin.read()", b"timeout"),
        ]:
            bad = self.program(f"bad-{label}", f"if '--check' in sys.argv:\n    {op}\n    sys.exit(2)\nsys.exit(4)")
            for mode, flag, bad_side, other in cases_to_check:
                before_exe, after_exe = (bad, other) if bad_side == "before" else (other, bad)
                with self.subTest(case=label, mode=mode):
                    out = self.root / f"iso-{label}-{mode}"
                    cmd = [sys.executable, Path(__file__).with_name("upgrade.py"), "--before", before_exe,
                           "--after", after_exe, *flag, "--case", "exit-empty", "--output", out]
                    p = subprocess.run(cmd, capture_output=True, timeout=20)
                    self.assertNotEqual(p.returncode, 0)
                    self.assertIn(bad_side.encode(), p.stderr)
                    self.assertIn(b"--check", p.stderr)
                    self.assertIn(expected_label, p.stderr)
                    self.assertNotIn(b"secret", p.stderr)
                    self.assertFalse((out / "report.json").exists())

        # Normal legacy detection still succeeds cleanly under auto and pinned modes.
        for flag in ([], ["--agent-cli", "after"]):
            out = self.root / f"legacy-ok-{len(flag)}"
            cmd = [sys.executable, Path(__file__).with_name("upgrade.py"), "--before", legacy,
                   "--after", modern, *flag, "--case", "exit-empty", "--output", out]
            p = subprocess.run(cmd, capture_output=True, timeout=15)
            self.assertEqual(p.returncode, 0, p.stderr)
            report = json.loads((out / "report.json").read_text())
            self.assertIs(report["before"]["agent_cli"], False)
            self.assertIs(report["after"]["agent_cli"], True)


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

    def test_diagnostic_messages_require_non_whitespace(self):
        diagnostic, = self.cases["recovery"].expected.events["stderr"]
        for message, meaningful in (("", False), (" \t", False), ("\u3000", False),
                                    (42, False), ("different wording", True),
                                    ("  入力エラー  ", True)):
            stderr = self.lines({**diagnostic, "message": message})
            with self.subTest(message=message, stream="stderr"):
                self.assertEqual(self.errors("recovery", stderr),
                                 [] if meaningful else ["stderr[1].message"])
            pair = json.dumps([message, [1]]).encode()
            stdout = b"\x1e[[0],1]\n\x1e" + pair + b"\n\x1e[[],2]\n"
            with self.subTest(message=message, stream="stdout"):
                self.assertEqual(self.errors("stream-errors", stdout, stream="stdout"),
                                 [] if meaningful else ["stdout[2].message"])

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

    def test_duplicate_json_fields_rejected(self):
        # Raw bytes: json.dumps of a dict cannot preserve duplicate keys.
        diagnostic = (b'{"kind": "diagnostic", "category": "input", "file": "<stdin>", '
                      b'"message": "different", "recoverable": true, "code": "invalid_input", '
                      b'"status": %d, "line": 1, "column": 5, "path": [1], "status": %d}\n')
        for first, last in [(5, 0), (0, 5), (0, 0)]:
            with self.subTest(first=first, last=last):
                self.assertEqual(self.errors("recovery", diagnostic % (first, last)),
                                 ["stderr[1].json"])
        nested = (diagnostic % (0, 0)).replace(b'"status": 0, "line"', b'"line"', 1)
        nested = nested[:-2] + b', "future": {"a": 1, "a": 1}}\n'
        self.assertEqual(self.errors("recovery", nested), ["stderr[1].json"])
        plan, = self.cases["explain"].expected.events["stdout"]
        raw_plan = json.dumps(plan).encode()
        for data in (b'{"streaming": false, ' + raw_plan[1:] + b"\n",
                     b'{"streaming": true, ' + raw_plan[1:] + b"\n",
                     raw_plan[:-1] + b', "streaming": false}\n'):
            self.assertEqual(self.errors("explain", data, stream="stdout"), ["stdout[1].json"])
        first, second, error = self.cases["stats-then-error"].expected.events["stderr"]
        counters = dict(peak_bytes=300, spill_bytes=3, merge_write_bytes=0, encoded_rows=1,
                        payload_buffers=1, peak_group_rows=1, merge_passes=0, peak_merge_bytes=0,
                        peak_accumulator_bytes=0, peak_pipeline_bytes=0, peak_output_bytes=12,
                        materialized=False)
        a, b, e = dict(first, **counters), dict(second, **counters), dict(error, message="x")
        raw_a = json.dumps(a).encode()
        for dup_a in (b'{"limit_bytes": 1, ' + raw_a[1:] + b"\n",
                      raw_a[:-1] + b', "limit_bytes": 1}\n'):
            self.assertEqual(self.errors("stats-then-error", dup_a + self.lines(b, e)),
                             ["stderr[1].json"])


if __name__ == "__main__":
    unittest.main()
