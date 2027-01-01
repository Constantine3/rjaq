"""Offline checks for the release workflow. No builds, downloads or package installs."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import release_ci as ci

SHA, BASE, HEAD = "a" * 40, "b" * 40, "c" * 40
TAG, OLD = "v0.18.0", "v0.17.0"
DIGEST, PRIOR = "d" * 64, "e" * 64
REF = "refs/heads/release/0.18.0"


def spec_changes():
    """Compare a specification edit, addition and rename against the same release base."""
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(PATH=os.environ["PATH"], HOME=tmp, TMPDIR=tmp, GIT_CONFIG_NOSYSTEM="1")

        def git(*args):
            return subprocess.check_output(["git", "-C", tmp, *args], env=env, text=True).rstrip("\n")

        git("init", "--quiet", "--object-format=sha1")
        formula = Path(tmp, "Formula/rjaq.rb")
        formula.parent.mkdir()
        formula.write_text('  version "0.18.0"\n')
        spec = Path(tmp, "specs/Lib.antt")
        spec.parent.mkdir()
        spec.write_text("original\n")
        git("add", ".")
        base = git("write-tree")
        spec.write_text("edited\n")
        git("add", ".")
        yield git, base, git("write-tree")
        spec.write_text("original\n")
        extra = spec.with_name("Extra.antt")
        extra.write_text("added\n")
        git("add", ".")
        yield git, base, git("write-tree")
        extra.unlink()
        spec.rename(Path(tmp, "moved.antt"))
        git("add", "-A")
        yield git, base, git("write-tree")


class Events(unittest.TestCase):
    def setUp(self):
        self.push = dict(after=SHA, ref=REF, deleted=False, forced=False, created=True, before="0" * 40)
        self.pr = dict(number=42, pull_request=dict(base=dict(sha=BASE, ref="release/0.18.0"),
                                                    head=dict(sha=HEAD)))

    @patch.object(ci, "git", return_value=SHA)
    def test_branch_and_replay(self, git):
        self.assertEqual(ci.target("push", REF, SHA, self.push, ""), (TAG, False, SHA))
        self.assertEqual(ci.target("workflow_dispatch", REF, SHA, {}, ""), (TAG, False, SHA))
        replay = ci.target("workflow_dispatch", "refs/heads/main", SHA, {}, OLD)
        self.assertEqual(replay, (OLD, True, SHA))
        for ref, tag in [(REF, TAG), ("refs/tags/" + OLD, OLD), ("refs/heads/main", ""),
                         ("refs/heads/main", "v0.16.0"), ("refs/heads/main", "v0.17.0\n"),
                         ("refs/heads/main", "--help"), (REF + "-rc1", ""), (REF + "/more", ""),
                         ("refs/heads/release/01.0.0", ""), ("refs/heads/other", "")]:
            with self.subTest(ref=ref, tag=tag), self.assertRaises(ValueError):
                ci.target("workflow_dispatch", ref, SHA, {}, tag)
        update = dict(self.push, created=False, before=BASE)
        self.assertEqual(ci.target("push", REF, SHA, update, ""), (TAG, False, BASE))
        git.assert_any_call("merge-base", "--is-ancestor", BASE, SHA)
        for change in [dict(deleted=True), dict(forced=True), dict(before=BASE), dict(after=HEAD), dict(ref="refs/heads/main")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                ci.target("push", REF, SHA, dict(self.push, **change), "")
        with self.assertRaises(ValueError):
            ci.target("push", REF, HEAD, self.push, "")

    @patch.object(ci, "git")
    def test_merge(self, git):
        merge = "refs/pull/42/merge"
        parents = f"{BASE} {HEAD}"
        git.side_effect = [SHA, parents, "tree", "tree"]
        self.assertEqual(ci.target("pull_request", merge, SHA, self.pr, ""), (TAG, False, BASE))
        git.assert_any_call("merge-tree", "--write-tree", BASE, HEAD)
        for ref, answers in [(merge, [HEAD]), ("refs/pull/42/head", [SHA]),
                             (merge, [SHA, HEAD]), (merge, [SHA, f"{HEAD} {BASE}"]),
                             (merge, [SHA, parents, "tree", "other"])]:
            git.side_effect = answers
            with self.subTest(ref=ref, answers=answers), self.assertRaises(ValueError):
                ci.target("pull_request", ref, SHA, self.pr, "")

    def test_frozen_spec_changes(self):
        for git, base, candidate in spec_changes():
            # Only the fork point is synthetic. Git evaluates the actual pathspecs.
            def command(*args):
                return base if args[0] == "merge-base" else git(*args)

            with self.subTest(candidate=candidate), patch.object(ci, "git", command):
                with self.assertRaisesRegex(ValueError, r"release checks changed .*\nspecs/"):
                    ci.freeze(base, candidate, TAG)

    @patch.object(ci, "git")
    def test_freeze(self, git):
        recipe = '  version "0.17.0"\n  test do\n  end'
        git.side_effect = [BASE, BASE, "", "", recipe, recipe.replace("0.17.0", "0.18.0")]
        ci.freeze(BASE, SHA, TAG)
        git.assert_any_call("merge-base", "--all", ci.MAIN, BASE)
        git.assert_any_call("merge-base", "--all", ci.MAIN, SHA)
        git.assert_any_call("diff", "--no-renames", "--name-only", BASE, SHA, "--", *ci.FROZEN)
        for answers in [[BASE + "\n" + HEAD], [BASE, HEAD], [BASE, BASE, "scripts/release.py"],
                        [BASE, BASE, "examples/ai/trace-latest.jq"], [BASE, BASE, "", TAG],
                        [BASE, BASE, "", "", recipe, recipe.replace("test do", "def install")]]:
            git.side_effect = answers
            with self.subTest(answers=answers), self.assertRaises(ValueError):
                ci.freeze(BASE, SHA, TAG)


class Evidence(unittest.TestCase):
    @patch.object(ci, "measure")
    @patch.object(ci, "run")
    @patch.object(Path, "samefile", return_value=True)
    def test_required_actions(self, samefile, run, measure):
        template, binary = Path("brew-template"), Path("previous")
        release = Mock()
        release.previous_asset.return_value = binary
        for historical, tag, previous in [(False, TAG, OLD), (True, OLD, "v0.16.0")]:
            run.reset_mock()
            measure.reset_mock()
            ci.rehearse(release, template, tag, historical, previous, dict(sha256=PRIOR))
            release.executable.assert_called_with(binary, previous, PRIOR)
            prefix = (sys.executable, "scripts/release.py")
            args = (tag, "--previous-binary", binary)
            steps = [call(*prefix, "verify", *args), call(*prefix, "dry-run", *args, "--brew-template", template)]
            if historical:
                steps.append(call(*prefix, "check", tag))
            self.assertEqual(run.call_args_list, steps)
            measure.assert_called_once_with(release, tag, binary, dict(sha256=PRIOR))
        run.reset_mock()
        measure.reset_mock()
        run.side_effect = OSError("verification failed")
        with self.assertRaises(OSError):
            ci.rehearse(release, template, TAG, False, OLD, dict(sha256=PRIOR))
        self.assertEqual(run.call_count, 1)
        measure.assert_not_called()

    @patch.object(ci, "run")
    @patch.object(ci.subprocess, "run")
    @patch.object(ci.os, "getuid", return_value=1001)
    @patch.object(ci.os, "getgid", return_value=1002)
    @patch.object(Path, "samefile")
    def test_historical_shell(self, samefile, gid, uid, process, run):
        command = (sys.executable, "scripts/release.py", "verify", OLD, "--previous-binary", Path("a b"))
        samefile.return_value = True
        ci.historical_verify(command)
        run.assert_called_once_with(*command)
        process.assert_not_called()

        env = dict(GITHUB_ACTIONS="true", GITHUB_EVENT_NAME="workflow_dispatch",
                   GITHUB_REF="refs/heads/main", HOME="/example", PATH="/bin", TMPDIR="/a b",
                   GH_TOKEN="private", UNRELATED="unrelated")
        samefile.side_effect = lambda other: other == "/usr/bin/dash"
        for change in [dict(GITHUB_ACTIONS="false"), dict(GITHUB_EVENT_NAME="pull_request"),
                       dict(GITHUB_REF=REF)]:
            with patch.dict(ci.os.environ, dict(env, **change), clear=True), self.assertRaises(ValueError):
                ci.historical_verify(command)
        process.assert_not_called()
        with patch.dict(ci.os.environ, env, clear=True):
            ci.historical_verify(command)
        args, = process.call_args.args
        self.assertEqual(args[:8], ["/usr/bin/sudo", "-n", "/usr/bin/unshare", "--mount",
                                   "--propagation", "private", "/usr/bin/dash", "-ec"])
        self.assertIn("mount --bind /usr/bin/bash /usr/bin/dash", args[8])
        self.assertIn("exec /usr/bin/setpriv", args[8])
        self.assertEqual(args[9:], ["release-shell", "1001", "1002", "/usr/bin/env", "-i",
                                   "HOME=/example", "PATH=/bin", "TMPDIR=/a b", *command])
        self.assertEqual(process.call_args.kwargs, {"check": True})

    @patch.object(ci, "measure")
    @patch.object(ci, "run")
    @patch.object(ci, "historical_verify", side_effect=OSError("shell setup failed"))
    def test_no_fallback_after_historical_shell_failure(self, verify, run, measure):
        release = Mock()
        with self.assertRaisesRegex(OSError, "shell setup failed"):
            ci.rehearse(release, Path("brew"), OLD, True, "v0.16.0", dict(sha256=PRIOR))
        verify.assert_called_once()
        run.assert_not_called()
        measure.assert_not_called()

    def test_matrix_binding(self):
        from release_bench import CLI, MINIMUM, PINS

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake = SimpleNamespace(sha=lambda path: hashlib.sha256(path.read_bytes()).hexdigest())
            driver = Path(__file__)
            manifest = root / "manifest.json"
            programs = dict(rjaq=dict(binary_sha256=DIGEST), before=dict(binary_sha256=PRIOR))
            peers = {name: dict(binary_sha256=PRIOR) for name in (*PINS, "polars")}
            data = dict(programs={**programs, **peers}, driver_sha256=fake.sha(driver),
                        repeat=5, warmup=1, reports={}, suites={},
                        limits=dict(pair_seconds=120, comparison_seconds=120))

            def archive(suite, cases, omit=None, exclude=None, edit=None, failed_round=0):
                # Recompute both digests and counts, even for deliberately incomplete reports.
                paired, references = [], []
                for case in cases:
                    # All tools also pass another case so that a success elsewhere cannot
                    # stand in for either required control.
                    tools = peers if suite == "public" or case == "prompt8.direct" else CLI
                    for tool in (*programs, *tools):
                        if (case, tool) == omit:
                            continue
                        row = dict(case=case, suite=suite, program=tool)
                        if suite == "group-stats" and tool not in programs:
                            row.update(status="excluded", reason="rjaq-specific group budget and statistics")
                        elif (case, tool) == exclude:
                            row.update(status="excluded", reason="unsupported")
                            if failed_round is not None:
                                row["failed_round"] = failed_round
                        elif tool not in programs:
                            row["status"] = "verified"
                        if row.get("status") != "excluded":
                            row["samples"] = [[1, 2]] * 5
                        if edit and (case, tool) == edit[:2]:
                            row.update(edit[2])
                        (paired if tool in programs else references).append(row)
                for suffix, rows in ((".jsonl", paired), ("-references.jsonl", references)):
                    path = root / (suite + suffix)
                    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
                    data["reports"][path.name] = fake.sha(path)
                data["suites"][suite] = dict(cases=len(cases), paired=len(paired), comparisons=len(references),
                                             excluded=sum(r["status"] == "excluded" for r in references))

            def verify(**changes):
                manifest.write_text(json.dumps(dict(data, **changes)))
                return ci.check_matrix(fake, root, DIGEST, PRIOR, driver)

            cases = {k: list(map(str, range(n))) for k, n in MINIMUM.items()}
            indexed = cases["indexed-defaults"] = [f"messages{size}.{name}" for size in (8, 64)
                                                   for name in ("direct", "zero", "empty", "piped", "records")]
            slurp = cases["slurp-add"] = [f"rows{size}.{name}" for size in (8192, 65536)
                                         for name in ("plain", "default", "field", "reduce")]
            nested = cases["nested-input"] = [f"rows{size}.{name}" for size in (8192, 65536)
                                               for name in ("nested", "flat", "conditional")]
            components = ("leading", "interior", "negative", "suffix", "whole", "ordinary")
            events = cases["event-components"] = [f"events{size}.{name}" for size in (8, 64) for name in components]
            subtrees = cases["event-subtrees"] = ["fixed", "union", "suffix", "ordinary", "dense", "split"]
            cases["defaults"][0] = "prompt8.direct"
            cases["public"][0] = "BFCL turns"
            for suite, names in cases.items():
                archive(suite, names)
            self.assertEqual(verify(), fake.sha(manifest))
            for mutation in (dict(repeat=4), dict(warmup=0), dict(warmup=True), dict(driver_sha256=PRIOR),
                             dict(reports={}), dict(suites={}),
                             dict(suites={**data["suites"], "ai": {**data["suites"]["ai"], "excluded": 2}}),
                             dict(programs={**data["programs"], "missing": {}}),
                             dict(programs={**data["programs"], "rjaq": dict(binary_sha256=PRIOR)})):
                with self.assertRaises(ValueError):
                    verify(**mutation)
            for key in data["limits"]:
                for bad in (30, 120.0, "120", True, None):
                    with self.subTest(key=key, bad=bad), self.assertRaisesRegex(ValueError, "time limits"):
                        verify(limits={**data["limits"], key: bad})

            # New cases and suites are allowed. Optional comparisons can be excluded.
            for tool in ("before", "rjaq", "jq"):
                for bad in ([[1, 2]] * 4, [[1, 2]] * 6, [[True, 2]] * 5,
                            [[1, 2]] * 4 + [[120001, 2]], [[1, 4097]] * 5):
                    archive("extra", ["one"], edit=("one", tool, {"samples": bad}))
                    with self.subTest(tool=tool, samples=bad), self.assertRaisesRegex(ValueError, "sample"):
                        verify()
            for invalid in ({"ms": 1}, {"samples": []}, {"peak_MiB": 2}, {"reason": " "}):
                archive("extra", ["one"], exclude=("one", "jq"), edit=("one", "jq", invalid))
                with self.assertRaisesRegex(ValueError, "exclusion"):
                    verify()
            for reason in ("exceeded 30s", "exceeded 120.1s", "exceeded 121s"):
                archive("extra", ["one"], exclude=("one", "jq"), edit=("one", "jq", {"reason": reason}))
                with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, "timeout"):
                    verify()
            for reason in ("exceeded 120s", "exceeded 4 GiB RSS"):
                archive("extra", ["one"], exclude=("one", "jq"), edit=("one", "jq", {"reason": reason}))
                self.assertEqual(verify(), fake.sha(manifest))
            for tool in ("before", "rjaq", "jq"):
                for stale in ({"failed_round": 0}, {"reason": "unsupported"}):
                    archive("extra", ["one"], edit=("one", tool, stale))
                    with self.subTest(tool=tool, stale=stale), self.assertRaisesRegex(ValueError, "exclusion"):
                        verify()
            for bad in (None, -1, 6, True, 1.0, "1"):
                archive("extra", ["one"], exclude=("one", "jq"), failed_round=bad)
                with self.subTest(failed_round=bad), self.assertRaisesRegex(ValueError, "exclusion round"):
                    verify()
            for boundary in (0, 5):
                archive("extra", ["one"], exclude=("one", "jq"), failed_round=boundary)
                self.assertEqual(verify(), fake.sha(manifest))
            groups = cases["group-stats"]
            for invalid in ({"failed_round": 0}, {"reason": "unsupported"}, {"samples": [[1, 2]] * 5},
                            {"status": "verified", "samples": [[1, 2]] * 5}):
                archive("group-stats", groups, edit=(groups[0], "jq", invalid))
                with self.subTest(group_stats=invalid), self.assertRaisesRegex(ValueError, "exclusion"):
                    verify()
            archive("group-stats", groups)
            for suite, required, target in (("indexed-defaults", indexed, "messages64.records"),
                                             ("slurp-add", slurp, "rows65536.default"),
                                             ("nested-input", nested, "rows65536.nested"),
                                             ("event-components", events, "events64.leading"),
                                             ("event-subtrees", subtrees, "union")):
                archive(suite, [*required, "extra"])
                self.assertEqual(verify(), fake.sha(manifest))
                del data["suites"][suite]
                for suffix in (".jsonl", "-references.jsonl"):
                    name = suite + suffix
                    del data["reports"][name]
                    (root / name).unlink()
                with self.assertRaisesRegex(ValueError, "schedule"):
                    verify()
                for dropped in required:
                    missing = [name for name in required if name != dropped]
                    for names in (missing, [*missing, "renamed"]):
                        archive(suite, names)
                        with (self.subTest(suite=suite, dropped=dropped),
                              self.assertRaisesRegex(ValueError, "incomplete")):
                            verify()
                archive(suite, [*required[:-1], required[0]])
                with self.assertRaisesRegex(ValueError, "duplicate"):
                    verify()
                for tool in ("rjaq", "before", *CLI):
                    archive(suite, required, omit=(target, tool))
                    with self.subTest(tool=tool), self.assertRaises(ValueError):
                        verify()
                archive(suite, required, exclude=(target, "before"))
                with self.assertRaisesRegex(ValueError, "paired"):
                    verify()
                archive(suite, required)
            archive("defaults", cases["defaults"], omit=("prompt8.direct", "polars"))
            with self.assertRaisesRegex(ValueError, "verified tool"):
                verify()
            for suite, tools in (("defaults", peers), ("public", CLI)):
                for tool in tools:
                    archive(suite, cases[suite], exclude=(cases[suite][0], tool))
                    with self.subTest(suite=suite, tool=tool), self.assertRaisesRegex(ValueError, "verified tool"):
                        verify()
                archive(suite, cases[suite])
            self.assertEqual(verify(), fake.sha(manifest))
            path = root / "ai.jsonl"
            path.write_bytes(b"drift")
            with self.assertRaisesRegex(ValueError, "changed benchmark report"):
                verify()
            path.unlink()
            with self.assertRaisesRegex(ValueError, "missing or extra"):
                verify()

    def test_stable_controls(self):
        with patch.object(ci, "run") as run:
            ci.stable_checks(TAG)
            run.assert_called_once_with("./scripts/test-stable.sh")

        def bad_download(*cmd):
            self.assertEqual(cmd[0], "curl")
            cmd[-2].write_bytes(b"unverified")

        with patch.object(ci, "run", side_effect=bad_download), self.assertRaisesRegex(ValueError, "wrong jq"):
            ci.stable_checks(OLD)

    def test_build_controls(self):
        compiler = "f" * 64
        baseline = "1028b81393102d1bf1f898051d6f87b562ed7cc03b77ec49756700eb61f3ad64"
        fake = SimpleNamespace(sha=lambda path: baseline if path.name == "rjaq-0.10.0" else DIGEST,
                               executable=lambda *args: None, output=lambda *args: "jaq control")
        common = (f"rjaq revision {SHA}\nRattle revision {BASE}\nrjaq 0.18.0\n"
                  f"{DIGEST}  ./bazel-bin/rjaq\n{compiler}  .rattle/rattle/build/rattle\n")
        with tempfile.TemporaryDirectory() as tmp:
            reports = Path(tmp)
            build = reports / "build.txt"
            perf = reports / "performance/build.txt"
            perf.parent.mkdir()
            build.write_text(common + f"jaq control\n{DIGEST}  jaq\nCLI tests passed\n")
            perf.write_text(common + f"rjaq 0.10.0\n{baseline}  rjaq-0.10.0\n")
            ci.check_builds(fake, reports, SHA, TAG, DIGEST, BASE, compiler)
            for path, original, changed in [(build, "CLI tests passed", ""), (build, "jaq control", "other"),
                                             (perf, baseline, DIGEST), (perf, SHA, HEAD)]:
                text = path.read_text()
                path.write_text(text.replace(original, changed))
                with self.subTest(original=original), self.assertRaises(ValueError):
                    ci.check_builds(fake, reports, SHA, TAG, DIGEST, BASE, compiler)
                path.write_text(text)

    def test_published(self):
        sums = hashlib.sha256(f"{DIGEST}  {ci.ASSET}\n".encode()).hexdigest()
        url = f"https://github.com/{ci.REPO}/releases/download/{TAG}/"
        assets = [dict(name=name, browser_download_url=url + name, digest="sha256:" + sha)
                  for name, sha in [(ci.ASSET, DIGEST), ("SHA256SUMS", sums)]]
        valid = dict(tag_name=TAG, published_at="2026-01-01T00:00:00Z", prerelease=False,
                     draft=False, assets=assets)
        ci.published(valid, TAG, DIGEST)
        for changes in [dict(draft=True), dict(prerelease=True), dict(published_at=None),
                        dict(tag_name=OLD), dict(assets=assets[:1]), dict(assets=assets * 2),
                        dict(assets=[assets[0], dict(assets[1], digest="sha256:" + PRIOR)]),
                        dict(assets=[dict(assets[0], browser_download_url="elsewhere"), assets[1]])]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                ci.published(dict(valid, **changes), TAG, DIGEST)
        with self.assertRaises(ValueError):
            ci.published(valid, TAG, PRIOR)

    def test_current_and_historical_papers(self):
        legacy = SimpleNamespace()
        stage = Path("out/stage")
        self.assertEqual(ci.paper_receipt(legacy, stage, TAG, BASE, {"assets": []}), {})
        hashes = dict(zip(ci.PAPERS, (DIGEST, PRIOR), strict=True))
        current = SimpleNamespace(build_papers=Mock(return_value=hashes), sha=lambda path: hashes[path.name])
        assets = [dict(name=name, digest="sha256:" + digest) for name, digest in hashes.items()]
        for published in (None, dict(assets=assets)):
            record = ci.paper_receipt(current, stage, TAG, BASE, published)
            self.assertEqual(record, {"papers": hashes})
            current.build_papers.assert_called_with(stage, TAG, BASE, check=True)
        with self.assertRaisesRegex(ValueError, "published paper differs"):
            ci.paper_receipt(current, stage, TAG, BASE, dict(assets=assets[:-1]))
        current.build_papers.return_value = {ci.PAPERS[0]: DIGEST}
        with self.assertRaisesRegex(ValueError, "wrong release papers"):
            ci.paper_receipt(current, stage, TAG, BASE, None)
        current.build_papers.return_value = dict.fromkeys(ci.PAPERS, DIGEST)
        with self.assertRaisesRegex(ValueError, "wrong release papers"):
            ci.paper_receipt(current, stage, TAG, BASE, None)

    def test_receipt(self):
        release = SimpleNamespace(agent_cli=lambda tag: tag != "v0.16.0",
                                  release_inventory=lambda tag, candidate: ["--help"] if candidate else None,
                                  discovery=SimpleNamespace(evidence=lambda names: dict(count=1) if names else None))
        old = ci.installed(release, OLD, PRIOR, "v0.16.0", DIGEST)
        self.assertTrue(all("inventory" not in row and "discovery" not in row["cases"] for row in old))
        self.assertNotIn("preflight", old[2]["cases"])
        self.assertIn("preflight", old[3]["cases"])
        stages = ci.installed(release, TAG, DIGEST, OLD, PRIOR)
        self.assertEqual([s["stage"] for s in stages], ["direct", "fresh", "upgrade-before", "upgrade-after"])
        self.assertEqual([s["sha256"] for s in stages], [DIGEST, DIGEST, PRIOR, DIGEST])
        self.assertTrue(all("discovery" in row["cases"] for row in stages))
        valid = dict(tag=TAG, source=SHA, tree=BASE, rattle=HEAD, compiler_sha256=PRIOR, sha256=DIGEST,
                     verification_sha256="f" * 64, upgraded_from=OLD, installed=stages,
                     papers=dict(zip(ci.PAPERS, (DIGEST, PRIOR), strict=True)))
        ci.check_receipt(json.dumps(valid), valid)
        for key in valid:
            with self.subTest(key=key), self.assertRaises(ValueError):
                ci.check_receipt(json.dumps(dict(valid, **{key: None})), valid)
        for wrong in [stages[:-1], stages[::-1], [stages[0]] * 4, old]:
            with self.assertRaises(ValueError):
                ci.check_receipt(json.dumps(dict(valid, installed=wrong)), valid)
        for key, value in [("sha256", PRIOR), ("cases", []), ("inventory", {"count": True})]:
            changed = deepcopy(valid)
            changed["installed"][0][key] = value
            with self.assertRaises(ValueError):
                ci.check_receipt(json.dumps(changed), valid)
        for extra in ['"tag": "bad"', '"extra": null', '"bad": NaN']:
            with self.assertRaises(ValueError):
                ci.check_receipt("{" + extra + ", " + json.dumps(valid)[1:], valid)


if __name__ == "__main__":
    unittest.main()
