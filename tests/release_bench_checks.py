"""Exercise the release benchmark gate offline, with tiny fixtures and no installed peers."""

import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import release_bench as bench


class Checks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "small file"
        self.source.write_bytes(b"1\n")
        self.case = bench.queries.Case(self.source, ["-c", "."], b"1\n")
        self.out = self.root / "fresh"
        self.cli = ["--candidate", str(self.source), "--previous", sys.executable, "--output", str(self.out)]

    def test_coverage(self):
        self.assertLessEqual(bench.MINIMUM.keys() - {"ai", "large-prompt", "public"}, bench.queries.SUITES.keys())
        self.assertEqual(set(bench.CLI), {"jq", "jaq", "gojq", "qj", "sjq"})
        wide = bench.native("defaults", "prompt8.direct", ".usage.total_tokens")
        self.assertEqual(set(wide), {"duckdb"})
        for suite, name in [("ai", "context"), ("ai", "prompt"), ("large-prompt", "large field")]:
            commands = bench.native(suite, name, ".usage.total_tokens")
            self.assertEqual(commands.keys(), wide.keys())
            self.assertIn("1100000000" if suite == "large-prompt" else "70000000", commands["duckdb"][-1])
        self.assertEqual(set(bench.PINS), set(wide) | set(bench.CLI))
        for _, *digests in bench.PINS.values():
            for digest in digests:
                self.assertRegex(digest, "^[a-f0-9]{64}$")
        with patch.object(bench.queries, "SUITES", {}), self.assertRaisesRegex(ValueError, "suite"):
            bench.main(self.cli)
        for suite in ("nested-input", "event-components", "event-subtrees"):
            missing = dict(bench.queries.SUITES)
            del missing[suite]
            with self.subTest(suite=suite):
                with (patch.object(bench.queries, "SUITES", missing), patch.object(bench, "prepare") as prepare,
                      self.assertRaisesRegex(ValueError, "suite")):
                    bench.main(self.cli)
                prepare.assert_not_called()
        for suite, count in (("general", 5), ("indexed-defaults", 9), ("slurp-add", 7), ("nested-input", 5),
                             ("event-components", 11), ("event-subtrees", 5)):
            cases = {str(i): self.case for i in range(count)}
            with (patch.dict(bench.queries.SUITES, {suite: lambda _: cases}),
                  self.assertRaisesRegex(ValueError, "incomplete")):
                bench.cases_for(suite, self.root, None)
        row = ("a", self.source, ["."], b"1\n")
        with patch.object(bench.ai, "fixtures", return_value=[row] * 35):
            with self.assertRaisesRegex(ValueError, "duplicate"):
                bench.cases_for("ai", self.root, None)

    def test_indexed_cases_cannot_replace_each_other(self):
        suite = "indexed-defaults"
        cases = {f"messages{mib}.{name}": self.case._replace(source=self.root / str(mib), args=["-c", name])
                 for mib in (8, 64) for name in ("direct", "zero", "empty", "piped", "records")}
        self.assert_case_coverage(suite, cases, "messages64.piped", "messages8.piped")

    def test_slurped_add_cases_cannot_replace_each_other(self):
        cases = {f"rows{rows}.{name}": self.case._replace(source=self.root / str(rows), args=["-cs", name])
                 for rows in (8192, 65536) for name in ("plain", "default", "field", "reduce")}
        self.assert_case_coverage("slurp-add", cases, "rows65536.default", "rows65536.plain")

    def test_nested_counter_cases_cannot_replace_each_other(self):
        cases = {f"rows{rows}.{name}": self.case._replace(source=self.root / str(rows), args=["-nc", name])
                 for rows in (8192, 65536) for name in ("nested", "flat", "conditional")}
        self.assert_case_coverage("nested-input", cases, "rows65536.nested", "rows65536.flat")

    def test_event_components_cannot_replace_each_other(self):
        names = ("leading", "interior", "negative", "suffix", "whole", "ordinary")
        cases = {f"events{mib}.{name}": self.case._replace(source=self.root / str(mib),
                                                           args=["--stream", "-c", name])
                 for mib in (8, 64) for name in names}
        self.assert_case_coverage("event-components", cases, "events64.leading", "events64.suffix")

    def test_event_subtrees_cannot_replace_each_other(self):
        suite = "event-subtrees"
        cases = bench.queries.SUITES[suite](self.root, count=3)
        self.assert_case_coverage(suite, cases, "split", "fixed")

    def assert_case_coverage(self, suite, cases, target, other):
        for path in {case.source for case in cases.values()}:
            path.write_bytes(path.name.encode())
        programs = {k: self.root / k for k in (*bench.PAIR, *bench.CLI)}
        identities = {k: dict(version="test", binary_sha256=bench.sha(self.source)) for k in bench.PAIR}
        expected = [(str(tool), tuple(c.args), c.source, c.expected, None)
                    for tool in programs.values() for c in cases.values()] * 6
        with patch.dict(bench.queries.SUITES, {suite: lambda _: dict(cases)}):
            with patch.object(bench, "measure", return_value=[1, 2]) as measure:
                bench.run_suite(suite, self.root, None, programs, identities, self.root)
            # Check the commands actually executed, regardless of randomized order.
            actual = [(str(cmd[0]), tuple(cmd[1:]), c.source, c.expected, c.labels)
                      for cmd, c, _ in (call.args for call in measure.call_args_list)]
            self.assertCountEqual(actual, expected)
            for name in tuple(cases):
                cases["other"] = cases.pop(name)
                with self.subTest(renamed=name), self.assertRaisesRegex(ValueError, "incomplete"):
                    bench.cases_for(suite, self.root, None)
                cases[name] = cases.pop("other")
            cases[target] = cases[other]
            with self.assertRaisesRegex(ValueError, "duplicate"):
                bench.cases_for(suite, self.root, None)

    def test_all_tools_must_pass_the_positive_control(self):
        info = {"suite": "defaults", "case": "prompt8.direct"}
        cases = {"prompt8.direct": self.case._replace(args=["-c", ".usage.total_tokens"])}
        commands = list(bench.reference_plan("defaults", cases))
        self.assertEqual(len(commands), 6)
        for name, tool, args in commands:
            with (self.subTest(tool=tool), patch.object(bench, "measure", side_effect=ValueError("unavailable")),
                  self.assertRaisesRegex(ValueError, "required control")):
                bench.comparison(tool, args, info, cases[name], {tool: self.source}, self.root)
        with patch.object(bench, "native", return_value={}), self.assertRaisesRegex(ValueError, "incomplete"):
            list(bench.reference_plan("defaults", cases))
        bench.write_rows(self.out, [dict(info, program="duckdb", status="excluded", failed_round=0, reason="broken")])
        with self.assertRaisesRegex(ValueError, "required control"):
            bench.check_references(self.out, "defaults", cases, {"prompt8.direct": info})

    def test_exact_stdout_status_stderr_timeout_and_pipe(self):
        def run(code, **opts):
            return bench.measure([sys.executable, "-c", code], self.case, self.root, **opts)

        for labels in (None, {"capture": "pipe"}):
            self.case = self.case._replace(labels=labels)
            self.assertGreater(min(run("import sys; print(input())")), 0)
            for code in ("print(True)", "pass", "print(1); print(2)", "print(1); exit(9)",
                         "import sys; print(1); print('warn', file=sys.stderr)"):
                with self.subTest(code=code), self.assertRaises(ValueError):
                    run(code)
            with self.assertRaisesRegex(ValueError, "exceeded"):
                run("import time; time.sleep(10)", timeout=0.1)

    def test_completed_process_must_still_meet_the_deadline(self):
        command = [sys.executable, "-c", "print(1)"]
        limit = 120_000_000_000
        for capture in ("file", "pipe"):
            case = self.case._replace(labels={"capture": capture})
            for elapsed in (limit - 1, limit, limit + 1):
                with (self.subTest(capture=capture, elapsed=elapsed),
                      patch.object(bench.time, "perf_counter_ns", side_effect=[0, elapsed])):
                    if elapsed <= limit:
                        self.assertEqual(bench.measure(command, case, self.root)[0], elapsed / 1e6)
                    else:
                        with self.assertRaisesRegex(ValueError, "exceeded 120s"):
                            bench.measure(command, case, self.root)

    def test_same_time_limit_for_builds_and_references(self):
        case = self.case._replace(args=["-c", "print(1)"])
        programs = dict.fromkeys((*bench.PAIR, "jaq", "qq"), Path(sys.executable))
        identities = {k: dict(version="test", binary_sha256=bench.sha(path)) for k, path in programs.items()}
        info = dict(suite="public", case="SWE messages")
        with patch.object(bench, "wait_bounded", wraps=bench.wait_bounded) as wait:
            bench.paired("public", {info["case"]: case}, {info["case"]: info},
                         programs, identities, self.root, self.out)
            for tool in ("jaq", "qq"):
                row = bench.comparison(tool, case.args, info, case, programs, self.root)
                self.assertEqual(row["status"], "verified")
        # Both builds and both kinds of reference get the full window, including warmup.
        self.assertEqual([call.args[1] for call in wait.call_args_list], [120] * (4 * 6))

    def test_archive_and_executable_pins(self):
        package = io.BytesIO()
        with tarfile.open(fileobj=package, mode="w:gz") as files:
            item = tarfile.TarInfo("nested/probe")
            item.size = 3
            files.addfile(item, io.BytesIO(b"cli"))
        data = package.getvalue()
        pin = ("org/probe@tag/blob.tar.gz", bench.queries.digest(data), bench.queries.digest(b"cli"))

        def download(command, check):
            self.assertTrue(check)
            Path(command[command.index("-o") + 1]).write_bytes(data)

        with patch.object(bench.subprocess, "run", side_effect=download):
            for wrong in ((pin[0], "0" * 64, pin[-1]), (*pin[:2], "0" * 64)):
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    bench.acquire(self.root, "probe", wrong)
            target = bench.acquire(self.root, "probe", pin)
        with patch.object(bench.subprocess, "run") as fetch:
            self.assertEqual(bench.acquire(self.root, "probe", pin), target)
            target.chmod(0o600)
            with self.assertRaisesRegex(ValueError, "executable"):
                bench.acquire(self.root, "probe", pin)
            target.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                bench.acquire(self.root, "probe", pin)
            fetch.assert_not_called()

    def test_invalid_references_are_never_timed_as_successes(self):
        info = {"suite": "ai", "case": "context"}
        for effects in ([ValueError("unsupported")], [[1, 2], [3, 4], ValueError("late failure")]):
            with patch.object(bench, "measure", side_effect=effects):
                row = bench.comparison("jq", [], info, self.case, {"jq": self.source}, self.root)
            self.assertEqual(row["status"], "excluded")
            self.assertEqual(row["failed_round"], len(effects) - 1)
            self.assertFalse(row.keys() & {"samples", "ms", "peak_MiB"})
        info.update(suite="public", case="BFCL turns")
        with (patch.object(bench, "measure", side_effect=ValueError("broken")),
              self.assertRaisesRegex(ValueError, "control")):
            bench.comparison("jq", [], info, self.case, {"jq": self.source}, self.root)
        for name in ("SWE messages", "SWE outcomes", "BFCL turns"):
            self.assertEqual(set(bench.native("public", name, "query")), {"duckdb"})

    def exercise(self, measure, write=None):
        programs = dict.fromkeys((*bench.CLI, *bench.PAIR), self.source)
        programs["before"] = Path(sys.executable)
        identities = {key: dict(version="test", binary_sha256=bench.sha(path)) for key, path in programs.items()}

        def fixtures(suite, root, public):
            return {"one": self.case, "two": self.case}

        with (patch.object(bench, "prepare", return_value=(programs, identities)),
              patch.object(bench.public_data, "checked"), patch.object(bench, "MINIMUM", {}),
              patch.object(bench.queries, "SUITES", {"extra": None}),
              patch.object(bench, "native", return_value={}),
              patch.object(bench, "cases_for", side_effect=fixtures),
              patch.object(bench, "measure", side_effect=measure) as calls,
              patch.object(bench, "write_rows", write or bench.write_rows)):
            bench.main(self.cli)
            return calls.call_count

    def test_complete_report_and_no_reuse(self):
        count = self.exercise(lambda *a, **kw: [1.5, 2])
        meta = json.loads((self.out / "manifest.json").read_bytes())
        self.assertEqual(set(meta["suites"]), {"extra", "ai", "large-prompt", "public"})
        self.assertEqual(meta["limits"]["pair_seconds"], 120)
        self.assertEqual(meta["limits"]["comparison_seconds"], 120)
        self.assertEqual(count, 4 * 2 * 7 * 6)
        self.assertEqual(len(meta["reports"]), 8)
        for name, digest in meta["reports"].items():
            bench.verify(self.out / name, digest)
            rows = [json.loads(line) for line in (self.out / name).read_bytes().splitlines()]
            roles = bench.CLI if name.endswith("-references.jsonl") else bench.PAIR
            self.assertCountEqual(((r["case"], r["program"]) for r in rows),
                                  [(case, role) for case in ("one", "two") for role in roles])
            for row in rows:
                self.assertEqual(row["samples"], [[1.5, 2]] * 5)
        with self.assertRaises(FileExistsError):
            bench.main(self.cli)

    def test_failures_and_tampering_publish_nothing(self):
        ok = [1, 2]
        for effects in ([ValueError("warmup")], [ok] * 23 + [ValueError("last sample")],
                        [ok] * 23 + [[True, 1]], [ok] * 23 + [[1, float("nan")]]):
            with self.assertRaises(ValueError):
                self.exercise(effects)
            self.assertFalse(self.out.exists())
        write = bench.write_rows
        for change in (lambda lines: lines[:-1], lambda lines: [lines[1], *lines[1:]],
                       lambda lines: [lines[0].replace(b"{", b'{"case":"unexpected",', 1), *lines[1:]]):
            def corrupt(path, rows):
                digest = write(path, rows)
                if path.name == "extra-references.jsonl":
                    path.write_bytes(b"".join(change(path.read_bytes().splitlines(keepends=True))))
                return digest

            with self.assertRaisesRegex(ValueError, "SHA-256"):
                self.exercise(lambda *a, **kw: ok, corrupt)
            self.assertFalse(self.out.exists())

    def test_reject_invalid_references_before_hashing(self):
        write = bench.write_rows
        for change in (lambda rows: rows.pop(), lambda rows: rows.append(rows[0]),
                       lambda rows: rows[0].update(program="unknown"), lambda rows: rows[0].update(args=["-n"]),
                       lambda rows: rows[0]["samples"].pop(), lambda rows: rows[0].update(ms=0.25),
                       lambda rows: rows[0].update(peak_MiB=True), lambda rows: rows[0].update(kind="native"),
                       lambda rows: rows[0].update(status="excluded", reason="partial", failed_round=0)):
            def alter(path, rows):
                if path.name == "extra-references.jsonl":
                    change(rows)
                return write(path, rows)

            with self.assertRaises(ValueError):
                self.exercise(lambda *a, **kw: [1, 2], alter)
            self.assertFalse(self.out.exists())

    def test_exclusion_requires_a_reason_and_no_samples(self):
        cases = {"one": self.case}
        common = {"one": dict(case="one", suite="ai")}
        with patch.object(bench, "measure", side_effect=ValueError("unsupported")):
            rows = [bench.comparison(tool, args, common[name], self.case, {tool: self.source}, self.root)
                    for name, tool, args in bench.reference_plan("ai", cases)]
        bench.write_rows(self.out, rows)
        self.assertEqual(bench.check_references(self.out, "ai", cases, common), len(bench.CLI))
        for edit in (dict(reason=" "), dict(ms=1), dict(failed_round=True), dict(failed_round=6)):
            self.out.unlink()
            bench.write_rows(self.out, [dict(rows[0], **edit), *rows[1:]])
            with self.assertRaises(ValueError):
                bench.check_references(self.out, "ai", cases, common)

    def test_identical_builds(self):
        binary = Path(sys.executable)
        with self.assertRaisesRegex(ValueError, "must differ"):
            bench.prepare(binary, binary, self.root)


if __name__ == "__main__":
    unittest.main()
