"""Offline regressions for the evidence index, manuscript pair and PDF release boundary."""
from contextlib import nullcontext
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as xml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import paper
import paper_pdf as pdf


class Evidence(unittest.TestCase):
    def test_opening_example_is_replayed_on_the_verified_cli(self):
        cases = paper.semantics.cases(paper.regular(paper.semantics.REPLAY))["jq.pipe"]
        for example in [('empty | error("unreachable")', b'0\n', b''),
                        ('(7, error("left"), 8) | empty', b'0\n', b'', "-c", 5, b'Error: "left"\n')]:
            self.assertIn(example, cases)
            for path in paper.PAIRS:
                self.assertIn(f"printf '0\\n' | rjaq -c '{example[0]}'", paper.regular(path).decode().splitlines())

    def test_historical_jq_comparison(self):
        studies = paper.jq_results()
        study = studies["model"]
        self.assertEqual((study["cases"], study["exact"]), (163, 111))
        self.assertEqual((len(study["stdout_or_exit"]), len(study["stderr_only"])), (28, 24))
        self.assertEqual(set(study["stdout_or_exit"]) - set(study["also_match_jaq"]), {"jq.catch/16"})
        self.assertEqual(len(studies["queue"]["issues"]), 14)
        self.assertEqual(studies["queue"]["stdout_or_exit"], studies["queue"]["also_match_jaq"])
        for group, exact, changed, messages in (("probe", 15, 8, 6), ("queue", 41, 16, 6),
                                                ("record", 4, 10, 14), ("effect", 3, 21, 4)):
            rows = studies[group]
            self.assertEqual((rows["exact"], len(rows["stdout_or_exit"]), len(rows["stderr_only"])),
                             (exact, changed, messages))

    def test_complete_worker_slice(self):
        study = paper.workers()
        for zh in (True, False):
            table, chart = paper.worker_view(study, zh)
            self.assertIn("52.01 → 35.34", table)
            self.assertIn("22.57 → 32.40", table)
            self.assertIn("2692 → 4056", table)
            self.assertEqual(len(xml.fromstring(chart).findall(".//{*}circle")), 5 * 5 * 3)

    def test_stale_or_missing_generated_material(self):
        original = paper.regular
        evidence = paper.rules()
        study = paper.workers()
        with patch.object(paper, "rules", return_value=evidence), patch.object(paper, "workers", return_value=study):
            snapshot = paper.outputs(None)
            self.assertIsNone(json.loads(snapshot[paper.INDEX])["stable_latency"])
            self.assertEqual(snapshot, paper.outputs({"channel": "candidate"}))

            def read(path):
                return altered[str(path)].encode() if str(path) in altered else original(path)

            with patch.object(paper, "regular", side_effect=read):
                altered = snapshot.copy()
                paper.update(None)
                for path in snapshot:
                    altered = snapshot.copy()
                    old = altered[path]
                    altered[path] = (old.replace("52.01", "25.01") if path.endswith(".md") else old + " ")
                    with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Stale"):
                        paper.update(None)
                for path in paper.PAIRS:
                    for change, diagnostic in (("<!-- paper:proof -->", "complete paper block"),
                                               ("`jq.pipe`", "Discuss the production scope")):
                        altered = snapshot.copy()
                        altered[path] = altered[path].replace(change, "")
                        with self.subTest(path=path, change=change), self.assertRaisesRegex(ValueError, diagnostic):
                            paper.outputs(None)
                altered = snapshot.copy()
                altered[paper.PAIRS[1]] = altered[paper.PAIRS[1]].replace("$g$", "$G$")
                with self.assertRaisesRegex(ValueError, "Match inline math"):
                    paper.outputs(None)
                for path in (paper.semantics.MODEL, paper.printed_rules.MANIFEST, paper.printed_rules.CHECKER,
                             "tests/jq/audit.json", "tests/jq/cases.jsonl", "tests/jq/gaps.jsonl", "tests/jq/modules.json",
                             "tests/jq_source.py", "tests/jq_compatibility.py",
                             "src/eval.rt", "src/eval/product.rt",
                             "src/eval/update.rt", "src/eval/paths.rt", "src/builtins.rt",
                             "src/json.rt", "src/json/event_plan.rt", "src/ops.rt",
                             "src/eval/fold/tests.rt",
                             "src/validate.rt", "src/tests.rt",
                             "BUILD.bazel", "tests/agent_cli.py", "tests/flags.py"):
                    altered = snapshot.copy()
                    # Keep JSON Lines parseable so the digest comparison is exercised.
                    altered[path] = " " + original(path).decode() if path.endswith(".jsonl") else original(path).decode() + "\n"
                    with self.assertRaisesRegex(ValueError, "Stale paper/claims.json"):
                        paper.update(None)

    def test_stable_refresh_and_retirement(self):
        samples = {"first": list(range(1, 101)), "full": list(range(101, 201))}
        run = dict(date="2026-12-31", directory="test", samples=dict(rjaq=samples))
        with patch.object(paper.benchmark_latency, "load_latency", return_value=run):
            stable = paper.latency({"channel": "stable"})
            samples["first"][-6] = 94.5
            changed = paper.latency({"channel": "stable"})
            candidate = paper.latency({"channel": "candidate"})
            for zh in (True, False):
                self.assertIn("50.500/95.000", paper.stable_text(stable, zh))
                self.assertIn("50.500/94.500", paper.stable_text(changed, zh))
                self.assertNotIn("50.500", paper.stable_text(candidate, zh))
                self.assertNotIn("50.500", paper.stable_text(None, zh))

    def test_partial_rules_cannot_enter_the_table(self):
        rules, printed = paper.printed_rules.checkout(ROOT)
        rules["jq.pipe"].full = False
        with patch.object(paper.printed_rules, "checkout", return_value=(rules, printed)):
            proof, _ = paper.rules()
        self.assertIn("jq.pipe", proof["partial"])
        self.assertNotIn("jq.pipe", proof["bindings"])
        for zh in (True, False):
            self.assertNotIn("jq.pipe", paper.proof_table(proof, zh))

    def test_inline_math_keeps_github_delimiters_and_ignores_examples(self):
        text = "流，函数 $g$ 把值映射到流。`$x`\n\n```text\nbreak $out\n```\n"
        self.assertEqual(paper.inline_math("paper", text), [["g"]])
        for bad in ("流，$g$ 把值映射到流。", "函数 $g", "函数 $ g$。"):
            with self.assertRaisesRegex(ValueError, "separate inline math"):
                paper.inline_math("paper", bad)

    def test_numbered_equations_and_references(self):
        for path in paper.PAIRS:
            text = paper.regular(path).decode()
            self.assertGreaterEqual(paper.equation_count(text), 3)
            for tag in ("", r"\tag{1}"):
                with self.assertRaisesRegex(ValueError, "numbered math"):
                    paper.equation_count(text.replace(r"\tag{2}", tag))
            with self.assertRaisesRegex(ValueError, "numbered citations"):
                paper.references(text.replace("[[1]]", "[[2]]"))
            with self.assertRaisesRegex(ValueError, "numbered citations"):
                paper.references(text.replace("2403.20132v2", "2403.20132v1"))


