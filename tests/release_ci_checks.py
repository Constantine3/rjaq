"""Offline checks for the release workflow. No builds, downloads or package installs."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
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
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake = SimpleNamespace(sha=lambda path: hashlib.sha256(path.read_bytes()).hexdigest())
            driver = Path(__file__)
            manifest = root / "manifest.json"
            reports = {}
            programs = dict(rjaq=dict(binary_sha256=DIGEST), before=dict(binary_sha256=PRIOR))
            peers = {f"tool{i}": dict(binary_sha256=PRIOR) for i in range(18)}
            for i in range(12):
                for suffix, names in ((".jsonl", programs), ("-references.jsonl", peers)):
                    path = root / (str(i) + suffix)
                    records = [dict(case="x", suite=str(i), program=k, status="verified") for k in names]
                    path.write_text("".join(json.dumps(r) + "\n" for r in records))
                    reports[path.name] = fake.sha(path)
            data = dict(programs={**programs, **peers}, driver_sha256=fake.sha(driver),
                        repeat=5, warmup=1, reports=reports,
                        suites={str(i): dict(cases=1, paired=2, comparisons=18, excluded=0) for i in range(12)})
            def verify():
                return ci.check_matrix(fake, root, DIGEST, PRIOR, driver)
            for mutation in (dict(repeat=4), dict(warmup=0), dict(warmup=True), dict(driver_sha256=PRIOR),
                             dict(reports={}), dict(suites={}),
                             dict(suites={**data["suites"], "1": {**data["suites"]["1"], "excluded": 2}}),
                             dict(programs={**data["programs"], "missing": {}}),
                             dict(programs={**data["programs"], "rjaq": dict(binary_sha256=PRIOR)})):
                manifest.write_text(json.dumps(dict(data, **mutation)))
                with self.assertRaises(ValueError):
                    verify()
            manifest.write_text(json.dumps(data))
            self.assertEqual(verify(), fake.sha(manifest))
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
                     verification_sha256="f" * 64, upgraded_from=OLD, installed=stages)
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
