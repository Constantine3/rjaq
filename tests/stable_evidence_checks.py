"""Synthetic trials for the offline comparison reader. Never use these numbers in documentation."""

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import stable_evidence as evidence
import stable_trials as runner


def fixture(root):
    """A complete synthetic public receipt, tool lock and raw row inventory."""
    (root / "Formula").mkdir()
    (root / "src").mkdir()
    (root / "docs/benchmarks").mkdir(parents=True)
    (root / "src/main.rt").write_text('    println!("rjaq 1.2.3");\n')
    base = evidence.REPO + "/releases/download/v1.2.3/"
    url = base + evidence.ASSET
    binary = evidence.sha(b"example release")
    formula = f'  url "{url}", using: :nounzip\n  version "1.2.3"\n  sha256 "{binary}"\n'.encode()
    (root / "Formula/rjaq.rb").write_bytes(formula)
    sums = evidence.sha(f"{binary}  {evidence.ASSET}\n".encode())
    assets = [dict(name=n, browser_download_url=base + n, digest="sha256:" + h)
              for n, h in ((evidence.ASSET, binary), ("SHA256SUMS", sums))]
    release = dict(tag_name="v1.2.3", draft=False, prerelease=False, published_at="2025-01-01T05:00:00Z",
                   assets=assets, revision="e" * 40)
    header = dict(schema=1, cpu="AMD EPYC", platform="Linux x86-64", cores=8, channel="stable",
                  cpus=list(range(8)), seed=evidence.SEED,
                  date="2025-01-02", formula_sha256=evidence.sha(formula), release=release)
    tools = {}
    for name in evidence.CLI + evidence.NATIVE:
        tool = dict(build="example", version="1.2.3", source="https://example.org/" + name,
                    url="https://example.org/download/" + name, sha256=evidence.sha(name.encode()), files={})
        if name in ("qj", "qsv"):
            tool.update(loader=True, files={"loader": evidence.sha(b"loader")})
        if name not in evidence.CLI:
            tool["queries"] = {k: dict(reason="no-query") for k in evidence.WORKLOADS}
            tool["queries"]["projection"] = dict(args=["--field", "usage.total_tokens", "events.jsonl"])
        tools[name] = tool
    tools["rjaq"].update(build="release", source=evidence.REPO, url=url, sha256=binary)
    tools["qsv"]["queries"]["projection"].update(framing="native", output=evidence.sha(b"other framing"))
    rows = []
    for group, key, transport, cores, names in evidence.schedule(tools):
        for name in names:
            spec = evidence.task(group, key, transport, cores, name, tools[name])
            trials = [] if spec["args"] is None else [
                dict(round=n, wall_ns=(n or 999) * 1_000_000, peak_kib=2048 + n, exit=0, timeout=False, memory_limit=False,
                     stdout=spec["expected_sha256"], stderr=evidence.sha(b"")) for n in range(6)]
            rows.append(evidence.record(spec, trials))
    (root / "scripts").mkdir()
    (root / "scripts/stable-peers.sha256").write_text(evidence.peer_digest(tools) + "\n")
    (root / "docs" / evidence.TOOLS).write_text(json.dumps({k: v for k, v in tools.items() if k != "rjaq"}))
    return header, tools, rows


