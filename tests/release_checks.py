"""Exercise the release guards without a compiler, Homebrew or network."""
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import release
import discovery
import stream_scale
import upgrade
from upstream import inventory


# Independent fixture for the sorted long names, joined by LF without a trailing LF.
OPTIONS = dict(count=43, sha256="068fafad87b73a1287ee5d854daaba432e36cab27423dd26d78608cea374c71a")


def upstream_rows(digest):
    # Test names are local to a suite. Some tests have multiple invocations.
    return [dict(suite=suite, case=i, test=f"test_{min(i, tests)}",
                 revision=inventory.REV, binary_sha256=digest, passed=True)
            for suite, (tests, cases) in inventory.RELEASE.items()
            for i in range(1, cases + 1)]


def performance_rows():
    """Small stand-ins for the four ci.sh outputs, independent of the validator."""
    def row(repeats=3, **identity):
        # The two medians come from different samples. The group time and
        # comparison RSS round ties to even. Rates use the full 5.0625 ms.
        samples = [[20, 3.1875], [5.0625, 4], [10.125, 2], [8, 1], [25, 5]]
        ms, peak = (10.12, 3.19) if "groups" in identity else (10.125, 3.188)
        return dict(identity, bytes=1 << 20, samples=samples[:repeats], ms=ms, peak_MiB=peak,
                    throughput_MiB_s=[50, 197.531, 98.765, 125, 40][:repeats],
                    group_stats=dict(spill_bytes=0, merge_passes=0))

    def comparisons(cases, repeats=3):
        return [row(repeats, case=case, program=program, version=version) for case in cases
                for program, version in [("rjaq", "rjaq 1.2.3"), ("before", "rjaq 0.10.0")]]

    return {
        "groups": [row(groups=groups, query=query, max_group_bytes=4 << 20)
                   for groups in (200_000, 1_000_000)
                   for query in ("group_by(.call_id) | length",
                                 "group_by(.call_id) | map(max_by(.seq) | .tokens) | add")],
        "budgets": comparisons(["nested distinct", "output objects", "nested arrays", "pipeline fold",
                                "regroup", "response chunks", "shared budget"], 5),
        "summaries": comparisons(f"{case} {scale}x" for case in ("provider usage", "MCP tools", "MCP counts")
                                 for scale in (1, 4, 16)),
        "traces": comparisons(f"{case} {traces}x{width}" for case in ("latest trace", "span edges")
                              for traces, width in [(128, 1), (512, 1), (2048, 1), (1, 1), (1, 16), (1, 128)]),
    }


def jsonl(rows):
    return "".join(json.dumps(row) + "\n" for row in rows).encode()


def scale_text_fixtures():
    stream = [f"{label}, 2.50 MiB peak RSS, {' '.join([*flags, query])}\n"
              for label, cases in stream_scale.scenarios().items() for flags, query, _ in cases]
    response = dict(file="<stdin>", plan="aggregate", input_rows=49152, group_count=1, output_rows=1,
                    limit_bytes=1048576, peak_bytes=1000000, spill_bytes=1600000000,
                    merge_write_bytes=960000000, encoded_rows=49152, payload_buffers=150000,
                    peak_group_rows=0, merge_passes=4, peak_merge_bytes=73500, peak_accumulator_bytes=524288,
                    peak_pipeline_bytes=0, peak_output_bytes=32768, output_bytes=402653185, materialized=False)
    prefix = "384 MiB response matched under a 320 MiB address space limit "
    return stream, prefix, response


