"""No downloads, release archive or installed rjaq needed."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import compare_builds as paired
import paired_cases as fixtures


def sample(program, root, case, disabled):
    legacy = program.name == "old"
    diagnostic = None
    if disabled:
        diagnostic = paired.DISABLED
    elif case.groups:
        spill = legacy or case.groups > 2
        diagnostic = dict(kind="group-stats", file="<stdin>", plan="aggregate", input_rows=case.source["rows"],
                          group_count=case.groups, output_rows=1, limit_bytes=65536, peak_bytes=64000,
                          spill_bytes=8192 if spill else 0, merge_write_bytes=0, encoded_rows=0, payload_buffers=0,
                          peak_group_rows=0, merge_passes=int(spill), peak_merge_bytes=1024 if spill else 0,
                          peak_accumulator_bytes=8, peak_pipeline_bytes=0, peak_output_bytes=max(4096, case.expected["bytes"]),
                          output_bytes=case.expected["bytes"], materialized=False)
    return dict(exit=5 if disabled else 0, output=fixtures.fingerprint([]) if disabled else case.expected,
                diagnostic=diagnostic, wall_ns=1000 if legacy else 1001, peak_kib=2048, blocks_in=0, blocks_out=8)


class PairedChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "pair.json"
        self.args = ["run", "--output", str(self.out), "--repeats", "1"]
        for side, name in zip(paired.SIDES, ("old", "new")):
            p = self.root / name
            p.write_text(f"#!/bin/sh\n# {name}\necho rjaq 0.17.0\n")
            p.chmod(0o700)
            self.args.extend(["--" + side, str(p), f"--{side}-revision", side[0] * 40,
                              f"--{side}-sha256", paired.file_sha(p)])

    def report(self):
        with patch.object(paired, "measure", side_effect=sample), redirect_stdout(io.StringIO()):
            paired.main(self.args)
            paired.main(["read", str(self.out)])
        self.assertNotIn(str(self.root), self.out.read_text())
        self.assertNotIn("xxxx", self.out.read_text())
        return paired.read_json(self.out.read_bytes())

    def test_coverage_and_order(self):
        report = self.report()
        self.assertNotEqual(*[r["sha256"] for r in report["builds"].values()])
        rows = report["cases"]
        self.assertEqual(len({r["case"]["name"] for r in rows}), 25)
        self.assertEqual([s["side"] for s in rows[0]["samples"]], ["before", "after", "after", "before"])
        self.assertEqual(rows[0]["summary"]["regressions"], ["wall_ns"])
        self.assertEqual(rows[0]["summary"]["after_minus_before"]["wall_ns"], 1)
        self.assertIsNone(rows[-3]["summary"]["medians"]["before"]["spill_bytes"])
        self.assertEqual(rows[-3]["summary"]["medians"]["after"]["spill_bytes"], 0)
        self.assertFalse(rows[-3]["summary"]["after_minus_before"])
        self.assertEqual(rows[-1]["summary"]["outcomes"], dict(before="spill_disabled", after="spill_disabled"))
        self.assertEqual(*[r["version"] for r in report["builds"].values()])

    def test_medians_exclude_warmups_and_keep_raw_precision(self):
        case = next(fixtures.cases(False))
        rows = []
        for turn, sides in enumerate((paired.SIDES, paired.SIDES[::-1], paired.SIDES, paired.SIDES[::-1])):
            for side in sides:
                row = sample(Path("new"), None, case, False)
                series = (1, 400, 300, 500) if side == "before" else (999, 600, 301, 401)
                rows.append(dict(row, turn=turn, side=side, wall_ns=series[turn]))
        summary = paired.summary(case, rows, 3, {})
        self.assertEqual(summary["after_minus_before"], dict(wall_ns=1, peak_kib=0))
        self.assertEqual(summary["regressions"], ["wall_ns"])

    def test_full_registry_with_bounded_payloads(self):
        # Exercise the full schedule and large group oracles without writing huge strings.
        def compressed(width, letter=b"x"):
            return [letter * 32]

        self.args.append("--full")
        with patch.object(fixtures, "payload", side_effect=compressed):
            report = self.report()
        names = {row["case"]["name"] for row in report["cases"]}
        self.assertEqual(len(names), 61)
        self.assertTrue({"json-67108864-event", "json-8388608-default", "csv-65536-skip-before-value",
                         "tsv-16777216-skip-after-full", "csv-2097152-skip-after"} <= names)
        self.assertEqual(report["cases"][-1]["case"]["groups"], 30000)
        self.assertEqual([len(x) for x in fixtures.payload(2 * fixtures.BLOCK + 1)], [65536, 65536, 1])

    def test_pins_checked_before_either_probe_and_on_readback(self):
        for side in paired.SIDES:
            args = self.args.copy()
            args[args.index(f"--{side}-sha256") + 1] = "f" * 64
            with patch.object(paired, "version") as probe, redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                paired.main(args)
            probe.assert_not_called()
        self.report()
        for option, size in (("--after-sha256", 64), ("--before-revision", 40)):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                paired.main(["read", str(self.out), option, "e" * size])

    def reject_change(self, side, phase):
        errors = io.StringIO()
        report = self.root / f"{side}-{phase}.json"
        args = self.args.copy()
        args[args.index("--output") + 1] = str(report)
        with redirect_stderr(errors), redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as exc:
            paired.main(args)
        self.assertEqual(exc.exception.code, 2)
        self.assertIn(side, errors.getvalue())
        self.assertIn(phase, errors.getvalue())
        self.assertNotIn(str(self.root), errors.getvalue())
        self.assertFalse(report.exists())

    def test_replaced_during_invocation(self):
        version = paired.version
        for side, name, other in (("before", "old", "new"), ("after", "new", "old")):
            path, replacement = self.root / name, self.root / other
            original = path.read_bytes()
            self.assertEqual(len(original), replacement.stat().st_size)
            self.assertNotEqual(original, replacement.read_bytes())
            for phase in ("version probe", "warm-up", "measurement"):
                with self.subTest(side=side, phase=phase):
                    # Make a rewrite visible even on a coarse filesystem clock.
                    os.utime(path, (1, 1))
                    calls = 0

                    def probe(program, work):
                        if phase != "version probe" or program != path:
                            return version(program, work)
                        path.write_bytes(replacement.read_bytes())
                        try:
                            return version(program, work)  # Same version, different bytes.
                        finally:
                            path.write_bytes(original)

                    def take(program, *args):
                        nonlocal calls
                        calls += 1
                        if program != path or phase != ("warm-up" if calls <= 2 else "measurement"):
                            return sample(program, *args)
                        path.write_bytes(replacement.read_bytes())
                        try:
                            return sample(replacement, *args)
                        finally:
                            path.write_bytes(original)

                    with patch.object(paired, "version", probe), patch.object(paired, "measure", take):
                        self.reject_change(side, phase)
                    self.assertEqual(path.read_bytes(), original)

    def test_rename_between_cases(self):
        for side, name, other in (("before", "old", "new"), ("after", "new", "old")):
            with self.subTest(side=side):
                path, saved = self.root / name, self.root / "saved"
                old = path.stat()

                def replace(full, root):
                    for index, case in enumerate(fixtures.cases(full, root)):
                        if index == 1:
                            path.rename(saved)
                            path.write_bytes((self.root / other).read_bytes())
                            saved.replace(path)
                            restored = path.stat()
                            self.assertEqual(restored.st_ino, old.st_ino)
                            self.assertEqual(restored.st_mtime_ns, old.st_mtime_ns)
                            self.assertNotEqual(restored.st_ctime_ns, old.st_ctime_ns)
                        yield case

                with (patch.object(paired, "cases", replace),
                      patch.object(paired, "measure", side_effect=sample) as take):
                    self.reject_change(side, "warm-up")
                    self.assertEqual(take.call_count, 4)

    def test_hash_while_rebuilding_and_final_digest(self):
        path = self.root / "new"
        original, sha = path.read_bytes(), paired.file_sha
        for phase in ("initial digest", "final digest"):
            with self.subTest(phase=phase):
                os.utime(path, (1, 1))
                reads = 0

                def read(program):
                    nonlocal reads
                    value = sha(program)
                    if program == path:
                        reads += 1
                        if phase == "initial digest":
                            path.write_bytes((self.root / "old").read_bytes())
                            path.write_bytes(original)
                        elif reads == 2:
                            return "0" * 64
                    return value

                with patch.object(paired, "file_sha", read), patch.object(paired, "measure", sample):
                    self.reject_change("after", phase)

    def test_unavailable_probe_omits_private_paths(self):
        (self.root / "old").chmod(0o600)
        self.reject_change("before", "version probe")

    def test_unresolvable_path_omits_private_paths(self):
        program = self.root / "new"
        program.unlink()
        program.symlink_to(program.name)
        self.reject_change("after", "initial digest")

    def test_permanent_change_to_idle_side(self):
        def take(program, *args):
            self.assertEqual(program, self.root / "old")
            (self.root / "new").unlink()
            return sample(program, *args)

        with patch.object(paired, "measure", take):
            self.reject_change("after", "warm-up")

    def test_reverse_builds_keep_historical_failure(self):
        # The old program can be either side even if both have the same version.
        for opt in ("", "-revision", "-sha256"):
            i, j = (self.args.index("--" + side + opt) + 1 for side in paired.SIDES)
            self.args[i], self.args[j] = self.args[j], self.args[i]
        outcome = self.report()["cases"][-3]["summary"]
        self.assertEqual(outcome["outcomes"], dict(before="ok", after="spill_disabled"))
        self.assertEqual(outcome["regressions"], ["exit"])
        self.assertFalse(outcome["after_minus_before"])

    def test_indexed_and_signed_oracles(self):
        missing, default, selected, full, event = list(fixtures.cases(False, self.root))[:5]
        self.assertEqual(default.source, full.source)
        self.assertEqual(selected.source, full.source)
        self.assertEqual(default.args, ["-c", ".messages[0].usage.total_tokens // 0"])
        self.assertIn("--stream", event.args)
        self.assertIn(".[0][-1]", event.args[-1])
        for case, expected in ((missing, b"0\n0\n"), (default, b"314\n"),
                               (event, b"314\n2\n"), (selected, b'"' + b"x" * 8192 + b'"\n'),
                               (full, (self.root / full.source["key"]).read_bytes())):
            paired.result(case, 0, fixtures.fingerprint([expected]), None, False)
        for wrong in (b"2\n314\n", b"314\n", b"314\n2\n99\n"):
            with self.assertRaisesRegex(ValueError, "wrong output"):
                paired.result(event, 0, fixtures.fingerprint([wrong]), None, False)

    def test_row_oracles(self):
        for codec, delimiter in (("csv", b","), ("tsv", b"\t")):
            for first in (True, False):
                cases = list(fixtures.row_cases(self.root, codec, 3, first, True))
                data = (self.root / cases[0].source["key"]).read_bytes()
                raw = b"xxx,7\r\nyyy,9\r\n" if first else b"7,xxx\r\n9,yyy\r\n"
                self.assertEqual(data, raw.replace(b",", delimiter))
                self.assertEqual(cases[0].args, ["--from", codec, "-c", ".[1]" if first else ".[0]"])
                full = b'["xxx",7]\n["yyy",9]\n' if first else b'[7,"xxx"]\n[9,"yyy"]\n'
                expected = [b"7\n9\n", b"2\n2\n", b'"xxx"\n"yyy"\n', full]
                for case, value in zip(cases, expected, strict=True):
                    self.assertEqual(case.source, cases[0].source)
                    paired.result(case, 0, fixtures.fingerprint([value]), None, False)
                    for wrong in (value[::-1], value.splitlines(True)[0]):
                        with self.assertRaisesRegex(ValueError, "wrong output"):
                            paired.result(case, 0, fixtures.fingerprint([wrong]), None, False)

    def test_ordered_counts_and_error_output(self):
        two, deny, many, many_deny = fixtures.grouping(self.root, 3)
        self.assertEqual(two.source, deny.source)
        self.assertEqual(many.source, many_deny.source)
        self.assertEqual(many.expected, fixtures.fingerprint([b"[1,1,1,1,1,1,1,1,1]\n"]))
        self.assertEqual(two.expected, fixtures.fingerprint([b"[3,6]\n"]))
        with self.assertRaisesRegex(ValueError, "wrong output"):
            paired.result(two, 0, fixtures.fingerprint([b"[6,3]\n"]), None, False)
        with self.assertRaisesRegex(ValueError, "wrong output"):
            paired.result(deny, 5, two.expected, paired.DISABLED, True)
        for diagnostic in (None, paired.DISABLED | {"category": "input"}, paired.DISABLED | {"status": 5.0}):
            with self.assertRaisesRegex(ValueError, "wrong spill diagnostic"):
                paired.result(deny, 5, fixtures.fingerprint([]), diagnostic, True)

    def test_reject_corrupt_evidence_even_after_rehash(self):
        good = self.report()
        for mutation in (
            lambda r: r.pop(),
            lambda r: r.__setitem__(1, r[0]),
            lambda r: r[0]["samples"].pop(),
            lambda r: r[1]["samples"].__setitem__(1, r[1]["samples"][0]),
            lambda r: r[0]["samples"][0].update(peak_kib=True),
            lambda r: r[3]["samples"][1].update(wall_ns=0),
            lambda r: r[0]["samples"][0].update(wall_ns=paired.WALL * 10**9 + 1),
            lambda r: r[0]["samples"][0].update(peak_kib=(paired.RSS_GIB << 20) + 1),
            lambda r: r[0]["samples"][1].update(blocks_in=-1),
            lambda r: r[2]["samples"][0].update(side="after"),
            lambda r: r[0]["samples"][0]["output"].update(sha256="0" * 64),
            lambda r: r[0]["summary"].update(regressions=[]),
            lambda r: r[2]["samples"][1].update(diagnostic={}),
            lambda r: r[-2]["samples"][0]["diagnostic"].update(peak_bytes=65537),
            lambda r: r[-2]["samples"][0]["diagnostic"].update(peak_bytes=63999),
            lambda r: r[-2]["samples"][0]["diagnostic"].update(peak_group_rows=1),
            lambda r: r[-2]["samples"][0]["diagnostic"].update(peak_accumulator_bytes=0),
            lambda r: r[-4]["samples"][1]["diagnostic"].update(spill_bytes=-1),
            lambda r: r[-2]["samples"][0]["diagnostic"].update(merge_passes=0),
            lambda r: r[-2]["samples"][0]["diagnostic"].update(group_count=1),
            lambda r: r[-2]["samples"][0]["diagnostic"].update(peak_output_bytes=0),
            lambda r: r[-2]["samples"][0]["diagnostic"].update(merge_write_bytes=12),
            lambda r: r[-2]["samples"][0]["diagnostic"].update(limit_bytes=65536.0),
            lambda r: r[-2]["samples"][0]["diagnostic"].update(output_rows=True),
            lambda r: r[-1]["samples"][0]["diagnostic"].update(code="other"),
            lambda r: r[-1]["samples"][1].update(exit=0),
            lambda r: r[-3]["samples"][0].update(output=r[-4]["case"]["expected"]),
        ):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                data = deepcopy(good)
                mutation(data["cases"])
                del data["digest"]
                paired.validate(dict(data, digest=paired.checksum(data)))

    def test_spill_can_stage_output_in_smaller_chunks(self):
        # The archived high-cardinality run used 59,384 peak output bytes for 60,002 bytes.
        case = next(c for c in fixtures.grouping(None, 10000) if c.name == "many-allow")
        stats = sample(Path("old"), None, case, False)["diagnostic"]
        stats.update(peak_bytes=65536, peak_output_bytes=59384, spill_bytes=2734502, merge_write_bytes=1774500,
                     encoded_rows=30000, payload_buffers=89150, merge_passes=3)
        paired.checked_stats(case, stats)
        for changes in (dict(payload_buffers=29999), dict(payload_buffers=90001), dict(encoded_rows=0),
                        dict(spill_bytes=1774501), dict(peak_output_bytes=0)):
            with self.assertRaises(ValueError):
                paired.checked_stats(case, stats | changes)

    def test_cli_and_cleanup(self):
        self.out.write_bytes(b'{"a":0,"a":1}')
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as err:
            paired.main(["read", str(self.out)])
        self.assertNotEqual(err.exception.code, 0)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            paired.main(self.args)
        self.assertEqual(self.out.read_bytes(), b'{"a":0,"a":1}')
        self.out.unlink()
        with patch.object(tempfile, "tempdir", str(self.root)), \
                patch.object(paired, "wait_bounded", side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            paired.main(self.args)
        self.assertEqual(sorted(f.name for f in self.root.iterdir()), ["new", "old"])

    def test_interrupted_report_and_changed_control(self):
        good = self.report()
        data = self.out.read_bytes()
        for bad in (data[:-10], data.replace(b'"peak_kib": 2048', b'"peak_kib": NaN', 1),
                    data.replace(b'"wall_ns": 1000', b'"wall_ns": 1001', 1)):
            self.out.write_bytes(bad)
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                paired.main(["read", str(self.out)])
        for prefix, value in (("version", "/private/program"), ("revision", "/private/program"),
                              ("sha256", "/private/program"), ("revision", "0" * 40), ("sha256", "0" * 64)):
            changed = deepcopy(good)
            changed["builds"]["after"][prefix] = value
            with self.assertRaisesRegex(ValueError, "identity"):
                paired.validate(changed)

    def test_archived_full_comparisons(self):
        # Verify both historical reports with the same offline reader as new runs.
        root = Path(__file__).resolve().parents[1] / "docs/benchmarks/paired-builds"
        identities = []
        for name in ("prior.json", "stable.json"):
            report = paired.read_json((root / name).read_bytes())
            paired.validate(report)
            self.assertTrue(report["full"])
            self.assertEqual((len(report["cases"]), report["repeats"]), (61, 5))
            identities.append(report["builds"])
        self.assertEqual(identities[0]["after"], identities[1]["after"])
        self.assertNotEqual(identities[0]["before"]["sha256"], identities[1]["before"]["sha256"])

    def test_real_timer_does_not_accept_wrong_stdout(self):
        case = next(fixtures.cases(False, self.root))
        with self.assertRaisesRegex(ValueError, "wrong output"):
            paired.measure(self.root / "old", self.root, case, False)


if __name__ == "__main__":
    unittest.main()