class Comparison(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.record = fixture(self.root)

    def write(self, header, tools, rows, *, rebind=True):
        docs = self.root / "docs"
        inventory = json.dumps({k: v for k, v in tools.items() if k != "rjaq"}).encode()
        if rebind:
            # Keep negative tests exercising the underlying semantic checks.
            rows = copy.deepcopy(rows)
            for row in rows:
                row.pop("row_sha256", None)
                row["row_sha256"] = evidence.fingerprint(row)
        raw = b"".join(json.dumps(row).encode() + b"\n" for row in rows)
        # Rebind container checksums so tests also exercise independent semantic checks.
        (docs / evidence.MANIFEST).write_text(json.dumps(dict(header, rjaq=tools["rjaq"], raw_sha256=evidence.sha(raw),
                                                             tools_sha256=evidence.sha(inventory))))
        (docs / evidence.RUN_LOCK).write_text(evidence.sha((docs / evidence.MANIFEST).read_bytes()) + "\n")
        (docs / evidence.RAW).write_bytes(raw)
        (docs / evidence.TOOLS).write_bytes(inventory)

    def read(self):
        return evidence.load_comparison(self.root)

    def test_complete_and_missing(self):
        self.assertIsNone(self.read())
        self.write(*self.record)
        data = self.read()
        self.assertEqual(data["highlight"], "swe-outcomes")
        self.assertEqual(len(data["groups"]), 12)
        row = data["groups"][0]["rows"][0]
        self.assertEqual((row["ms"], row["mib"]), (3, 2051 / 1024))
        self.assertEqual(row["ranges"], {"ms": (1, 5), "mib": (2049 / 1024, 2053 / 1024)})
        controls = {g["id"]: {r["tool"]: r for r in g["rows"]} for g in data["groups"]}
        self.assertEqual(controls["projection-native"]["qsv"]["detail"], evidence.REASONS["native"])
        self.assertEqual(controls["wide-native"]["qsv"]["status"], "excluded")
        raw = self.root / "docs" / evidence.RAW
        with raw.open("ab") as file:
            file.write(b"\n")
        with self.assertRaises(ValueError):
            self.read()
        raw.unlink()
        with self.assertRaises(ValueError):
            self.read()

    def test_mixed_samples_with_identical_output(self):
        header, tools, rows = self.record
        first, second = rows[:2]
        self.assertEqual(first["expected_sha256"], second["expected_sha256"])
        second["samples"][3]["peak_kib"] += 100
        second.pop("row_sha256")
        second["row_sha256"] = evidence.fingerprint(second)
        self.write(header, tools, rows, rebind=False)
        self.read()
        first["samples"], second["samples"] = second["samples"], first["samples"]
        self.write(header, tools, rows, rebind=False)
        with self.assertRaisesRegex(ValueError, "changed trial record"):
            self.read()

    def test_run_review_covers_rebound_samples_and_metadata(self):
        lock = self.root / "docs" / evidence.RUN_LOCK
        lock.write_text("a" * 64 + "\n")
        with self.assertRaisesRegex(ValueError, "without a comparison"):
            self.read()
        self.write(*self.record)
        approved = lock.read_bytes()
        lock.unlink()
        with self.assertRaisesRegex(ValueError, "unreviewed comparison manifest"):
            self.read()
        for change in (lambda h, t, r: h["release"].update(revision="1" * 40),
                       lambda h, t, r: r[0]["samples"][3].update(peak_kib=1)):
            altered = copy.deepcopy(self.record)
            change(*altered)
            self.write(*altered)
            lock.write_bytes(approved)
            with self.assertRaisesRegex(ValueError, "unreviewed comparison manifest"):
                self.read()

    def test_even_a_reviewed_command_cannot_hide_a_tool_by_changing_the_input_mode(self):
        header, tools, rows = self.record
        tools["qsv"]["queries"]["projection"]["input"] = "stdin"
        (self.root / "scripts/stable-peers.sha256").write_text(evidence.peer_digest(tools) + "\n")
        self.write(*self.record)
        with self.assertRaisesRegex(ValueError, "input mode"):
            self.read()

    def test_candidate_lacks_highlight(self):
        header, tools, rows = self.record
        header.update(channel="candidate", release=None)
        tools["rjaq"].update(url=evidence.REPO + "/tree/" + "c" * 40, build="candidate")
        for row in rows:
            if row["tool"] == "rjaq":
                row["identity"] = evidence.fingerprint(tools["rjaq"])
        self.write(*self.record)
        self.assertIsNone(self.read()["highlight"])
        header["channel"] = "stable"
        self.write(*self.record)
        with self.assertRaises(ValueError):
            self.read()

    def test_invalid_evidence(self):
        for change in (
            lambda h, t, r: h.update(date="yesterday"),
            lambda h, t, r: h.update(date="9999-12-31"),
            lambda h, t, r: h.pop("seed"),
            lambda h, t, r: h.update(seed=1234),
            lambda h, t, r: h.pop("cpus"),
            lambda h, t, r: h.update(cpus=[0] * 8),
            lambda h, t, r: h["cpus"].reverse(),
            lambda h, t, r: h["cpus"].__setitem__(0, False),
            lambda h, t, r: h["cpus"].__setitem__(0, -1),
            lambda h, t, r: h.update(cores=1),
            lambda h, t, r: h.update(cores=8.0),
            lambda h, t, r: h["release"].update(revision="0" * 40),
            lambda h, t, r: h["release"].update(tag_name="latest"),
            lambda h, t, r: h["release"].update(published_at="2025-01-03T00:00:00Z"),
            lambda h, t, r: h["release"].update(prerelease=True),
            lambda h, t, r: h["release"]["assets"][1].update(digest="sha256:" + "e" * 64),
            lambda h, t, r: h["release"]["assets"][0].update(browser_download_url="https://example.org/other"),
            lambda h, t, r: t["rjaq"].update(build="source"),
            lambda h, t, r: t["rjaq"].update(files=False),
            lambda h, t, r: r[0]["samples"][1].update(tool="jaq"),
            lambda h, t, r: h["release"].update(extra=float("nan")),
            lambda h, t, r: t["rjaq"].update(sha256="d" * 64),
            lambda h, t, r: t["qj"]["files"].clear(),
            lambda h, t, r: t["jaq"].update(sha256="a" * 64),
            lambda h, t, r: t["duckdb"]["queries"]["projection"].update(args=["other"]),
            lambda h, t, r: t.pop("zq"),
            lambda h, t, r: r.pop(),
            lambda h, t, r: r.append(r[0]),
            lambda h, t, r: r[0].update(args=["-c", "."]),
            lambda h, t, r: r[0].update(records=3012),
            lambda h, t, r: r[0].update(transport="pipe"),
            lambda h, t, r: r[0].update(expected_sha256="f" * 64),
            lambda h, t, r: r[0]["samples"].clear(),
            lambda h, t, r: r[0]["samples"][0].update(round=1),
            lambda h, t, r: r[0]["samples"][2].update(stdout="b" * 64),
            lambda h, t, r: r[0]["samples"][2].update(wall_ns=True),
            lambda h, t, r: r[1]["samples"][0].update(wall_ns=120_000_000_001),
            lambda h, t, r: r[1]["samples"][0].update(peak_kib=None),
            lambda h, t, r: r[1]["samples"][2].update(peak_kib=evidence.MAX_KIB + 1),
            lambda h, t, r: r[1]["samples"][2].update(memory_limit=True),
            lambda h, t, r: r[1]["samples"][2].update(memory_limit=True, peak_kib=None),
            lambda h, t, r: r[1]["samples"][2].update(timeout=True),
            lambda h, t, r: r[1]["samples"][2].update(timeout=True, peak_kib=None, exit=-9),
            lambda h, t, r: r[1]["samples"][2].update(wall_ns=evidence.WALL_NS + 1),
            lambda h, t, r: r[1]["samples"][0].update(memory_limit=True, timeout=True),
            lambda h, t, r: r[0]["samples"][2].update(peak_kib=-1),
        ):
            record = copy.deepcopy(self.record)
            change(*record)
            with self.subTest(line=change.__code__.co_firstlineno), self.assertRaises(ValueError):
                self.write(*record)
                self.read()

    def test_rewriting_trials_and_their_inline_oracle_cannot_approve_another_query(self):
        for change in ("command", "framing", "loader"):
            header, tools, rows = copy.deepcopy(self.record)
            query = tools["duckdb"]["queries"]["projection"]
            primary = next(r for r in rows if r["group"] == "projection-native" and r["tool"] == "duckdb")
            if change == "loader":
                del tools["qj"]["loader"]
                del tools["qj"]["files"]["loader"]
            if change == "command":
                query["args"] = primary["args"] = ["--help"]
            if change == "framing":
                query["framing"] = "native"
                query["output"] = primary["expected_sha256"] = evidence.sha(b"unrelated")
                for trial in primary["samples"]:
                    trial["stdout"] = query["output"]
            for row in rows:
                row["identity"] = evidence.fingerprint(tools[row["tool"]])
            self.write(header, tools, rows)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "unreviewed comparison"):
                self.read()

    def test_unsupported_or_inexact_results_are_not_ranked(self):
        rows = self.record[2]
        rows[1]["samples"][0].update(timeout=True, exit=-9, peak_kib=None, wall_ns=120_000_000_001)
        rows[4]["samples"][0].update(memory_limit=True, exit=-9, peak_kib=None)
        rows[2]["samples"][2]["exit"] = 139
        rows[3]["samples"][-1]["stdout"] = evidence.sha(b"reordered keys")
        self.write(*self.record)
        group = self.read()["groups"][0]["rows"]
        self.assertEqual(group[4]["detail"], evidence.REASONS["memory"])
        self.assertIsNone(group[4]["mib"])
        reported = group[1:4]
        self.assertEqual([r["status"] for r in reported], ["failed", "failed", "mismatch"])
        self.assertTrue(all(r["ms"] is None and r["mib"] is None for r in reported))

    def test_late_mismatch_does_not_hide_limits(self):
        samples = self.record[2][1]["samples"]
        samples[0].update(memory_limit=True, peak_kib=evidence.MAX_KIB + 1)
        samples[1].update(timeout=True, peak_kib=None, wall_ns=evidence.WALL_NS + 1)
        samples[2].update(exit=1)
        samples[-1].update(stdout=evidence.sha(b"wrong"))
        self.write(*self.record)
        result = self.read()["groups"][0]["rows"][1]
        self.assertEqual(result["status"], "failed")
        for k in ("memory", "timeout", "failed", "mismatch"):
            for i, label in enumerate(evidence.REASONS[k]):
                self.assertIn(label, result["detail"][i])
        self.assertIsNone(result["ms"])
        self.assertIsNone(result["mib"])

    def test_same_version_wrong_formula_or_cli(self):
        for path, old, new in [
            ("Formula/rjaq.rb", "/download/", "/elsewhere/"),
            ("Formula/rjaq.rb", 'sha256 "', 'sha256 "e'),
            ("src/main.rt", "1.2.3", "1.2.4"),
        ]:
            file = self.root / path
            before = file.read_text()
            file.write_text(before.replace(old, new))
            self.record[0]["formula_sha256"] = evidence.sha((self.root / "Formula/rjaq.rb").read_bytes())
            self.write(*self.record)
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.read()
            file.write_text(before)

    def test_reviewed_peers_and_exclusion_controls(self):
        root = Path(__file__).resolve().parents[1]
        live = evidence.read_json((root / "docs" / evidence.TOOLS).read_bytes())
        evidence.check_peers(root, live)
        incomplete = {k: v for k, v in live.items() if k != "logq"}
        with self.assertRaisesRegex(ValueError, "unreviewed comparison"):
            evidence.check_peers(root, incomplete)
        schedule = list(evidence.schedule(live))
        self.assertEqual((len(schedule), sum(len(g[-1]) for g in schedule)), (17, 180))
        self.assertEqual([(group, mode) for group, _, mode, _, names in schedule if "super" in names],
                         [(key + "-native", "file") for key in evidence.WORKLOADS])
        for query in live["super"]["queries"].values():
            self.assertNotIn("reason", query)
            self.assertEqual(query["args"][:4], ["-i", "json", "-j", "-c"])
            self.assertEqual(query["args"][-1], "{input}")
        for name, included in (("logq", set(evidence.WORKLOADS)),
                               ("sq", {"swe-outcomes", "projection", "wide"}), ("jdx", {"wide"})):
            queries = live[name]["queries"]
            self.assertEqual({key for key, q in queries.items() if "reason" not in q}, included)
            for key in set(queries) - included:
                control = queries[key]["control"]
                self.assertEqual(control["status"], queries[key]["reason"])
                self.assertEqual(evidence.sha(control["fixture_utf8"].encode()), control["source_sha256"])
                self.assertEqual(evidence.sha(control["expected_utf8"].encode()), control["canonical_sha256"])

    def test_survey_loader_and_query_types(self):
        tools = copy.deepcopy(self.record[1])
        del tools["rjaq"]
        tools["jdx"] = copy.deepcopy(tools["qsv"])
        lock = self.root / "scripts/stable-peers.sha256"
        lock.write_text(evidence.peer_digest(tools) + "\n")
        evidence.check_peers(self.root, tools)
        for change in (lambda tool: tool.update(loader=1),
                       lambda tool: tool.pop("loader"),
                       lambda tool: tool["files"].pop("loader"),
                       lambda tool: tool["queries"]["projection"].update(args=[True]),
                       lambda tool: tool["queries"]["wide"].update(args="--non-interactive")):
            bad = copy.deepcopy(tools)
            change(bad["jdx"])
            lock.write_text(evidence.peer_digest(bad) + "\n")
            with self.subTest(line=change.__code__.co_firstlineno), self.assertRaises(ValueError):
                evidence.check_peers(self.root, bad)

    def test_every_program_and_explicit_loader(self):
        tools = self.record[1]
        paths = {}
        for name in tools:
            program = self.root / name
            program.write_bytes(b"example release" if name == "rjaq" else name.encode())
            paths[name] = dict(program=program)
            if tools[name]["files"]:
                loader = self.root / (name + "-ld")
                loader.write_bytes(b"loader")
                paths[name]["loader"] = loader
        evidence.check_programs(tools, paths)
        for name, files in paths.items():
            for role, path in files.items():
                original = path.read_bytes()
                path.write_bytes(b"same version, different bytes")
                with self.subTest(name=name, role=role), self.assertRaises(ValueError):
                    evidence.check_programs(tools, paths)
                path.write_bytes(original)