class ReleaseChecks(unittest.TestCase):
    def test_license_files(self):
        def git(repo, *args):
            return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()

        def tree(repo, names):
            repo.mkdir(exist_ok=True)
            git(repo, "init", "-q")
            for name in names:
                path = repo / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(name.encode())
            git(repo, "add", "--", *names)
            return git(repo, "write-tree")

        with tempfile.TemporaryDirectory() as tmp, patch.object(release, "ROOT", Path(tmp)):
            root = release.ROOT
            upstream = root / ".rattle"
            project = ("LICENSE", "THIRD_PARTY_NOTICES.md", "docs/licenses/jaq-MIT.txt")
            library = "rattle/library/core/src/third_party/unicode/LICENSE"
            other = "rattle/library/third_party/wide/LICENSE-APACHE.txt"
            notices = ("LICENSE", "NOTICE", "rattle/LICENSE", "rattle/NOTICE", library, other)
            revision = tree(root, project)
            toolchain = tree(upstream, (*notices, "rattle/library/code.rt", "bootstrap/LICENSE"))
            (root / "LICENSE").write_bytes(b"edited")
            (upstream / library).with_name("NOTICE").write_bytes(b"untracked")
            (upstream / other).unlink()
            (upstream / other).symlink_to(root / "LICENSE")
            git(upstream, "add", "--", other)
            self.assertEqual(release.license_files(revision, toolchain), {
                **{"licenses/" + name: name.encode() for name in project},
                **{"licenses/rattle/" + name: name.encode() for name in notices},
            })
            with self.assertRaisesRegex(ValueError, "regular license file"):
                release.license_files(revision, git(upstream, "write-tree"))
            git(root, "rm", "--cached", "--", "THIRD_PARTY_NOTICES.md")
            with self.assertRaisesRegex(ValueError, "missing license file"):
                release.license_files(git(root, "write-tree"), toolchain)

    def test_upstream_profiles(self):
        # Pin the published totals without copying the per-suite inventory.
        for options, totals in [
            ({}, (12, 376, 716)),
            (dict(units=True), (14, 399, 849)),
            (dict(manual=True), (13, 955, 1295)),
            (dict(shell=True), (13, 476, 816)),
        ]:
            with self.subTest(options=options):
                suites = inventory.expected_suites(**options)
                tests, cases = zip(*suites.values())
                self.assertEqual((len(suites), sum(tests), sum(cases)), totals)

    def test_repository_versions(self):
        formula = (ROOT / release.FORMULA).read_text()
        fields = release.formula_fields(formula)
        tag = "v" + fields["version"]
        release.check_formula(formula, tag, fields["sha256"])
        self.assertRegex(fields["sha256"], r"^[a-f0-9]{64}$")
        self.assertIn(f'println!("rjaq {tag[1:]}")', (ROOT / "src/main.rt").read_text())

    def test_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            binary = stage / release.ASSET
            binary.write_text("#!/bin/sh\necho rjaq 1.2.3\n")
            binary.chmod(0o755)
            tag = "v1.2.3"
            digest = release.sha(binary)
            manifest = stage / "SHA256SUMS"
            manifest.write_text(f"{digest}  {release.ASSET}\n")
            template = (ROOT / release.FORMULA).read_text()
            original = release.FORMULA
            self.addCleanup(setattr, release, "FORMULA", original)
            release.FORMULA = stage / "formula.rb"
            for key, old in release.formula_fields(template).items():
                new = release.metadata(tag, digest)[key]
                template = template.replace(f'  {key} "{old}"', f'  {key} "{new}"')
            release.FORMULA.write_text(template)
            self.assertEqual(release.check_assets(stage, tag), digest)
            for key, original_value in release.metadata(tag, digest).items():
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, f"formula {key} mismatch"):
                    release.check_formula(template.replace(f'  {key} "{original_value}"', f'  {key} "wrong"'),
                                          tag, digest)
            with self.assertRaisesRegex(ValueError, "binary version"):
                release.executable(binary, "v1.2.4", digest)
            manifest.write_text(f"{digest}  other-name\n")
            with self.assertRaisesRegex(ValueError, "SHA256SUMS"):
                release.check_assets(stage, tag)
            binary.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "sha256 mismatch"):
                release.check_assets(stage, tag)

    def test_previous_asset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local = root / "local"
            local.write_bytes(b"release")
            prior = release.metadata("v1.2.2", release.sha(local))
            with patch("subprocess.run") as run:
                saved = release.previous_asset(root, prior, local)
                self.assertEqual(saved.read_bytes(), local.read_bytes())
                self.assertFalse(local.stat().st_mode & 0o111)
                local.write_bytes(b"same version, different executable")
                with self.assertRaisesRegex(ValueError, "previous release checksum"):
                    release.previous_asset(root, prior, local)
                run.assert_not_called()

    def test_upgrade_profiles(self):
        for previous, candidate, agent, discovery in [
            ("v0.16.0", "v0.17.0", "after", None),
            ("v0.17.0", "v1.2.3", "both", "after"),
            ("v1.2.2", "v1.2.3", "both", "both"),
        ]:
            with self.subTest(previous=previous), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                old = root / "baseline"
                old.write_bytes(b"verified baseline")
                baseline = (previous, release.metadata(previous, release.sha(old)))

                def run(argv, *, check):
                    self.assertTrue(check)
                    self.assertEqual(argv[argv.index("--agent-cli") + 1], agent)
                    if discovery is None:
                        self.assertNotIn("--discovery", argv)
                    else:
                        self.assertEqual(argv[argv.index("--discovery") + 1], discovery)
                    raise subprocess.CalledProcessError(1, argv)

                with patch("subprocess.run", side_effect=run), self.assertRaises(subprocess.CalledProcessError):
                    release.compare_upgrade(root, "abc", candidate, baseline, old)
                self.assertFalse((root / "upgrade.json").exists())

    def test_failed_verification_clears_prior_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            receipt = root / "out/v1.2.3/release.json"
            receipt.parent.mkdir(parents=True)
            receipt.write_text("previous success")
            with patch.object(release, "ROOT", root), patch("os.chdir"), \
                    patch.object(release, "output", side_effect=["", "abc"]), \
                    patch.object(release, "verify", side_effect=ValueError("failed discovery")), \
                    patch.object(sys, "argv", ["release.py", "verify", "v1.2.3"]):
                with self.assertRaisesRegex(ValueError, "failed discovery"):
                    release.main()
            self.assertFalse(receipt.exists())

    def test_invalid_predecessor_stops_before_ci(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "verified.sha256"
            archive = root / release.ARCHIVE
            comparison = root / "upgrade.json"
            for replies, reason in [(["v0.16.0"], "expected an upgrade"),
                                    (["v0.15.1", "bad formula"], "expected one formula url")]:
                with self.subTest(reason=reason):
                    for path in (marker, archive, comparison):
                        path.write_bytes(b"previous success")
                    with patch.object(release, "output", side_effect=replies), patch("subprocess.run") as run:
                        with self.assertRaisesRegex(ValueError, reason):
                            release.verify(root, "abc", "v0.16.0")
                        run.assert_not_called()
                    self.assertEqual(marker.read_bytes(), b"")
                    self.assertFalse(archive.exists())
                    self.assertFalse(comparison.exists())

    @patch.object(release, "previous_release", return_value=("v1.2.2", {}))
    def test_failed_rerun(self, previous):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "verified.sha256"
            archive = root / release.ARCHIVE
            for failed_step in ("verify", "bench"):
                marker.write_text("previous success")
                archive.write_bytes(b"previous archive")
                failure = subprocess.CalledProcessError(1, failed_step)
                results = [failure] if failed_step == "verify" else [None, failure]
                with patch("subprocess.run", side_effect=results) as run:
                    with self.assertRaises(subprocess.CalledProcessError):
                        release.verify(root, "abc", "v1.2.3")
                previous.assert_called_with("abc", "v1.2.3")
                self.assertEqual(run.call_args.args[0][-1], failed_step)
                self.assertEqual(marker.read_bytes(), b"")
                self.assertFalse(archive.exists())


class InstalledChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="private install ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.prefix = self.root / "prefix"
        self.program = self.prefix / "bin/rjaq"
        self.program.parent.mkdir(parents=True)
        self.tool = self.prefix / "Cellar/rjaq"
        self.tool.parent.mkdir()
        self.program.symlink_to(self.tool)

    def build(self, version="0.17.0", replace=None, listing=None):
        source = r"""
import sys
from pathlib import Path
if '--version' in sys.argv:
    print('rjaq VERSION')
elif sys.argv[1:] == ['--capabilities']:
    listing = LISTING
    if listing is None:
        print('Error: unknown option: capabilities', file=sys.stderr)
        sys.exit(2)
    sys.stdout.buffer.write(listing)
elif '--check' in sys.argv:
    assert sys.argv[1:] == ['--check', '-n', 'true']
elif '--raw-output0' in sys.argv:
    sys.stdout.buffer.write(b'a\0b\0')
elif '--seq' in sys.argv:
    sys.stdout.buffer.write(b'\x1e2\n')
    print('{"kind":"diagnostic","file":"<stdin>","category":"input","message":"error","status":0,'
          '"recoverable":true,"line":1,"column":5,"path":[1],"code":"invalid_input"}', file=sys.stderr)
elif '--json-errors' in sys.argv:
    print('{"kind":"diagnostic","category":"compile","message":"error","status":3,'
          '"byte":2,"code":"invalid_filter"}', file=sys.stderr)
    sys.exit(3)
else:
    assert Path('keep.json').read_bytes() == b'9\n'
    print('Error: input starting at line 2: expected JSON value at byte 3', file=sys.stderr)
    sys.exit(5)
"""
        if replace:
            self.assertIn(replace[0], source)
            source = source.replace(*replace)
        source = source.replace("VERSION", version).replace("LISTING", repr(listing))
        self.tool.write_text(f"#!{sys.executable}\n" + source)
        self.tool.chmod(0o755)
        return release.sha(self.tool)

    def test_private_prefix(self):
        host = self.root / "rjaq"
        host.write_text("#!/bin/sh\nexit 9\n")
        host.chmod(0o755)
        with patch.dict(os.environ, PATH=str(self.root)):
            for tag, stage in [("v0.16.0", "upgrade-before"), ("v0.17.0", "upgrade-after")]:
                digest = self.build(tag[1:])
                result = release.installed_probe(self.prefix, stage, tag, digest)
                self.assertEqual(result["cases"][:4], ["raw-nul", "invalid_filter", "recovery", "stage-failure"])
                self.assertEqual("preflight" in result["cases"], tag == "v0.17.0")
                self.assertEqual(result["sha256"], digest)
                self.assertIsNone(result["inventory"])
                self.assertEqual(result["cases"][-1], "discovery")
                self.assertNotIn(str(self.root), json.dumps(result))
        with self.assertRaisesRegex(ValueError, "fresh identity.*checksum"):
            release.installed_probe(self.prefix, "fresh", tag, "0" * 64)
        self.program.unlink()
        self.program.symlink_to(host)
        with self.assertRaisesRegex(ValueError, "direct identity.*outside"):
            release.installed_probe(self.prefix, "direct", tag, release.sha(host))

    @patch.object(discovery, "OPTIONS", discovery.BASE_OPTIONS.copy())
    def test_installed_discovery(self):
        data = jsonl([dict(schema=1, options=discovery.OPTIONS, future="private")])
        for stage, version in [("direct", "1.2.3"), ("fresh", "1.2.3"),
                               ("upgrade-before", "1.2.2"), ("upgrade-after", "1.2.3")]:
            with self.subTest(stage=stage):
                digest = self.build(version, listing=data)
                result = release.installed_probe(self.prefix, stage, "v" + version, digest)
                self.assertEqual(result, dict(stage=stage, tag="v" + version, sha256=digest, inventory=OPTIONS,
                                             cases=["raw-nul", "invalid_filter", "recovery", "stage-failure",
                                                    "preflight", "discovery"]))
                # Same version, matching digest, different discovery behavior.
                bad = self.build(version, listing=data.replace(b'"--ascii-output", ', b""))
                with self.assertRaisesRegex(ValueError, stage + " discovery: missing"):
                    release.installed_probe(self.prefix, stage, "v" + version, bad)
        for listing, reason in [(None, "status"), (b"private\xff\n", "json"),
                                (data.replace(b'"schema": 1', b'"schema": true'), "schema"),
                                (data.replace(b'"--version"', b'"--version", "--z-private"'), "unexpected inventory")]:
            digest = self.build("1.2.3", listing=listing)
            with self.assertRaisesRegex(ValueError, "fresh discovery: " + reason) as caught:
                release.installed_probe(self.prefix, "fresh", "v1.2.3", digest)
            self.assertNotIn("private", str(caught.exception))
        digest = self.build("0.17.0", listing=data)
        with self.assertRaisesRegex(ValueError, "upgrade-before discovery: status"):
            release.installed_probe(self.prefix, "upgrade-before", "v0.17.0", digest)
        self.tool.unlink()
        with self.assertRaisesRegex(ValueError, "^direct identity: cannot inspect executable$"):
            release.installed_probe(self.prefix, "direct", "v1.2.3", digest)

    def test_installed_additive_upgrade(self):
        expanded = discovery.BASE_OPTIONS + ["--z-next"]
        with patch.object(discovery, "OPTIONS", expanded):
            for stage in ("upgrade-before", "upgrade-after", "fresh", "direct"):
                prior = stage == "upgrade-before"
                version = "1.2.2" if prior else "1.2.3"
                expected = discovery.BASE_OPTIONS if prior else expanded
                for names in (discovery.BASE_OPTIONS, expanded):
                    with self.subTest(stage=stage, count=len(names)):
                        digest = self.build(version, listing=jsonl([dict(schema=1, options=names)]))
                        if names != expected:
                            with self.assertRaisesRegex(ValueError, stage + " discovery: unexpected inventory"):
                                release.installed_probe(self.prefix, stage, "v" + version, digest)
                        else:
                            record = release.installed_probe(self.prefix, stage, "v" + version, digest)
                            self.assertEqual(record["inventory"]["count"], 43 if prior else 44)

    def test_probe_failures(self):
        for old, new, message in [
            (r"a\0b\0", r"a\nb\n", "raw-nul: stdout"),
            ("invalid_filter", "unknown", r"invalid_filter: stderr\[1\].code"),
            ('"recoverable":true', '"recoverable":1', r"recovery: stderr\[1\].recoverable"),
            ("sys.exit(5)", "Path('keep.json').unlink()\n    sys.exit(5)", "stage-failure: files"),
            ("assert sys.argv", "print('noise')\n    assert sys.argv", "preflight: stdout"),
        ]:
            with self.subTest(old=old):
                digest = self.build(replace=(old, new))
                with self.assertRaisesRegex(ValueError, "upgrade-after " + message):
                    release.installed_probe(self.prefix, "upgrade-after", "v0.17.0", digest)

    def test_installation_replay_receipt_and_archive(self):
        stage = self.root / "out/v1.2.3"
        stage.mkdir(parents=True)
        receipt, archive = stage / "release.json", stage / release.ARCHIVE
        receipt.write_bytes(b"existing receipt")
        archive.write_bytes(b"sealed archive")
        brew = self.prefix / "bin/brew"
        brew.touch()
        argv = ["release.py", "installed", "v1.2.3", "--brew-template", str(self.prefix)]

        def replay(args, path, revision):
            release.installed_probe(self.prefix, "upgrade-after", args.tag, release.sha(self.tool))

        with patch.object(release, "ROOT", self.root), patch("os.chdir"), \
                patch.object(release, "output", return_value=""), patch.object(sys, "argv", argv), \
                patch.object(release, "replay_installed", side_effect=replay):
            self.build("1.2.3", listing=jsonl([dict(schema=1, options=discovery.OPTIONS)]))
            release.main()
            self.assertEqual(receipt.read_bytes(), b"existing receipt")
            self.assertEqual(archive.read_bytes(), b"sealed archive")
            self.build("1.2.3", listing=b"private payload\n")
            with self.assertRaisesRegex(ValueError, "^upgrade-after discovery: json$"):
                release.main()
            self.assertFalse(receipt.exists())
            self.assertEqual(archive.read_bytes(), b"sealed archive")

    def test_failed_rehearsal_clears_receipt(self):
        stage = self.root / "stage"
        stage.mkdir()
        receipt = stage / "release.json"
        receipt.write_text("old receipt")
        archive = stage / release.ARCHIVE
        archive.write_bytes(b"sealed archive")
        digest = self.build(replace=(r"a\0b\0", "wrong"))
        args = SimpleNamespace(tag="v0.17.0", verification=stage, previous_binary=self.tool, brew_template=None)
        compiler = (self.root, "def", "b" * 64)
        prior = release.metadata("v0.16.0", digest)

        def copy(work, revision, rattle, dest):
            dest.write_bytes(self.tool.read_bytes())
            dest.chmod(0o755)

        # Keep the real direct installation and probes. No build or brew required.
        run = subprocess.run

        def commands(argv, **kwargs):
            if argv[0] in ("./scripts/ci.sh", "python3"):
                return
            return run(argv, **kwargs)

        with patch.object(release, "toolchain_info", return_value=compiler), \
                patch.object(release, "previous_release", return_value=("v0.16.0", prior)), \
                patch.object(release, "verification", return_value=digest), \
                patch.object(release, "check_formula"), patch.object(release, "clean_build", side_effect=copy), \
                patch("subprocess.run", side_effect=commands):
            with self.assertRaisesRegex(ValueError, "direct raw-nul: stdout"):
                release.dry_run(args, stage, "abc")
        self.assertFalse(receipt.exists())
        self.assertEqual(archive.read_bytes(), b"sealed archive")


class ReportChecks(unittest.TestCase):
    def setUp(self):
        # The ordinary fixtures model two equal inventories even if the CLI grows.
        current = patch.object(discovery, "OPTIONS", discovery.BASE_OPTIONS.copy())
        current.start()
        self.addCleanup(current.stop)
        self.notices = {"licenses/LICENSE": b"test license\n"}
        licenses = patch.object(release, "license_files", return_value=self.notices)
        licenses.start()
        self.addCleanup(licenses.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.archive = self.root / release.ARCHIVE
        self.marker = self.root / "verified.sha256"
        self.digest, self.compiler = "a" * 64, "b" * 64
        build = (f"rjaq revision abc\nRattle revision def\nrjaq 1.2.3\n{self.digest}  ./bazel-bin/rjaq\n"
                 f"{self.compiler}  .rattle/rattle/build/rattle\n")
        (self.root / "performance").mkdir()
        (self.root / "build.txt").write_text(build + "CLI tests passed\n")
        (self.root / "performance/build.txt").write_text(build + "rjaq 0.10.0\n")
        self.prior = release.metadata("v1.2.2", "c" * 64)
        for key, result in [("previous_release", ("v1.2.2", self.prior)), ("source_tree", "tree")]:
            mock = patch.object(release, key, return_value=result)
            mock.start()
            self.addCleanup(mock.stop)
        self.upgrade = self.root / "upgrade.json"
        self.comparison = dict(
            schema=3, revision="abc", tree="tree",
            before=dict(version="1.2.2", sha256=self.prior["sha256"], agent_cli=True, discovery=True),
            after=dict(version="1.2.3", sha256=self.digest, agent_cli=True, discovery=True),
            cases=[dict(id=c.name, outcome="pass", changed=[], before_errors=[], after_errors=[],
                        timed_out=[False, False]) for c in upgrade.cases()])
        self.comparison["cases"].append(dict(id="discovery", outcome="pass", changed=[], before_errors=[],
                                             after_errors=[], timed_out=[False, False], inventories=[OPTIONS, OPTIONS]))
        self.upgrade.write_text(json.dumps(self.comparison))
        self.upstream = upstream_rows(self.digest)
        self.report = self.root / "upstream.jsonl"
        self.report.write_bytes(jsonl(random.Random(55).sample(self.upstream, len(self.upstream))))
        (self.root / "native.txt").write_text(
            'Executing tests from //:rjaq_test\n' + "-" * 77 + "\n"
            "ok      rjaq::one\nok      rjaq::two\n2 passed, 0 failed\n")
        (self.root / "differential.txt").write_text(
            "67 differential cases matched stdout, stderr and status (seeds (617, 701, 20261220) and fixed cases)\n")
        self.stream, self.prefix, self.response = scale_text_fixtures()
        self.assertEqual(len(self.stream), 16)
        (self.root / "performance/stream.txt").write_text("".join(reversed(self.stream)))
        (self.root / "performance/response.txt").write_text(self.prefix + repr(self.response) + "\n")
        (self.root / "private.log").write_text("local log")
        self.rows = performance_rows()
        rng = random.Random(26)
        for suite, rows in self.rows.items():
            rng.shuffle(rows)
            (self.root / f"performance/{suite}.jsonl").write_bytes(jsonl(rows))

    def verify(self, revision="abc", *, fresh=False):
        return release.verification(self.root, revision, "def", self.compiler, "v1.2.3",
                                    self.archive, fresh=fresh)

    def test_verification(self):
        self.assertEqual(len({r["suite"] for r in self.upstream}), 16)
        self.assertEqual(len({(r["suite"], r["test"]) for r in self.upstream}), 1078)
        self.assertEqual(len({(r["suite"], r["case"]) for r in self.upstream}), 1528)
        self.assertEqual({name: len(rows) for name, rows in self.rows.items()},
                         dict(budgets=14, summaries=18, traces=24, groups=4))
        self.assertEqual(sum(len(row["samples"]) for rows in self.rows.values() for row in rows), 208)
        self.assertEqual(self.verify(fresh=True), self.digest)
        with zipfile.ZipFile(self.archive) as bundle:
            self.assertEqual(set(bundle.namelist()), {*release.REPORTS, *self.notices, "verified.sha256"})
            self.assertIsNone(bundle.testzip())
            for name in ("native.txt", "differential.txt", "performance/stream.txt", "performance/response.txt"):
                self.assertEqual(bundle.read(name), (self.root / name).read_bytes())
        checksum = release.sha(self.archive)
        self.assertEqual(self.verify(), self.digest)
        self.assertEqual(release.sha(self.archive), checksum)
        with self.assertRaisesRegex(ValueError, "revision"):
            self.verify("other")
        (self.root / "performance/traces.jsonl").write_bytes(jsonl(self.rows["traces"][1:]))
        with self.assertRaisesRegex(ValueError, "incomplete verification results"):
            self.verify()

    def reject_text(self, name, variants):
        path = self.root / name
        original = path.read_bytes()
        for i, data in enumerate(variants):
            with self.subTest(name=name, variant=i):
                path.write_text(data)
                # Match the damaged bytes so the manifest cannot mask a missed validation.
                manifest = release.checksums({n: (self.root / n).read_bytes() for n in release.REPORTS})
                for marker in (manifest, manifest + release.checksums(self.notices)):
                    self.marker.write_bytes(marker)
                    with self.assertRaisesRegex(ValueError, path.name):
                        self.verify()
                    self.assertFalse(self.archive.exists())
                self.archive.write_bytes(b"obsolete archive")
                with self.assertRaisesRegex(ValueError, path.name):
                    self.verify(fresh=True)
                self.assertEqual(self.marker.read_bytes(), b"")
                self.assertFalse(self.archive.exists())
        path.write_bytes(original)

    def test_text_report_framing(self):
        for name in ("native.txt", "differential.txt", "performance/stream.txt", "performance/response.txt"):
            path = self.root / name
            text = path.read_text()
            # Match the damaged bytes on both repack paths as well as a fresh seal.
            self.reject_text(name, [text.replace("\n", sep) for sep in
                                    ("\r", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029")])
            path.write_bytes(text.replace("\n", "\r\n").encode())
        self.assertEqual(release.check_stream((self.root / "performance/stream.txt").read_bytes()), len(self.stream))
        self.verify(fresh=True)
        self.verify()

    def test_native_and_differential_reports(self):
        native = (self.root / "native.txt").read_text()
        self.reject_text("native.txt", [
            "0 passed, 0 failed\n", "267 passed, 1 failed\n", "ok      one\n",
            native.replace("two", "one"), native.replace("ok      rjaq::one\n", ""),
            native.replace("rjaq::one", "\x00"), native.replace("two", "tw\x7fo"),
            native.replace("2 passed", "1 passed"), native.replace("0 failed", "1 failed"),
            native + "2 passed, 0 failed\n", "FAILED rjaq::bad\n" + native,
            native + "interrupted\n",
        ])
        diff = (self.root / "differential.txt").read_text()
        self.reject_text("differential.txt", [
            "passed\n", diff.replace("67", "66"), diff.replace("617", "618"),
            diff + diff, diff + "failed\n", diff[:45],
        ])

    def test_stream_and_response_reports(self):
        rows = self.stream
        stream = "".join(rows)
        self.reject_text("performance/stream.txt", [
            "".join(rows[1:]), rows[1] + "".join(rows[1:]), stream + rows[0],
            stream.replace("1024 MiB", "1 MiB"), stream.replace("8192 rows", "8191 rows"),
            stream.replace("65536 rows, 2.50", "65536 rows, 4.51"), stream[:-9],
            *[stream.replace("2.50", bad, 1) for bad in ("NaN", "inf", "-1.00", "0.00", "8.00")],
        ])
        line = self.prefix + repr(self.response) + "\n"
        self.reject_text("performance/response.txt", [
            "   \n", line + line, line[:-6], line + "failed\n", line.replace("384 MiB", "1 MiB"),
            line.replace("320 MiB", "512 MiB"), line.replace("{", "{'output_bytes': 1, "),
            *[self.prefix + repr(dict(self.response, **change)) + "\n" for change in [
                dict(output_bytes=402653184), dict(limit_bytes=2097152), dict(input_rows=1),
                dict(output_rows=True), dict(peak_bytes=1048577), dict(peak_accumulator_bytes=0),
                dict(materialized=0), dict(merge_passes=1), dict(spill_bytes=0), dict(group_count=2),
                dict(merge_write_bytes=0), dict(peak_merge_bytes=0),
                dict(peak_merge_bytes=0, peak_bytes=self.response["limit_bytes"] - 4),
                dict(merge_write_bytes=self.response["spill_bytes"] + 1),
                dict(peak_group_rows=self.response["input_rows"] + 1),
                *[{key: self.response["peak_bytes"] + 1} for key in (
                    "peak_merge_bytes", "peak_accumulator_bytes", "peak_pipeline_bytes", "peak_output_bytes")],
            ]],
        ])

    def test_direct_merge_io_near_limit(self):
        for spare in (0, 3):
            stats = dict(self.response, peak_bytes=self.response["limit_bytes"] - spare, peak_merge_bytes=0)
            (self.root / "performance/response.txt").write_text(self.prefix + repr(stats) + "\n")
            self.verify(fresh=True)
            self.verify()

    def test_larger_native_inventory_and_independent_peaks(self):
        rows = [f"ok      rjaq::test_{i}\n" for i in range(269)]
        (self.root / "native.txt").write_text("".join(rows) + "269 passed, 0 failed\n")
        # Valid even though the sum of the separate peaks exceeds the budget.
        stats = dict(self.response, peak_output_bytes=self.response["peak_bytes"],
                     merge_write_bytes=self.response["spill_bytes"], peak_group_rows=self.response["input_rows"])
        (self.root / "performance/response.txt").write_text(self.prefix + repr(stats) + "\n")
        self.verify(fresh=True)
        original = self.archive.read_bytes()
        self.verify()
        self.assertEqual(self.archive.read_bytes(), original)

    def test_manifest_and_extracted_repack(self):
        self.verify(fresh=True)
        extracted = self.root / "extracted"
        with zipfile.ZipFile(self.archive) as bundle:
            bundle.extractall(extracted)
        for folder in (self.root, extracted):
            subprocess.run(["sha256sum", "-c", "--quiet", "verified.sha256"], cwd=folder, check=True)
        self.assertIn("  licenses/LICENSE\n", (extracted / "verified.sha256").read_text())
        self.assertEqual((extracted / "licenses/LICENSE").read_bytes(), self.notices["licenses/LICENSE"])
        checksum = release.sha(self.archive)
        self.root = extracted
        self.verify()
        self.assertEqual(release.sha(self.archive), checksum)
        self.notices["licenses/LICENSE"] = b"changed\n"
        with self.assertRaisesRegex(ValueError, "incomplete verification results"):
            self.verify()

    def test_upgrade_inventory_and_results(self):
        self.verify(fresh=True)
        report = self.comparison
        first, *rest = report["cases"]
        for changes in [
            dict(cases=rest), dict(cases=[rest[0], *rest]), dict(cases=[*rest, first]),
            dict(revision="stale"), dict(tree="different"), dict(schema=1), dict(path="/private"),
            dict(before=dict(report["before"], sha256=self.digest)),
            dict(after=dict(report["after"], sha256=self.prior["sha256"])),
            dict(after=dict(report["after"], version="1.2.2")),
            dict(before=dict(report["before"], agent_cli=1)),
            *(dict(cases=[dict(first, **change), *rest]) for change in [
                dict(outcome="fail"), dict(outcome="transition"), dict(outcome="addition"),
                dict(changed=["files"]), dict(timed_out=[0, False]), dict(timed_out=[False, True]),
                dict(before_errors=["stderr"]), dict(after_errors=["status"]),
            ]),
        ]:
            with self.subTest(fields=list(changes)):
                self.upgrade.write_text(json.dumps(dict(report, **changes)))
                with self.assertRaisesRegex(ValueError, "upgrade.json"):
                    self.verify(fresh=True)
                self.assertFalse(self.archive.exists())
                self.assertEqual(self.marker.read_bytes(), b"")
        self.upgrade.write_text('{"tree":"/private",' + json.dumps(report)[1:])
        with self.assertRaisesRegex(ValueError, "upgrade.json duplicate field"):
            self.verify(fresh=True)
        self.upgrade.unlink()
        with self.assertRaisesRegex(FileNotFoundError, "upgrade.json"):
            self.verify(fresh=True)

    def test_upgrade_addition_and_transitions(self):
        for old, new, changes in [
            ("0.16.0", "0.17.0", {"explain": ("addition", ["status", "stdout", "stderr"])}),
            ("0.14.0", "0.15.0", {"dotfile": ("transition", ["files"]),
                                  "in-place-conflict": ("transition", ["status", "stderr", "files"])}),
        ]:
            with self.subTest(old=old):
                release.previous_release.return_value = ("v" + old, release.metadata("v" + old, self.prior["sha256"]))
                report = json.loads(self.upgrade.read_bytes())
                report["schema"] = 2
                report["cases"].pop()
                del report["before"]["discovery"], report["after"]["discovery"]
                report["before"].update(version=old, agent_cli=False)
                report["after"].update(version=new, agent_cli=new == "0.17.0")
                def check():
                    release.check_upgrade(json.dumps(report), "abc", "v" + new, self.digest)
                with self.assertRaisesRegex(ValueError, "upgrade.json"):
                    check()
                for row in report["cases"]:
                    if row["id"] in changes:
                        row["outcome"], row["changed"] = changes[row["id"]]
                check()
                next(r for r in report["cases"] if r["id"] in changes)["changed"] = []
                with self.assertRaisesRegex(ValueError, "upgrade.json"):
                    check()

    def test_first_discovery_inventory(self):
        release.previous_release.return_value = ("v0.17.0", release.metadata("v0.17.0", self.prior["sha256"]))
        report = self.comparison
        report["before"].update(version="0.17.0", discovery=False)
        row = report["cases"][-1]
        row.update(outcome="addition", changed=["inventory"], inventories=[None, OPTIONS])
        self.upgrade.write_text(json.dumps(report))
        self.assertEqual(self.verify(fresh=True), self.digest)
        self.assertEqual(self.verify(), self.digest)
        for change in [dict(outcome="pass"), dict(changed=[]), dict(inventories=[OPTIONS, OPTIONS]),
                       dict(inventories=[None, None])]:
            self.upgrade.write_text(json.dumps(dict(report, cases=[*report["cases"][:-1], dict(row, **change)])))
            with self.assertRaisesRegex(ValueError, "upgrade.json expected discovery"):
                self.verify(fresh=True)

    def test_additive_discovery_inventory(self):
        expanded = discovery.BASE_OPTIONS + ["--z-next"]
        candidate = dict(count=44, sha256="5aa325a0a98e3ba53d89d4ea5b22accbcfe443583f7ec035b1ea864354fae415")
        row = self.comparison["cases"][-1]
        with patch.object(discovery, "OPTIONS", expanded):
            # Stale equal inventories cannot pass for a larger candidate.
            with self.assertRaisesRegex(ValueError, "upgrade.json expected discovery"):
                self.verify(fresh=True)
            row.update(outcome="addition", changed=["inventory"], inventories=[OPTIONS, candidate])
            self.upgrade.write_text(json.dumps(self.comparison))
            self.verify(fresh=True)
            self.verify()
            for inventories in ([candidate, candidate], [candidate, OPTIONS], [OPTIONS, OPTIONS]):
                row.update(inventories=inventories)
                self.upgrade.write_text(json.dumps(self.comparison))
                with self.assertRaisesRegex(ValueError, "upgrade.json expected discovery"):
                    self.verify(fresh=True)
        with patch.object(discovery, "OPTIONS", discovery.BASE_OPTIONS[:-1]):
            with self.assertRaisesRegex(ValueError, "removed option"):
                self.verify(fresh=True)

    def test_discovery_evidence_on_seal_and_repack(self):
        report = self.comparison
        *others, row = report["cases"]
        renamed = dict(OPTIONS, sha256="d" * 64)
        for mutation in [
            dict(cases=others), dict(cases=[*others, row, row]), dict(cases=[*others[:-1], row, row]),
            dict(cases=[row, *others]), dict(schema=2),
            dict(before=dict(report["before"], discovery=1)), dict(after=dict(report["after"], discovery=False)),
            dict(revision="stale"), dict(tree="old"), dict(after=dict(report["after"], sha256=self.prior["sha256"])),
            *(dict(cases=[*others, dict(row, **change)]) for change in [
                dict(id="capabilities"), dict(outcome="addition"), dict(path="/private"),
                dict(timed_out=[0, False]), dict(after_errors=["missing"]), dict(inventories=[OPTIONS]),
                dict(inventories=[None, OPTIONS]), dict(inventories=[OPTIONS, dict(OPTIONS, count=43.0)]),
                dict(inventories=[renamed, renamed]), dict(inventories=[OPTIONS, dict(OPTIONS, names=[])]),
            ]),
        ]:
            with self.subTest(mutation=mutation):
                self.upgrade.write_text(json.dumps(dict(report, **mutation)))
                with self.assertRaisesRegex(ValueError, "upgrade.json"):
                    self.verify(fresh=True)
                self.assertEqual(self.marker.read_bytes(), b"")
                self.assertFalse(self.archive.exists())
                # Even a manifest recomputed for the altered report must fail.
                self.marker.write_bytes(release.checksums({n: (self.root / n).read_bytes() for n in release.REPORTS}))
                with self.assertRaisesRegex(ValueError, "upgrade.json"):
                    self.verify()
                self.assertFalse(self.archive.exists())

    def test_upgrade_repack_and_failed_rerun(self):
        self.verify(fresh=True)
        digest = release.sha(self.upgrade)
        self.upgrade.write_text(json.dumps(dict(self.comparison, tree="stale")))
        with self.assertRaisesRegex(ValueError, "incomplete verification"):
            self.verify()
        self.marker.write_text(self.marker.read_text().replace(digest, release.sha(self.upgrade)))
        with self.assertRaisesRegex(ValueError, "upgrade.json"):
            self.verify()
        self.upgrade.write_text(json.dumps(self.comparison))
        self.verify(fresh=True)
        with patch("subprocess.run"), patch.object(release, "compare_upgrade", side_effect=ValueError("failed replay")):
            with self.assertRaisesRegex(ValueError, "failed replay"):
                release.verify(self.root, "abc", "v1.2.3")
        self.assertFalse(self.upgrade.exists())
        self.assertEqual(self.marker.read_bytes(), b"")
        self.assertFalse(self.archive.exists())

    def test_mismatched_reports(self):
        bench = self.root / "performance/build.txt"
        build = bench.read_text()
        bench.write_text(build.replace(self.digest, "c" * 64))
        with self.assertRaisesRegex(ValueError, "different build"):
            self.verify(fresh=True)

    def reject_upstream(self, data, reason):
        self.report.write_bytes(data)
        with self.assertRaisesRegex(ValueError, reason) as caught:
            self.verify(fresh=True)
        self.assertIn("upstream.jsonl", str(caught.exception))
        self.assertEqual(self.marker.read_bytes(), b"")
        self.assertFalse(self.archive.exists())

    def test_upstream_inventory(self):
        self.verify(fresh=True)
        self.reject_upstream(jsonl([dict(binary_sha256=self.digest, passed=True)]), "line 1.*suite")
        self.reject_upstream(b"", "empty")
        self.reject_upstream(jsonl(self.upstream[:1]) + b"{\n", "line 2.*invalid JSON")
        self.reject_upstream(jsonl([None]), "line 1.*object")
        last = self.upstream[-1]
        self.reject_upstream(jsonl(self.upstream[:-1]), f"{last['suite']}.*missing case {last['case']}")
        subset = [r for r in self.upstream if r["suite"] in inventory.INTEGRATION]
        self.reject_upstream(jsonl(subset), "missing suite")
        first, second, *rest = self.upstream
        self.reject_upstream(jsonl([second, second, *rest]), "line 2.*duplicate case 2")
        self.reject_upstream(jsonl([dict(first, test=second["test"]), second, *rest]),
                             f"{first['suite']}.*expected .* distinct tests")

    def test_upstream_fields(self):
        first, *rest = self.upstream
        tail = jsonl(rest)
        for field, invalid in [
            ("suite", ["unknown", []]),
            ("case", [0, inventory.RELEASE[first["suite"]][1] + 1, True, 1.0, "1"]),
            ("test", ["", "  ", 1]),
            ("revision", ["0" * 40]),
            ("binary_sha256", ["c" * 64]),
            ("passed", [False, "false", 1]),
        ]:
            for value in [None, *invalid]:
                with self.subTest(field=field, value=value):
                    row = first.copy()
                    if value is None:
                        del row[field]
                    else:
                        row[field] = value
                    self.reject_upstream(jsonl([row]) + tail, f"line 1.*{field}")

    def test_upstream_repack(self):
        self.verify(fresh=True)
        self.archive = self.root / "repacked.zip"
        digest = release.sha(self.report)
        self.report.write_bytes(jsonl(self.upstream[:-1]))
        with self.assertRaisesRegex(ValueError, "incomplete verification results"):
            self.verify()
        # A matching manifest alone cannot certify an incomplete run.
        self.marker.write_text(self.marker.read_text().replace(digest, release.sha(self.report)))
        with self.assertRaisesRegex(ValueError, "upstream.jsonl.*missing case"):
            self.verify()
        self.assertFalse(self.archive.exists())

    def reject(self, suite, rows, reason, identity):
        name = f"performance/{suite}.jsonl"
        path = self.root / name
        path.write_bytes(jsonl(rows))
        try:
            with self.assertRaisesRegex(ValueError, reason) as caught:
                self.verify(fresh=True)
            self.assertIn(name, str(caught.exception))
            self.assertIn(identity, str(caught.exception))
            self.assertEqual(self.marker.read_bytes(), b"")
            self.assertFalse(self.archive.exists())
        finally:
            path.write_bytes(jsonl(self.rows[suite]))

    def test_missing_workloads(self):
        # Start with a real success marker and archive, then lose a complete pair.
        self.verify(fresh=True)
        budgets = self.rows["budgets"]
        self.reject("budgets", [r for r in budgets if r["case"] != "regroup"], "missing", "regroup")
        traces = self.rows["traces"]
        self.reject("traces", traces[1:], "missing", traces[0]["case"])
        groups = self.rows["groups"]
        self.reject("groups", [r for r in groups if r["query"].endswith("length")], "missing", "max_by(.seq)")

    def test_duplicate_and_unexpected_workloads(self):
        for suite, rows in self.rows.items():
            key = "query" if suite == "groups" else "case"
            with self.subTest(suite=suite):
                self.reject(suite, rows + [rows[0]], "duplicate", rows[0][key])
                changed = [dict(r, **{key: "dummy"}) if r[key] == rows[0][key] else r for r in rows]
                self.reject(suite, changed, "unexpected", "dummy")
        for suite, field, value in [("groups", "max_group_bytes", 1024), ("groups", "groups", 42),
                                    ("groups", "query", []), ("summaries", "version", "rjaq 0.0.1"),
                                    ("budgets", "program", "unknown")]:
            with self.subTest(field=field):
                first, *rest = self.rows[suite]
                self.reject(suite, [dict(first, **{field: value}), *rest], "unexpected", str(value))

    def test_malformed_rows(self):
        for line in [b"{", b"null", b"[]"]:
            with self.subTest(line=line):
                path = self.root / "performance/groups.jsonl"
                path.write_bytes(jsonl(self.rows["groups"][:1]) + line + b"\n")
                with self.assertRaisesRegex(ValueError, "performance/groups.jsonl line 2"):
                    self.verify(fresh=True)

    def test_measurement_consistency(self):
        self.assertEqual(self.verify(fresh=True), self.digest)
        for suite, rows in self.rows.items():
            first, *rest = rows
            identity = first["query" if suite == "groups" else "case"]
            for field in ("bytes", "ms", "peak_MiB", "samples", "throughput_MiB_s"):
                with self.subTest(suite=suite, missing=field):
                    changed = first.copy()
                    del changed[field]
                    self.reject(suite, [changed, *rest], field, identity)

            # Changing the slow sample's time leaves both medians intact.
            (elapsed, rss), *tail = first["samples"]
            for change, reason in [
                (dict(ms=99999), "invalid ms"),
                (dict(peak_MiB=first["peak_MiB"] + 0.0001), "peak_MiB"),
                (dict(bytes=2 << 20), "throughput_MiB_s.*bytes"),
                (dict(throughput_MiB_s=[51, *first["throughput_MiB_s"][1:]]), "throughput_MiB_s"),
                (dict(throughput_MiB_s=first["throughput_MiB_s"][::-1]), "throughput_MiB_s"),
                (dict(samples=[[elapsed + 1, rss], *tail]), "throughput_MiB_s"),
                (dict(samples=[[elapsed, rss + 1], *tail]), "peak_MiB"),
            ]:
                with self.subTest(suite=suite, change=change):
                    self.reject(suite, [dict(first, **change), *rest], reason, identity)

    def test_zero_rates_and_numeric_types(self):
        # One byte over two milliseconds rounds to zero MiB/s. Make booleans
        # equal to the expected numbers so equality alone cannot pass this test.
        rows = self.rows["groups"]
        rows[0].update(bytes=1, samples=[[1, 0], [2, 0], [1, 0]], ms=1, peak_MiB=0,
                       throughput_MiB_s=[0.001, 0, 0.001])
        rows[1].update(bytes=0, throughput_MiB_s=[0, 0, 0])
        (self.root / "performance/groups.jsonl").write_bytes(jsonl(rows))
        self.assertEqual(self.verify(fresh=True), self.digest)
        first, *rest = rows
        for field, value in [
            ("bytes", True), ("bytes", 1.0), ("bytes", -1),
            ("ms", True), ("peak_MiB", False), ("throughput_MiB_s", [0.001, False, 0.001]),
        ]:
            with self.subTest(field=field, value=value):
                self.reject("groups", [dict(first, **{field: value}), *rest], field, first["query"])

    def test_measurement_repack(self):
        self.verify(fresh=True)
        self.archive = self.root / "repacked.zip"
        path = self.root / "performance/groups.jsonl"
        digest = release.sha(path)
        first, *rest = self.rows["groups"]
        path.write_bytes(jsonl([dict(first, ms=10.125), *rest]))
        self.marker.write_text(self.marker.read_text().replace(digest, release.sha(path)))
        with self.assertRaisesRegex(ValueError, "performance/groups.jsonl.*invalid ms"):
            self.verify()
        self.assertFalse(self.archive.exists())

    def test_invalid_measurements(self):
        first, *rest = self.rows["summaries"]
        rates = first["throughput_MiB_s"]
        for change, reason in [
            (dict(bytes=10 ** 400), "overflow.*bytes"),
            (dict(samples=[[1, 0]] * 2, throughput_MiB_s=[0] * 2), "expected 3 samples"),
            (dict(samples=[[1, 0]] * 4, throughput_MiB_s=[0] * 4), "expected 3 samples"),
            (dict(throughput_MiB_s=[1]), "throughput"),
            (dict(samples=None), "samples"),
            (dict(samples=[[1]] * 3), "sample"),
            (dict(samples=[["1", 2]] * 3), "elapsed"),
            (dict(samples=[[True, 2]] * 3), "elapsed"),
            (dict(samples=[[0, 1]] * 3), "elapsed"),
            (dict(samples=[[float("nan"), 1]] * 3), "elapsed"),
            (dict(samples=[[1, -1]] * 3), "RSS"),
            (dict(samples=[[1, False]] * 3), "RSS"),
            (dict(samples=[[1, float("inf")]] * 3), "RSS"),
            (dict(throughput_MiB_s=[*rates[:-1], -1]), "throughput"),
            (dict(throughput_MiB_s=[*rates[:-1], float("nan")]), "throughput"),
            (dict(throughput_MiB_s=[*rates[:-1], True]), "throughput"),
            (dict(group_stats=dict(spill_bytes=0)), "merge_passes"),
            (dict(group_stats=dict(spill_bytes=-1, merge_passes=0)), "spill_bytes"),
            (dict(group_stats=dict(spill_bytes=0, merge_passes=False)), "merge_passes"),
            (dict(ms=float("inf")), "invalid ms"),
            (dict(peak_MiB=-1), "peak_MiB"),
        ]:
            with self.subTest(change=change):
                self.reject("summaries", [dict(first, **change), *rest], reason, first["case"])


class ScaleJobChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="scale job ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in ("scripts", "tests", "bazel-bin", "scratch"):
            (self.root / name).mkdir()
        for name in ("ci.sh", "ci_scale.py", "run-scale.sh"):
            path = Path("scripts") / name
            (self.root / path).write_bytes((ROOT / path).read_bytes())
        for name in ("scripts/setup.sh", "scripts/test.sh", "bazel"):
            self.tool(name, "exit 0")
        self.tool("bazel-bin/rjaq", "echo rjaq 1.2.3")
        for name in ("rjaq", "rjaq_test_harness"):
            path = self.root / "bazel-bin" / name
            if not path.exists():
                path.touch()
            path.with_suffix(".verdict").write_bytes(path.read_bytes())
        for name in ("differential", "planner", "upgrade"):
            (self.root / f"tests/{name}.py").write_text(f"print('{name}')\n")
        self.tool("control", "echo control >> calls\necho rjaq 0.10.0")
        # Only replace the pinned digest in this isolated copy. Use real sha256sum.
        script = self.root / "scripts/run-scale.sh"
        pin = "1028b81393102d1bf1f898051d6f87b562ed7cc03b77ec49756700eb61f3ad64"
        self.assertEqual(script.read_text().count(pin), 1)
        script.write_text(script.read_text().replace(pin, release.sha(self.root / "control")))
        for name in ("tests/stream_scale.py", "tests/group_response.py", "tests/group_scale.py", "scripts/bench-ai.py"):
            (self.root / name).write_text(r"""
import os, sys
from pathlib import Path
stage = Path(sys.argv[0]).stem
if stage == "bench-ai":
    stage = next(name for flag, name in [("--budget-suite", "budgets"), ("--summary-scale", "summaries"),
                                         ("--trace-scale", "traces")] if flag in sys.argv)
    assert sys.argv[-2:] == ["--repeat", "5" if stage == "budgets" else "3"]
    assert sys.argv[1:5] == ["--rjaq", "bazel-bin/rjaq", "--before", str(Path("control").resolve())]
else:
    assert sys.argv[1] == "bazel-bin/rjaq"
with open("calls", "a") as out:
    print(stage, file=out)
if stage == "stream_scale":
    print(Path("stream").read_text(), end="")
elif stage == "group_response":
    if os.environ["FAIL"] == "driver":
        sys.exit(19)
    print(Path("response").read_text(), end="")
else:
    if stage == "traces" and os.environ["FAIL"] == "missing":
        (Path(os.environ["TMPDIR"]) / "budgets.jsonl").unlink()
    print(Path("groups" if stage == "group_scale" else stage).read_text(), end="")
""")

    def tool(self, name, code):
        path = self.root / name
        path.write_text("#!/bin/sh\n" + code + "\n")
        path.chmod(0o755)

    def run_core(self, enabled=True, fail=""):
        streams, prefix, stats = scale_text_fixtures()
        if fail == "small":
            streams = [line.replace("1024 MiB", "1 MiB") for line in streams]
        if fail == "query":
            streams[0] = streams[0].replace("$r.n", "$r.wrong")
        separators = {"fs": "\x1c", "vt": "\v", "unicode": "\u2028", "crlf": "\r\n"}
        (self.root / "stream").write_text("".join(streams).replace("\n", separators.get(fail, "\n")))
        (self.root / "response").write_text(prefix + ("{" if fail == "truncated" else repr(stats)) + "\n")
        rows = performance_rows()
        if fail == "sample":
            rows["traces"][0]["samples"].pop()
        for name, data in rows.items():
            (self.root / name).write_bytes(jsonl(data))
        scratch = self.root / "scratch"
        env = dict(os.environ, HOME=str(self.root), PATH=f"{self.root}:{os.environ['PATH']}",
                   TMPDIR=str(scratch), PYTHONPATH=str(ROOT / "scripts"), FAIL=fail,
                   RJAQ_BASELINE=str(self.root / "control"))
        for key in ("RJAQ_CI_SCALE", "RJAQ_CI_FORWARD", "RJAQ_CI_UPSTREAM"):
            env.pop(key, None)
        if enabled:
            env["RJAQ_CI_SCALE"] = "1"
        calls = self.root / "calls"
        calls.write_text("")
        p = subprocess.run(["bash", "scripts/ci.sh", "core"], cwd=self.root, env=env,
                           capture_output=True, text=True, timeout=15)
        self.assertEqual(list(scratch.iterdir()), [])
        self.assertFalse(list(self.root.rglob("verified.sha256")))
        self.assertFalse(list(self.root.rglob("verification.zip")))
        return p, calls.read_text().splitlines()

    def test_scale_dispatch(self):
        p, calls = self.run_core(enabled=False)
        self.assertEqual((p.returncode, calls), (0, []), p.stderr)
        p, calls = self.run_core()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(calls, ["control", "stream_scale", "group_response", "group_scale",
                                 "budgets", "summaries", "traces"])
        self.assertIn("Verified 16 stream scenarios, one response, 60 records and 208 samples", p.stdout)

    def test_scale_stream_framing(self):
        p, _ = self.run_core(fail="crlf")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Verified 16 stream scenarios, one response, 60 records and 208 samples", p.stdout)
        for separator in ("fs", "vt", "unicode"):
            with self.subTest(separator=separator):
                p, _ = self.run_core(fail=separator)
                self.assertNotEqual(p.returncode, 0)
                self.assertIn("stream.txt invalid line separator", p.stderr)
                self.assertNotIn("Verified ", p.stdout)

    def test_scale_failures(self):
        p, calls = self.run_core(fail="driver")
        self.assertEqual((p.returncode, calls), (19, ["control", "stream_scale", "group_response"]))
        self.assertNotIn("differential", p.stdout)
        for fail, reason in (("missing", "budgets.jsonl"), ("sample", "expected 3 samples"),
                             ("small", "stream.txt"), ("query", "stream.txt"), ("truncated", "response.txt")):
            p, _ = self.run_core(fail=fail)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn(reason, p.stderr)
        self.tool("control", "echo damaged >> calls")
        p, calls = self.run_core()
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