class Preprint(unittest.TestCase):
    @staticmethod
    def blocks(zh):
        def paragraph(label, body):
            words = []
            for word in label.split():
                words.extend([{"t": "Str", "c": word}, {"t": "Space"}])
            return {"t": "Para", "c": [{"t": "Strong", "c": words[:-1]}, {"t": "Space"},
                                       {"t": "Str", "c": body}]}

        return [
            paragraph("摘要" if zh else "Abstract.", "summary"),
            paragraph("关键词" if zh else "Keywords.", "jq"),
            {"t": "Header"},
            paragraph("表 1" if zh else "Table 1.", "proofs"), {"t": "Table", "c": [[], None]},
            {"t": "Figure", "c": [[], None, "alt text"]},
            paragraph("图 1" if zh else "Figure 1.", "ratios"),
            paragraph("表 2" if zh else "Table 2.", "samples"), {"t": "Table", "c": [[], None]},
            {"t": "Header"}, {"t": "OrderedList"},
        ]

    def test_captions_stay_with_their_objects(self):
        for zh in (False, True):
            converted = pdf.preprint(self.blocks(zh), zh)
            objects = [b["c"] for b in converted if b["t"] in ("Table", "Figure")]
            self.assertEqual([obj[1][1][0]["c"][0]["c"] for obj in objects], ["proofs", "ratios", "samples"])
            self.assertEqual(objects[1][2], "alt text")
            for missing in (0, 1, 3, 5, 6, 7, 10):
                blocks = self.blocks(zh)
                del blocks[missing]
                with self.subTest(zh=zh, missing=missing), self.assertRaises(ValueError):
                    pdf.preprint(blocks, zh)
            blocks = self.blocks(zh)
            blocks[3], blocks[7] = blocks[7], blocks[3]
            with self.assertRaisesRegex(ValueError, "paragraph"):
                pdf.preprint(blocks, zh)

    def test_release_links_do_not_follow_main(self):
        text = paper.regular(paper.PAIRS[0]).decode()
        blocks = self.blocks(False)
        for link in ("../proofs/Lib.antt", "#conclusion", pdf.REPOSITORY_BLOB + "main/src/eval.rt"):
            blocks.insert(3, {"t": "Link", "c": [[], [], [link, ""]]})
        base = pdf.REPOSITORY_BLOB + "v1.2.3/paper/paper.md"
        with patch.object(subprocess, "check_output", side_effect=[json.dumps({"blocks": blocks}), b"paper"]) as run:
            pdf.convert("pandoc", text, base)
        source = run.call_args.kwargs["input"].decode()
        for path in ("proofs/Lib.antt", "paper/paper.md#conclusion", "src/eval.rt"):
            self.assertIn("blob/v1.2.3/" + path, source)
        self.assertNotIn("blob/main/", source)
        for call in run.call_args_list:
            self.assertIn("--sandbox", call.args[0])
            self.assertIn("--fail-if-warnings", call.args[0])