class Runner(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.work = Path(directory.name)

    def test_jdx_and_qsv_use_the_complete_pinned_library_set(self):
        paths = {key: self.work / key for key in ("program", "loader", "libc")}
        for path in paths.values():
            path.touch()
        tool = {"files": {"loader": "a", "libc": "b"}}
        for name, dirs in (("qj", str(self.work)), ("qsv", f"{self.work}:/usr/lib64"),
                           ("jdx", f"{self.work}:/usr/lib64")):
            with self.subTest(name=name), mock.patch.object(runner.subprocess, "run") as run:
                probe = run.return_value
                probe.returncode, probe.stderr = 0, b""
                probe.stdout = b"".join(f"{k} => {paths[k]} (0xab)\n".encode() for k in tool["files"])
                expected = [str(paths["loader"]), "--library-path", dirs]
                self.assertEqual(runner.prefix(name, tool, paths, self.work), [*expected, str(paths["program"])])
                self.assertEqual(run.call_args.args[0], [*expected, "--list", paths["program"]])
                probe.stdout = f"libc => {paths['libc']} (0xab)\n".encode()
                with self.assertRaises(ValueError):
                    runner.prefix(name, tool, paths, self.work)

    def test_public_cache_and_prepared_traces(self):
        src = self.work / "published"
        src.mkdir()
        (src / "bfcl.jsonl").write_bytes(b"tasks")
        for cached in (False, True):
            work = self.work / str(cached)
            work.mkdir()
            if cached:
                (src / "traces.jsonl").write_bytes(b"traces")

            def convert(directory, root, download, compact):
                self.assertEqual((directory, root, download), (src, work, False))
                self.assertEqual(compact({"x": 1}), b'{"x":1}\n')
                (root / "traces.jsonl").write_bytes(b"traces")

            with mock.patch("public_data.fixtures", side_effect=convert) as generate:
                runner.public_inputs(src, work)
                self.assertEqual(generate.call_count, int(not cached))
            self.assertEqual((work / "bfcl.jsonl").read_bytes(), b"tasks")
            self.assertEqual((work / "traces.jsonl").read_bytes(), b"traces")

    def test_private_wheel_tree_isolated_from_local_imports(self):
        paths = {}
        site = self.work / "site"
        for stem, members in (
                ("polars", {"polars_init": "polars/__init__.py", "helper": "polars/io/ndjson.py"}),
                ("runtime", {"runtime_init": "runtime/__init__.py", "program": "runtime/native.so"})):
            paths[stem + "_wheel"] = self.work / (stem + ".whl")
            with zipfile.ZipFile(paths[stem + "_wheel"], "w") as archive:
                for role, name in members.items():
                    paths[role] = site / name
                    paths[role].parent.mkdir(parents=True, exist_ok=True)
                    paths[role].write_bytes(role.encode())
                    archive.writestr(name, role.encode())
        paths["helper"].write_bytes(b"stale")
        (site / "unrelated.py").touch()
        root = runner.polars_root(paths, self.work)
        self.assertEqual((root / "polars/io/ndjson.py").read_bytes(), b"helper")
        self.assertFalse((root / "unrelated.py").exists())
        paths["program"].write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "wheel differs"):
            runner.polars_root(paths, site)
        with zipfile.ZipFile(paths["polars_wheel"], "a") as archive:
            archive.writestr("../outside", b"escape")
        newer = self.work / "next"
        newer.mkdir()
        with self.assertRaisesRegex(ValueError, "unsafe wheel"):
            runner.polars_root(paths, newer)
        self.assertFalse((newer / "outside").exists())

    def test_binary_version_is_observed(self):
        with mock.patch("stable_trials.subprocess.run") as check:
            response = check.return_value
            response.returncode, response.stdout, response.stderr = 0, b"rjaq 1.2.3\n", b""
            runner.check_version("path", "1.2.3", self.work)
            self.assertEqual(check.call_args.args[0], ["path", "--version"])
            with self.assertRaisesRegex(ValueError, "unexpected rjaq"):
                runner.check_version("path", "1.2.4", self.work)

    @unittest.skipUnless(sys.platform == "linux", "Linux comparison runner")
    def test_regular_file_pipe_and_peak_limit(self):
        src = self.work / "input"
        src.write_bytes(b"42\n")
        for transport in ("stdin-file", "pipe", "file"):
            with self.subTest(transport=transport):
                code = ("print(open('input').read().strip())" if transport == "file"
                        else "import sys; print(sys.stdin.read().strip())")
                cmd = [sys.executable, "-BIS", "-c", code]
                result = runner.trial(cmd, src, transport, self.work, 0)
                self.assertEqual((result["exit"], result["stdout"], result["stderr"]),
                                 (0, evidence.sha(b"42\n"), evidence.sha(b"")))
                self.assertGreater(result["peak_kib"], 0)
                self.assertFalse(result["timeout"] or result["memory_limit"])
        with mock.patch.object(runner, "MAX_KIB", 1):
            self.assertTrue(runner.trial(cmd, src, "file", self.work, 0)["memory_limit"])


if __name__ == "__main__":
    unittest.main()
