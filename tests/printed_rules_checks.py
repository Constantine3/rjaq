"""Offline checks for source identity, production evidence and exact Git snapshots."""
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import printed_rules as printed
import semantic_coverage as sc


class PrintedRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.sources = sc.read_checkout(ROOT, sc.INPUTS + printed.INPUTS)
        cls.rules = sc.inventory(cls.data, cls.sources)
        cls.report = printed.review(cls.data, cls.sources, cls.rules)

    def test_counts_by_source(self):
        groups = self.report.sections
        self.assertEqual(printed.counts(groups), dict(lemma=(1, 9), eval=(4, 25), law=(0, 7), update=(0, 14)))
        self.assertEqual(groups[-1]["rows"][-1]["id"], "update.other")
        self.assertEqual(set(self.report.evidence),
                         {"eval.identity", "eval.comma", "eval.pipe", "eval.bind", "lemma.index"})
        self.assertNotIn("eval.bind", self.rules)
        self.assertNotIn("lemma.index", self.rules)
        self.assertEqual(self.report.evidence["lemma.index"]["controls"], ["local.computed/key-as-input"])
        self.assertEqual(self.report.evidence["eval.bind"]["controls"], ["local.binding2/bound-as-input"])
        for flag in ["--check", "--json"]:
            run = subprocess.run([sys.executable, "scripts/semantic_coverage.py", flag],
                                 capture_output=True, text=True, cwd=ROOT, check=True)
            self.assertNotIn("Verified", run.stdout)
            if flag == "--json":
                self.assertEqual(json.loads(run.stdout)["printed_candidates"], self.report.index())
            else:
                self.assertEqual(run.stdout.count("Printed candidates for "), 4)
                self.assertNotIn("%", run.stdout.split("Printed candidates", 1)[1])

    def test_source_identity_and_unsupported_credit(self):
        original = json.loads(self.data[printed.MANIFEST])
        for index in range(4):
            for change in (
                lambda s: s["rows"].pop(),
                lambda s: s["rows"].reverse(),
                lambda s: s.update(source="https://arxiv.org/pdf/2403.20132v1"),
                lambda s: s["rows"][1].update(id=s["rows"][0]["id"]),
                lambda s: s["rows"][0].update(id="silently.renumbered"),
                lambda s: s["rows"][0].update(meaning="different rule"),
                lambda s: s["rows"][0].update(issue=547),
                lambda s: s["rows"][0].update(status="direct", proof="jq.map", premises="any", signals="any"),
                lambda s: s["rows"][0].update(proof="jq.identity"),
            ):
                changed = deepcopy(original)
                change(changed["sections"][index])
                with self.subTest(index=index, row=changed["sections"][index]["rows"][0]), self.assertRaises(ValueError):
                    printed.parse(json.dumps(changed))
        for change in [
            lambda s: s[0]["rows"][7].update(proof="bindAs"),
            lambda s: s[1]["rows"][1].update(proof="jq.comma"),
            lambda s: s[1]["rows"][11].pop("premises"),
            lambda s: s[1]["rows"][12].update(signals=""),
            lambda s: s[1]["rows"][15].update(status="direct", proof="jq.catch"),
            lambda s: s[3]["rows"][8].pop("limit"),
            lambda s: s.reverse(),
        ]:
            changed = deepcopy(original)
            change(changed["sections"])
            with self.assertRaises(ValueError):
                printed.parse(json.dumps(changed))
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            printed.parse(self.data[printed.MANIFEST].replace(b'"schema":', b'"schema": 1, "schema":'))

    def test_documents_and_partial_proofs(self):
        for page in printed.PAGES:
            data = {**self.data, page: self.data[page].replace(b"4/25", b"5/25")}
            with self.assertRaisesRegex(ValueError, "stale printed counts"):
                printed.review(data, self.sources, self.rules)
        for key in ("jq.identity", "jq.comma", "jq.pipe"):
            rules = deepcopy(self.rules)
            rules[key].full = False
            with self.assertRaisesRegex(ValueError, "requires a complete"):
                printed.review(self.data, self.sources, rules)
        old = deepcopy(self.report)
        self.assertEqual(printed.compare(None, None), [])
        self.assertEqual(len(printed.compare(None, old)), 4)
        with self.assertRaisesRegex(ValueError, "removed"):
            printed.compare(old, None)
        for edit in [
            lambda r: r.sections[1]["rows"][14].update(signals="always continue"),
            lambda r: r.sections[1]["rows"][15].update(status="open"),
            lambda r: r.sections[0]["rows"][7].update(status="open"),
            lambda r: r.evidence["lemma.index"].update(model="bindAs"),
            lambda r: r.evidence["lemma.index"]["tests"].pop(),
            lambda r: r.evidence["eval.bind"].update(clause="other"),
            lambda r: r.evidence["eval.bind"]["controls"].clear(),
            lambda r: r.evidence["eval.bind"]["tests"].pop(),
            lambda r: setattr(r, "examples", r.examples[1:]),
        ]:
            changed = deepcopy(old)
            edit(changed)
            with self.assertRaises(ValueError):
                printed.compare(old, changed)

    def test_live_paths_and_evidence(self):
        for file, before, after in [
            ("src/eval.rt", "((context, input), value)", "((context, value), value)"),
            ("src/eval.rt", "((context, input), v)) result next.new", "((context, v), v)) result next.new"),
            ("src/eval.rt", "eval(filter, original, ctx, emit)", "eval(filter, value, ctx, emit)"),
            ("src/eval.rt", "assert_eq!(outputs, vec![10, 1, 10, 2, 1])", "assert!(!outputs.is_empty())"),
            ("src/eval/product.rt", "bind_step((pat, env, body.as_ref()), input, item,", "other(input, item,"),
            ("src/eval.rt", "bind_in(pat, v, Some(env), env, body)", "bind_in(pat, v, None, env, body)"),
            ("src/eval/product.rt", "if matches!(pattern, Pattern::Choices(..)) =>",
             "if matches!(pattern, Pattern::Var(_)) =>"),
            ("src/eval/product.rt", "if matches!(pattern, Pattern::Parts(_)) =>",
             "if matches!(pattern, Pattern::Var(_)) =>"),
            ("src/eval/paths.rt", "pipe_step(input, item, next)", "other(input, item, next)"),
            ("src/eval/paths.rt", "Ok (input, k)) result", "Ok (k, k)) result"),
            ("src/eval/paths.rt", "index_step(input, key_result(item)?", "index_step(input, item"),
            ("src/eval/paths.rt", "vec![10, 0, -17, 31, -5, 20]", "vec![10, 0, -17]"),
            ("src/eval.rt", "paths::select(original, index, false, emit)", "paths::select(index, index, false, emit)"),
            ("src/eval/product.rt", "paths::select(original, index, false, out)", "emit(Ok(index))"),
            ("src/eval.rt", "Some(v) => emit(v),", "Some(v) => emit(input),"),
            (sc.MODEL, "pipe (keys env input) (access input)", "keys env input"),
            (sc.MODEL, "under (key ∷ env) selected ≡ after env selected", "key ≡ key"),
            (sc.BRIDGE, "route-pipe g.F-FnMut.post it.args.input", "other it.args.input"),
            (sc.BRIDGE, "index-agrees :", "missing :"),
            (sc.BRIDGE, "index-prefix :", "missing :"),
            (sc.BRIDGE, "index-ordered :", "missing :"),
            (sc.BRIDGE, "index-scope :", "missing :"),
            (sc.REPLAY, "10\\n21\\n", "17\\n27\\n"),
            (sc.REPLAY, "(0,1) as $x | [$x]", "[(0,1)]"),
            (sc.MUTATIONS, "key-as-input", "other"),
            (sc.MUTATIONS, "eval-paths-index_step", "eval-paths-key_result"),
            (sc.MODEL, "g (x ∷ env) input)", "g (x ∷ env) x)"),
            (sc.BRIDGE, "Run consume (bindAs (λ _ _. Request", "Run consume (other (λ _ _. Request"),
            (sc.BRIDGE, "run-bind = run-pipe", "run-bind = other"),
            (sc.BRIDGE, "run-bind-eval :", "missing-eval :"),
            (sc.BRIDGE, "bind-continues :", "missing-trace :"),
            (sc.REPLAY, "(1,2) as $x | [.,$x]", "(1,2) as $x | [$x,$x]"),
            (sc.MUTATIONS, "bound-as-input", "other"),
            (sc.MUTATIONS, "eval-bind_step", "eval-local_lookup"),
            (sc.MUTATIONS, '"returns-clause-comma"', '"returns-clause-identity"'),
            (sc.MUTATIONS, '"dropped-signal"', '"dropped-result"'),
        ]:
            with self.subTest(file=file, before=before):
                data, sources = self.data.copy(), self.sources.copy()
                changed = data if file in data else sources
                self.assertIn(before.encode(), changed[file])
                changed[file] = changed[file].replace(before.encode(), after.encode())
                with self.assertRaises(ValueError):
                    printed.review(data, sources, self.rules)

    def test_core_requires_each_observation(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        program = root / "bazel-bin/rjaq"
        program.parent.mkdir()
        for name in (program, program.with_name("rjaq_test_harness")):
            name.write_bytes(b"fixture")
            name.with_suffix(".verdict").write_bytes(b"fixture")
        tests = [r.binding["test"] for r in self.rules.values() if r.binding]
        tests.extend(printed.BIND_TESTS + printed.INDEX_TESTS)
        listing = program.with_name("rjaq.tests.test-list")
        listing.write_text("".join(f"0000000000000001 rjaq::{t}\n" for t in tests))
        log = root / "bazel-testlogs/rjaq_test/test.log"
        log.parent.mkdir(parents=True)
        passed = "".join(f"ok rjaq::{t}\n" for t in tests)
        cases = [k for k, r in self.rules.items() if r.examples] + ["eval.bind", "lemma.index"]
        labels = [f"{k}/{c}" for k, r in self.rules.items() if r.binding for c in sc.CONTROLS[k]]
        labels.extend(sc.LOCAL_CONTROLS)
        for fail in ["", "verdict", "trace", "index trace", "replay", "control", "index control",
                     "partial", "changed", "harness"]:
            def run(argv, **kwargs):
                if argv[1] == root / sc.REPLAY:
                    self.assertEqual(argv[3:], cases)
                    ran = cases[:-1] if fail == "replay" else cases
                    output = ("Semantic replay passed: " + ", ".join(ran) + "\n").encode()
                else:
                    self.assertEqual(argv[1], root / sc.MUTATIONS)
                    if fail == "changed":
                        program.write_bytes(b"other")
                    if fail == "harness":
                        program.with_name("rjaq_test_harness").write_bytes(b"other")
                    missing = {"control": printed.BIND_CONTROL, "index control": printed.INDEX_CONTROL,
                               "partial": "jq.update/shifted-deletion"}.get(fail)
                    output = "\n".join(k for k in labels if k != missing)
                return subprocess.CompletedProcess(argv, 0, stdout=output)
            program.write_bytes(b"wrong" if fail == "verdict" else b"fixture")
            skip = {"trace": printed.BIND_TESTS[-1], "index trace": printed.INDEX_TESTS[0]}.get(fail)
            log.write_text(passed.replace(skip, "other") if skip else passed)
            out = StringIO()
            with (self.subTest(failure=fail), patch.object(sc, "ROOT", root),
                  patch.object(printed, "checkout", return_value=(self.rules, self.report)),
                  patch.object(sys, "argv", ["semantic_coverage.py", "--core", str(program)]),
                  patch.object(sc.subprocess, "run", side_effect=run),
                  redirect_stdout(out), redirect_stderr(StringIO())):
                if fail:
                    with self.assertRaises(SystemExit):
                        sc.main()
                    self.assertNotIn("Verified", out.getvalue())
                else:
                    sc.main()
                    self.assertEqual(out.getvalue().count("Verified printed correspondences for "), 4)

    def test_committed_pr_queue_and_main_trees(self):
        from retention_checks import History

        history = History()
        history.setUp()
        self.addCleanup(history.doCleanups)

        def tree(files):
            history.git("read-tree", history.base)
            blobs = (f"100644 {history.blob(raw)}\t{name}\n" for name, raw in files.items())
            history.git("update-index", "--index-info", data="".join(blobs).encode())
            return history.git("write-tree")

        current = {**self.data, **self.sources}
        old = current.copy()
        old.pop(printed.MANIFEST)
        old.pop(printed.CHECKER)
        cases, rest = old[sc.REPLAY].split(b"# Direct printed correspondences")
        old[sc.REPLAY] = cases + b"def run(" + rest.split(b"def run(", 1)[1]
        old[sc.REPLAY] = old[sc.REPLAY].replace(b"PRINTED_CASES[rule] if rule in PRINTED_CASES else ", b"")
        old[sc.REPLAY] = old[sc.REPLAY].replace(b"[*CASES, *PRINTED_CASES]", b"list(CASES)")
        without = tree(old)
        full = tree(current)
        history.base = history.commit(without, "initial inventory")
        tip = history.commit(full, "printed rows", history.base)
        merge = history.commit(full, "test merge", history.base, tip)
        log = history.event(history.base, tip, merge, depth=2).stdout
        self.assertIn("Printed candidates for Lemma 3.2: untracked -> 1/9.", log)
        self.assertIn("Printed candidates for Table 5: untracked -> 4/25.", log)
        self.assertNotIn("Verified printed", log)
        # Compare the real merge, even when its head is good. The old base
        # alone cannot detect a later member removing the entire register.
        missing = history.commit(without, "removed", tip)
        batch = history.batch({661: tip, 663: missing})
        failure = history.event(**batch, depth=2, fails=True)
        self.assertIn("queue member #661 semantic", failure.stderr)
        self.assertIn("removed scripts/printed-rules.json", failure.stderr)
        lost = history.commit(without, "lost in test merge", tip, merge)
        failed = history.event(tip, merge, lost, fails=True)
        self.assertIn("PR semantic", failed.stderr)
        self.assertIn("removed scripts/printed-rules.json", failed.stderr)

        def push(base, after, fail):
            path = Path(history.env["GITHUB_EVENT_PATH"])
            path.write_text(json.dumps({"before": base, "after": after}))
            history.git("update-ref", "HEAD", after)
            summary = history.root / "summary"
            env = dict(history.env, GITHUB_EVENT_NAME="push", GITHUB_SHA=after, GITHUB_STEP_SUMMARY=str(summary))
            result = subprocess.run([sys.executable, "-B", ROOT / "scripts/contract_delta.py", "--ci"],
                                    cwd=history.repo, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, int(fail), result)
            return result.stderr if fail else summary.read_text()

        self.assertIn("Printed candidates for Table 7: untracked -> 0/14.", push(history.base, tip, False))
        self.assertIn("removed scripts/printed-rules.json", push(tip, missing, True))


if __name__ == "__main__":
    unittest.main()