class Papers(unittest.TestCase):
    def setUp(self):
        self.stage = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(subprocess, "Popen", side_effect=AssertionError("unexpected command")))
        self.enterContext(patch.object(pdf, "tools", return_value=nullcontext(None)))
        self.enterContext(patch.object(pdf, "load_comparison"))
        self.enterContext(patch.object(paper, "update"))

    def test_latest_dated_study_sets_the_pdf_epoch(self):
        evidence = {"schema": 1, "worker_experiment": {"date": "1970-01-02"},
                    "stable_latency": None, "sha256": {}, "comparison": {"date": "1970-01-03"}}
        self.assertEqual(pdf.measurement_epoch(evidence), 172800)
        evidence["stable_latency"] = {"date": "1970-01-04"}
        self.assertEqual(pdf.measurement_epoch(evidence), 259200)
        evidence["comparison"] = {"date": "invalid"}
        with self.assertRaises(ValueError):
            pdf.measurement_epoch(evidence)

    def test_pinned_cache(self):
        url = "https://example.invalid/typst"
        target = self.stage / "typst"
        digest = paper.sha(b"reviewed")
        with self.assertRaisesRegex(ValueError, "Missing"):
            pdf.fetch(self.stage, url, digest, True)
        target.write_bytes(b"reviewed")
        self.assertEqual(pdf.fetch(self.stage, url, digest, True), target)
        target.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "cached digest"):
            pdf.fetch(self.stage, url, digest, False)

    def test_fresh_pair_and_independent_rebuild(self):
        tag, tree = "v1.2.3", "a" * 40

        def render(kit, source, zh, tag, tree):
            return f"%PDF-1.7\n{source} {zh} {tag} {tree}\n%%EOF".encode()

        with patch.object(pdf, "render", side_effect=render) as renderer:
            hashes = pdf.build(self.stage, tag, tree)
            self.assertEqual(renderer.call_count, 4)
            self.assertEqual(set(hashes), set(pdf.NAMES))
            self.assertEqual(pdf.build(self.stage, tag, tree, check=True), hashes)
            for wrong in (("v1.2.4", tree), (tag, "b" * 40)):
                with self.assertRaisesRegex(ValueError, "differs"):
                    pdf.build(self.stage, *wrong, check=True)
            en, zh = (self.stage / name for name in pdf.NAMES)
            zh.write_bytes(en.read_bytes())
            with self.assertRaisesRegex(ValueError, "differs"):
                pdf.build(self.stage, tag, tree, check=True)
            zh.unlink()
            for linked in (False, True):
                if linked:
                    zh.symlink_to(en)
                with self.assertRaisesRegex(ValueError, "regular file"):
                    pdf.build(self.stage, tag, tree, check=True)

    def test_invalid_second_destination_preserves_existing_pair(self):
        en, zh = (self.stage / name for name in pdf.NAMES)
        en.write_bytes(b"old")
        zh.symlink_to(en)
        with patch.object(pdf, "render", side_effect=[b"en", b"en", b"zh", b"zh"]):
            with self.assertRaisesRegex(ValueError, "regular paper output"):
                pdf.build(self.stage)
        self.assertEqual(en.read_bytes(), b"old")
        self.assertTrue(zh.is_symlink())

    def test_no_partial_pair_or_mixed_versions(self):
        for outputs, why in (([b"en", b"en", b"zh", b"other"], "differs"), ([b"same"] * 4, "distinct")):
            with patch.object(pdf, "render", side_effect=outputs), self.assertRaisesRegex(ValueError, why):
                pdf.build(self.stage)
            self.assertFalse(list(self.stage.iterdir()))


if __name__ == "__main__":
    unittest.main()
