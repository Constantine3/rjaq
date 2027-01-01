"""Offline rendering checks on both sides of the verified comparison interface."""

from contextlib import redirect_stdout
from io import StringIO
import json
from math import log
import os
from pathlib import Path
import runpy
import shutil
from statistics import median
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import benchmark_latency
import stable_report
from stable_evidence import CLI, TOOLS, WORKLOADS, read_comparison
from stable_evidence_checks import fixture as recorded_fixture


def fixture(directory=benchmark_latency.LEGACY):
    # Display-only data. No published artifact, installer or benchmark is needed.
    rows = [
        dict(tool="rjaq", ms=21.25, mib=3.125, status="verified", detail=["Verified", "已核验"]),
        dict(tool="fast", ms=15.75, mib=6.75, status="verified", detail=["Verified", "已核验"]),
        dict(tool="other", status="mismatch", detail=["Different output", "输出不同"]),
        dict(tool="a-very-long-tool-name-with-many-characters", status="unsupported",
             detail=["No grouping", "不支持分组"]),
        dict(tool="excluded", status="excluded", detail=["No executable", "无可用程序"]),
        dict(tool="error", status="failed", detail=["Exit 139", "退出码 139"]),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        data = read_comparison(root, *recorded_fixture(root))
    for row in rows[:2]:
        row["ranges"] = {k: (row[k] / 2, row[k] * 2) for k in ("ms", "mib")}
    # The five overview columns must use the actual CLI cohort. Keep arbitrary
    # labels and unsupported tools in the native groups to exercise their tables.
    for group in data["groups"]:
        if group["id"] in WORKLOADS:
            group["rows"] = [dict(rows[0]), dict(rows[1], tool="qj")]
            group["rows"].extend(dict(rows[2], tool=name) for name in CLI if name not in ("rjaq", "qj"))
        else:
            group["rows"] = rows
    header = json.loads((ROOT / "docs" / directory / "manifest.json").read_bytes())
    data["cli"].update({name: tool for name, tool in header["tools"].items()
                        if name != "jaq" or directory != benchmark_latency.LEGACY})
    data["cpus"] = header["affinity"]
    return data


class DisplayChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        Path("docs").mkdir()
        self.homes = [Path("README.md"), Path("README.zh-CN.md")]
        for path in [*self.homes, *ROOT.glob("docs/rjaq-*.svg")]:
            shutil.copy(ROOT / path, "docs" if path.is_absolute() else ".")
        self.data = fixture()
        Path("scripts").mkdir()
        shutil.copy(ROOT / "scripts/benchmark-history.tsv", "scripts")
        # Keep the fixed numeric regression cases on the original, immutable capture.
        benchmark_latency.ACTIVE.write_text(benchmark_latency.LEGACY + "\n")
        source = Path("docs") / benchmark_latency.LEGACY
        shutil.copytree(ROOT / source, source)

    def test_same_filter_excludes_native_and_failed_controls(self):
        group = next(g for g in self.data["groups"] if g["id"] == "swe-outcomes")
        peer = dict(tool="qj", status="verified", ms=8.125)
        group["rows"] = [group["rows"][0], peer]
        for zh in (False, True):
            note, = stable_report.survey(self.data, zh)
            self.assertIn("8.12 ms", note)
            self.assertIn("21.25 ms", note)
        peer["status"] = "mismatch"
        self.assertEqual(stable_report.survey(self.data, False), [])
        peer["status"] = "verified"
        group["transport"] = "file"
        self.assertEqual(stable_report.survey(self.data, True), [])

    def test_exclusion_notes_follow_the_survey(self):
        rows = [dict(tool=tool, status="excluded") for tool in ("jj", "jql", "dasel", "jp", "jg")]
        data = dict(groups=[dict(id=key + "-native", workload=key, rows=rows)
                            for key in ("swe-messages", "swe-outcomes", "bfcl-turns")])
        for zh in (False, True):
            text, = stable_report.survey(data, zh)
            self.assertIn("dasel", text)
            self.assertIn("jg", text)
        rows[0]["status"] = "verified"
        self.assertEqual(stable_report.survey(data, True), [])

    def test_bilingual_entry_points(self):
        for folder in ("scripts", "docs", "src", "tests", "proofs", "specs", "Formula", "examples", ".github", "paper"):
            shutil.copytree(ROOT / folder, folder, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
        for path in [*ROOT.glob("*.md"), *ROOT.glob("*.i18n.json"), ROOT / "LICENSE", ROOT / "BUILD.bazel"]:
            shutil.copy(path, ".")
        # This integration case uses the checkout's current links and review records.
        self.data = fixture(benchmark_latency.active_directory())
        latency = benchmark_latency.load_latency(self.data)
        timings = latency["samples"]["rjaq"]["first"]
        reading = median(timings)
        p95 = sorted(timings)[94]
        for path in Path("docs").glob("stable-*-benchmarks*.svg"):
            path.unlink()
        Path("docs", TOOLS).touch()
        for name in ("manifest", "raw"):
            Path("docs", self.data[name]).touch()
        with patch("stable_evidence.load_comparison", return_value=self.data), redirect_stdout(StringIO()):
            runpy.run_path("scripts/benchmark_charts.py", run_name="__main__")
            check = runpy.run_path("scripts/check-readmes.py")["main"]
            # This temporary fixture has its own synthetic stable highlight.
            self.assertEqual(check([page.name for page in self.homes]), 0)
            self.assertEqual(check(["docs/stable-comparison.md", "docs/stable-comparison.zh-CN.md"]), 0)
            self.assertEqual(check(), 0)
        pictures = list(Path("docs").glob("stable-*-benchmarks*.svg"))
        self.assertEqual(len(pictures), 2 * len(self.data["groups"]))
        for page in self.homes:
            self.assertIn(f"**{reading:.2f} ms**", page.read_text())
            self.assertIn(f"P95{' 为' if 'zh-CN' in page.name else ''} **{p95:.2f} ms**", page.read_text())
            self.assertNotIn("21.25 MiB", page.read_text())
        for suffix in ("", ".zh-CN"):
            report = Path(f"docs/stable-comparison{suffix}.md").read_text()
            self.assertIn("| fast | 15.75 | 6.75 |", report)
            self.assertIn("| error | — | — |", report)
            self.assertIn("139", report)
            self.assertIn("cpus=$(jq -r '.cpus | join(\",\")' docs/benchmarks/stable.json)", report)
            self.assertIn('taskset -c "$cpus" python3 scripts/stable_trials.py', report)
            for group in self.data["groups"]:
                self.assertIn(group["query"], report)
                self.assertIn(f'{group["bytes"]:,}', report)
            svg = Path(f"docs/stable-swe-outcomes-native-benchmarks{suffix}.svg")
            tree = ElementTree.parse(svg)
            self.assertIn("原生等价查询" if suffix else "Native equivalents", tree.find("{*}title").text)
            self.assertIn(self.data["date"], tree.find("{*}title").text)
            self.assertEqual(sum("interval" in p.get("class", "") for p in tree.findall(".//{*}path")), 4)
            self.assertEqual(len(tree.findall(".//{*}circle")), 4)
            self.assertIn("对数" if suffix else "Log scale", tree.find("{*}desc").text)
            self.assertIn("a-very-long-tool-name-with-many-characters", report)
            self.assertEqual(report.count("!["), 2)
            self.assertEqual(report.count("<details>"), len(self.data["groups"]))
            self.assertEqual(report.count("</details>"), len(self.data["groups"]))
            self.assertIn(f"]({svg.name})", report)
            self.assertNotRegex(self.homes[bool(suffix)].read_text(), r"stable-[^\s)]*-benchmarks[^\s)]*\.svg")
        svg.write_text("out of date")
        with self.assertRaisesRegex(ValueError, "Regenerate .*zh-CN.svg"):
            stable_report.comparison(self.data)

    def test_localized_placements_and_stale_files(self):
        stable_report.comparison(self.data, write=True)
        check = runpy.run_path(str(ROOT / "scripts/check-readmes.py"))["check_overview_charts"]
        check()
        for page, suffix in zip(self.homes, ("", ".zh-CN")):
            report = Path(f"docs/stable-comparison{suffix}.md")
            first = Path(f"docs/benchmark-latency{suffix}.svg")
            second = Path(f"docs/benchmark-workloads{suffix}.svg")
            self.assertNotIn(second.name, page.read_text())
            for doc, url in ((page, str(first)), (report, first.name), (report, second.name)):
                source = doc.read_text()
                embed, = [line for line in source.splitlines() if f"]({url})" in line]
                other = url.replace(".zh-CN.svg", ".svg") if suffix else url.replace(".svg", ".zh-CN.svg")
                for replacement in ("", f"<!-- {embed} -->", f"`{embed}`", f"<details>\n\n{embed}\n</details>",
                                    embed + "\n\n" + embed, embed.replace(url, other),
                                    embed.replace(url, "docs/readme-peak-rss.svg")):
                    doc.write_text(source.replace(embed, replacement))
                    with self.assertRaisesRegex(ValueError, "must show"):
                        check()
                    with self.assertRaisesRegex(ValueError, "Regenerate"):
                        stable_report.comparison(self.data)
                doc.write_text(source)
            for image in (first, second, Path(f"docs/readme-peak-rss{suffix}.svg")):
                original = image.read_bytes()
                image.unlink()
                with self.assertRaisesRegex(ValueError, "Regenerate docs/"):
                    stable_report.comparison(self.data)
                stable_report.comparison(self.data, write=True)
                self.assertEqual(image.read_bytes(), original)
                image.write_bytes(original.replace(b"</title>", b" changed</title>", 1))
                with self.assertRaisesRegex(ValueError, "Regenerate docs/"):
                    stable_report.comparison(self.data)
                image.write_bytes(original)

    def test_plots_cover_all_trials_and_verified_cells(self):
        stable_report.comparison(self.data, write=True)
        for suffix in ("", ".zh-CN"):
            first = ElementTree.parse(f"docs/benchmark-latency{suffix}.svg")
            dots = first.findall(".//{*}circle")
            for radius in ("2.25", "2.6"):
                self.assertEqual(sum(dot.get("r") == radius for dot in dots), 700)
            labels = [node.text for node in first.findall(".//{*}text")]
            for value in ("0.73", "0.79", "57.18", "61.52", "5.14", "5.45"):
                self.assertIn(value, labels)
            self.assertEqual([s for s in labels if s in ("P50", "P95")], ["P50", "P95"] * 2)
            self.assertNotIn("12.14", labels)
            self.assertNotRegex(" ".join(first.getroot().itertext()), r"(?i)\brun\s+\d+|第\s*\d+\s*次")
            matrix = ElementTree.parse(f"docs/benchmark-workloads{suffix}.svg")
            headings = [n.text for n in matrix.findall("{*}text")
                        if n.text.startswith(("Median ", "整批耗时", "峰值常驻内存"))]
            self.assertEqual(len(headings), 2)
            self.assertTrue(all(("中位数" if suffix else "Median") in s for s in headings))
            cells = matrix.findall("{*}g")
            self.assertEqual(len(cells), 5 * 2 * 2)
            winners = [g.find("{*}text").text for g in cells if g.find("{*}path") is not None]
            self.assertEqual(winners, ["15.75"] * 5 + ["3.12"] * 5)
            self.assertNotIn("fast", "".join(matrix.getroot().itertext()))
            # The previous direct link stays valid in the grouped results.
            image = Path(f"docs/readme-peak-rss{suffix}.svg")
            self.assertIn(f"]({image.name})", Path(f"docs/stable-comparison{suffix}.md").read_text())
            svg = ElementTree.parse(image)
            self.assertIn("rjaq (3.12 MiB) · qj (6.75 MiB)", svg.find("{*}desc").text)
            rows = [[node.text for node in row.findall("{*}text")] for row in svg.findall("{*}g")]
            self.assertEqual(rows, [["rjaq", "3.12"], ["qj", "6.75"]])
            self.assertNotRegex(image.read_text(), r"21\.25|15\.75|1\.2\.3|mismatch|unsupported")

    def test_latency_tails_stay_in_both_plots_without_callouts(self):
        latency = benchmark_latency.load_latency(self.data)
        # Different runs have the largest first and total times. Neither is a percentile.
        times = latency["samples"]["qj"]
        times["first"] = [14.0] + [1.0] * 50 + [2.0] * 44 + [3.0] + [4.0] * 4
        times["full"] = [30.0] * 50 + [31.0] * 44 + [32.0] + [33.0] * 4 + [204.25]
        self.assertEqual(benchmark_latency.percentiles(times["first"]), (1.5, 3.0))
        self.assertEqual(benchmark_latency.percentiles(times["full"]), (30.5, 32.0))
        with self.assertRaisesRegex(ValueError, "all latency trials"):
            benchmark_latency.percentiles(times["first"][1:])
        for zh in (False, True):
            chart = ElementTree.fromstring(stable_report.latency_chart(latency, zh))
            groups = [node for node in chart.findall("{*}g") if node.find("{*}title").text.startswith("qj ")]
            scatter, distribution = groups
            for group in groups:
                dots = group.findall("{*}circle")
                self.assertEqual(len(dots), 100)
                self.assertGreater(float(dots[0].get("fill-opacity")), 0)
                self.assertLess(float(dots[0].get("fill-opacity")), float(dots[1].get("fill-opacity")))
                self.assertEqual(dots[0], max(dots, key=lambda dot: float(dot.get("cx"))))
            # The late completion must remain paired with the last first-result observation.
            paired = scatter.findall("{*}circle")
            self.assertEqual(paired[-1], min(paired, key=lambda dot: float(dot.get("cy"))))
            labels = [node.text for node in chart.findall(".//{*}text")]
            self.assertNotIn("14.00", labels)
            self.assertNotIn("204.25", labels)
            row = list(chart).index(distribution)
            self.assertEqual([node.text for node in list(chart)[row + 1:row + 5]],
                             ["1.50", "3.00", "30.50", "32.00"])
            _, bar, triangle = distribution.findall("{*}path")
            for mark, expected in ((bar, 1.5), (triangle, 3.0)):
                x = float(mark.get("d").split(",")[0][1:])
                self.assertAlmostEqual(x, 749 + (1066 - 749) * log(expected / 0.45) / log(15.4 / 0.45), places=3)

    def test_latency_rejects_wrong_artifacts_and_tampered_samples(self):
        root = Path("docs") / benchmark_latency.LEGACY
        manifest = root / "manifest.json"
        samples = root / "samples.jsonl"
        for path in (samples, manifest):
            raw = path.read_bytes()
            path.write_bytes(raw + b" ")
            with self.assertRaisesRegex(ValueError, "Unreviewed latency"):
                stable_report.comparison(self.data, write=True)
            path.write_bytes(raw)
        header = json.loads(manifest.read_bytes())
        rows = [json.loads(line) for line in samples.read_bytes().splitlines()]
        for key in ("full_input_sha256", "full_output_sha256", "args", "affinity"):
            with self.assertRaises(ValueError):
                benchmark_latency.validate(dict(header, **{key: "wrong"}), rows, self.data)
        for change in (dict(round=1), dict(exit=1), dict(stderr_bytes=1), dict(stdout_sha256="0" * 64),
                       dict(verified=False), dict(first_ms=0), dict(elapsed_ms=float("inf"))):
            with self.assertRaises(ValueError):
                benchmark_latency.validate(header, [dict(rows[0], **change), *rows[1:]], self.data)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            benchmark_latency.validate(header, rows[:-1], self.data)
        self.data["cli"]["rjaq"]["sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "differs from stable"):
            stable_report.comparison(self.data, write=True)

    def test_axis_expansion_and_mixed_workloads(self):
        latency = benchmark_latency.load_latency(self.data)
        latency["samples"]["qj"]["first"][0] = 18
        latency["samples"]["qj"]["full"][0] = 540
        latency["samples"]["rjaq"]["first"][1] = 0.2
        chart = ElementTree.fromstring(stable_report.latency_chart(latency, False))
        dots = chart.findall(".//{*}circle")
        for dot in dots:
            x, y = float(dot.get("cx")), float(dot.get("cy"))
            if dot.get("r") == "2.6":
                self.assertTrue(749 <= x <= 1066)
            else:
                self.assertTrue(103 <= x <= 600 and 83 <= y <= 450)
        self.assertNotIn("18.00", [label.text for label in chart.findall(".//{*}text")])
        for radius, left, right in (("2.25", 103, 600), ("2.6", 749, 1066)):
            xs = [float(dot.get("cx")) for dot in dots if dot.get("r") == radius]
            self.assertEqual(len(xs), 700)
            self.assertAlmostEqual(max(xs), left + (right - left) * log(18 / 0.18) / log(19.8 / 0.18), places=3)
        latency = benchmark_latency.load_latency(self.data)
        # A single tool can win both metrics. The boundary must follow it.
        latency["samples"]["qj"]["first"] = [0.5] * 100
        chart = ElementTree.fromstring(stable_report.latency_chart(latency, False))
        boundary, = [p for p in chart.findall("{*}path") if p.get("stroke-dasharray") == "8 5"]
        self.assertEqual(boundary.get("d").count("H"), 1)
        group = next(g for g in self.data["groups"] if g["id"] == "projection")
        group["rows"][1]["mib"] = 4096
        chart = ElementTree.fromstring(stable_report.workloads_chart(self.data, False))
        labels = [node.text for node in chart.findall(".//{*}text")]
        self.assertIn("4096.00", labels)
        self.assertIn("1048576×", labels)
        for key, invalid in (("cores", 1), ("runs", 3), ("mode", "native"), ("transport", "pipe"),
                             ("rows", group["rows"][:-1])):
            with patch.dict(group, {key: invalid}), self.assertRaisesRegex(ValueError, "comparison group"):
                stable_report.workloads_chart(self.data, True)

    def test_distribution_scales_and_threads(self):
        rows = [dict(ranges={"ms": (1, 10000)}), dict(ranges={"ms": (5, 10)})]
        ticks, locate = stable_report.axis(rows, "ms")
        self.assertEqual([ticks[0][1], ticks[-1][1]], ["1", "10000"])
        self.assertEqual(locate(100), 113)
        self.assertEqual(locate(10000), 226)
        self.assertEqual(stable_report.axis([dict(ranges={"ms": (1, 1)})], "ms")[1](1), 0)
        tools = ["rjaq", "duckdb", "duckdb-eight", "duckdb-single", "polars"]
        names = [r["tool"] for r in stable_report.ordered(dict(tool=k) for k in tools)]
        self.assertEqual(names, ["rjaq", "duckdb-single", "duckdb", "duckdb-eight", "polars"])
        self.assertEqual(stable_report.display_name("duckdb", True), "DuckDB 2 线程")
        self.assertEqual(stable_report.display_name("duckdb-eight", False), "DuckDB 8 threads")
        for zh in (False, True):
            self.assertEqual(stable_report.display_name("super", zh), "SuperDB")

    def test_no_stable_highlight(self):
        stable_report.comparison(None, write=True)
        stable_report.comparison(None)
        for path in self.homes:
            path.write_text(path.read_text().replace("[", "88.12 ms [", 1))
        with self.assertRaisesRegex(ValueError, "outside the benchmark"):
            stable_report.comparison(None)
        for path in self.homes:
            shutil.copy(ROOT / path, path)
        stable_report.comparison(self.data, write=True)
        self.data.update(channel="candidate", highlight=None)
        stable_report.comparison(self.data, write=True)
        stable_report.comparison(self.data)
        self.assertFalse(list(Path("docs").glob("readme-peak-rss*.svg")))
        self.assertFalse(list(Path("docs").glob("benchmark-*.svg")))
        for path in self.homes:
            self.assertNotIn("benchmark-latency", path.read_text())
        self.assertNotIn("0.73 ms", self.homes[0].read_text())
        self.assertIn("候选版", Path("docs/stable-comparison.zh-CN.md").read_text())
        self.data["highlight"] = "projection"
        with self.assertRaisesRegex(ValueError, "verified stable"):
            stable_report.comparison(self.data)
        with self.assertRaisesRegex(ValueError, "stale comparison"):
            stable_report.comparison(None)

    def test_same_invention_in_both_languages(self):
        stable_report.comparison(self.data, write=True)
        originals = [page.read_text() for page in self.homes]
        for old, new in [("0.73 ms", "0.01 ms"), ("0.79 ms", "0.01 ms"), ("40,000", "30,013"), ("JSONL", "BFCL"),
                         (".usage.total_tokens", ".usage.other"), ("AMD EPYC", "AMD EPYC · fastest")]:
            with self.subTest(change=new):
                for path, text in zip(self.homes, originals):
                    self.assertIn(old, text)
                    path.write_text(text.replace(old, new))
                with self.assertRaisesRegex(ValueError, "Regenerate README"):
                    stable_report.comparison(self.data)
        self.homes[0].write_text(originals[0])
        with self.assertRaisesRegex(ValueError, "Regenerate README.zh-CN"):
            stable_report.comparison(self.data)
        self.homes[1].write_text(originals[1])
        next(g for g in self.data["groups"] if g["id"] == "projection")["transport"] = "pipe"
        with self.assertRaisesRegex(ValueError, "comparison group"):
            stable_report.comparison(self.data, write=True)

    def test_claims_outside_the_comparison(self):
        stable_report.comparison(None, write=True)
        originals = [path.read_text() for path in self.homes]
        for page, suffix, good in zip(self.homes, ("", ".zh-CN"),
                                      ("Use rjaq to find the fastest tool call. Set a 2 MiB input limit.",
                                       "用 rjaq 找出最快的工具调用。上限为 2 MiB。")):
            page.write_text(page.read_text() + f"\n{good}\n\n~~~text\nrjaq is fastest at 7 MiB.\n~~~\n")
            stable_report.home(None, suffix)
        for english, chinese in [
            ("rjaq uses only 7 MiB.", "rjaq 只占用 7 MiB。"),
            ("Peak RSS was **2 MiB**.", "峰值常驻内存为 **2 MiB**。"),
            ("rjaq is the fastest tool.", "rjaq 是最快的工具。"),
            ("rjaq had the lowest peak RSS.", "rjaq 峰值 RSS 最低。"),
            ("rjaq won on elapsed time.", "rjaq速度最快。"),
        ]:
            for page, source, extra in zip(self.homes, originals, (english, chinese)):
                page.write_text(source + f"\n{extra}\n")
            for suffix in ("", ".zh-CN"):
                with self.subTest(suffix=suffix, claim=english), self.assertRaisesRegex(ValueError, "benchmark"):
                    stable_report.home(None, suffix)

    def test_labels_and_visible_artwork(self):
        for path, old, new in [
            (self.homes[0], 'alt="rjaq"', 'alt="rjaq 1.2.3"'),
            (Path("docs/rjaq-banner.svg"), "</title>", " v1.2.3</title>"),
            (Path("docs/rjaq-demo-narrow.svg"), "</text>", " 1.2.3</text>"),
            (Path("docs/rjaq-demo.svg"), 'role="img"', 'role="img" aria-label="rjaq 1.2.3"'),
        ]:
            source = path.read_text()
            self.assertIn(old, source)
            path.write_text(source.replace(old, new, 1))
            with self.assertRaisesRegex(ValueError, "exposes a version"):
                stable_report.comparison(None, write=True)
            path.write_text(source)
        for name in ("render_chart", "memory_chart", "latency_chart", "workloads_chart"):
            render = getattr(stable_report, name)
            for end in ("</text>", "</title>", "</desc>"):
                def broken(*args):
                    return render(*args).replace(end, " 1.2.3" + end)
                with patch.object(stable_report, name, broken), self.assertRaisesRegex(ValueError, "version"):
                    stable_report.comparison(self.data, write=True)


if __name__ == "__main__":
    unittest.main()
