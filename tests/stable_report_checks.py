"""Offline rendering checks on both sides of the verified comparison interface."""

from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import runpy
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import stable_report
from stable_evidence import TOOLS, read_comparison
from stable_evidence_checks import fixture as recorded_fixture


def fixture():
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
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        data = read_comparison(root, *recorded_fixture(root))
    for row in rows[:2]:
        row["ranges"] = {k: (row[k] / 2, row[k] * 2) for k in ("ms", "mib")}
    for group in data["groups"]:
        group["rows"] = rows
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
        for folder in ("scripts", "docs", "src", "tests", "proofs", "Formula", "examples", ".github"):
            shutil.copytree(ROOT / folder, folder, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
        for path in [*ROOT.glob("*.md"), *ROOT.glob("*.i18n.json"), ROOT / "LICENSE", ROOT / "BUILD.bazel"]:
            shutil.copy(path, ".")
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
            self.assertIn("3.12 MiB", page.read_text())
            self.assertNotIn("21.25", page.read_text())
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
            self.assertNotIn("![", report)
            self.assertEqual(report.count("<details>"), len(self.data["groups"]))
            self.assertEqual(report.count("</details>"), len(self.data["groups"]))
            self.assertIn(f"]({svg.name})", report)
            self.assertNotRegex(self.homes[bool(suffix)].read_text(), r"stable-[^\s)]*-benchmarks[^\s)]*\.svg")
        svg.write_text("out of date")
        with self.assertRaisesRegex(ValueError, "Regenerate .*zh-CN.svg"):
            stable_report.comparison(self.data)

    def test_readme_charts_show_only_verified_peak_memory(self):
        stable_report.comparison(self.data, write=True)
        check = runpy.run_path(str(ROOT / "scripts/check-readmes.py"))["check_readme_charts"]
        check()
        for page, suffix in zip(self.homes, ("", ".zh-CN")):
            image = Path(f"docs/readme-peak-rss{suffix}.svg")
            source = page.read_text()
            embed, = [line for line in source.splitlines() if f"]({image})" in line]
            svg = ElementTree.parse(image)
            self.assertIn("峰值常驻内存" if suffix else "Peak RSS", svg.find("{*}title").text)
            self.assertIn(self.data["date"], svg.find("{*}title").text)
            self.assertIn("rjaq (3.12 MiB) · fast (6.75 MiB)", svg.find("{*}desc").text)
            rows = [[node.text for node in row.findall("{*}text")] for row in svg.findall("{*}g")]
            self.assertEqual(rows, [["rjaq", "3.12"], ["fast", "6.75"]])
            self.assertNotRegex(image.read_text(), r"21\.25|15\.75|1\.2\.3|mismatch|unsupported")
            other = "docs/readme-peak-rss.svg" if suffix else "docs/readme-peak-rss.zh-CN.svg"
            for replacement in ("", f"<!-- {embed} -->", embed + "\n\n" + embed, embed.replace(str(image), other),
                                embed.replace(str(image), "docs/stable-swe-outcomes-benchmarks.svg")):
                page.write_text(source.replace(embed, replacement))
                with self.assertRaisesRegex(ValueError, "must show"):
                    check()
                with self.assertRaisesRegex(ValueError, "Regenerate README"):
                    stable_report.comparison(self.data)
            page.write_text(source)
            original = image.read_bytes()
            image.unlink()
            with self.assertRaisesRegex(ValueError, "Regenerate docs/readme-peak-rss"):
                stable_report.comparison(self.data)
            stable_report.comparison(self.data, write=True)
            self.assertEqual(image.read_bytes(), original)
            image.write_bytes(original.replace(b"6.75", b"6.74"))
            with self.assertRaisesRegex(ValueError, "Regenerate docs/readme-peak-rss"):
                stable_report.comparison(self.data)
            image.write_bytes(original)

    def test_review_highlight_when_memory_advantage_disappears(self):
        group = next(g for g in self.data["groups"] if g["id"] == "swe-outcomes")
        peer = group["rows"][1]
        for change in (dict(mib=2), dict(mib=3.124), dict(status="mismatch")):
            peer.update(change)
            with self.assertRaisesRegex(ValueError, "Review the README highlight"):
                stable_report.comparison(self.data, write=True)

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
        for path in self.homes:
            self.assertNotIn("readme-peak-rss", path.read_text())
        self.assertNotIn("3.12 MiB", self.homes[0].read_text())
        self.assertIn("候选版", Path("docs/stable-comparison.zh-CN.md").read_text())
        self.data["highlight"] = "swe-outcomes"
        with self.assertRaisesRegex(ValueError, "verified stable"):
            stable_report.comparison(self.data)
        with self.assertRaisesRegex(ValueError, "stale comparison"):
            stable_report.comparison(None)

    def test_same_invention_in_both_languages(self):
        stable_report.comparison(self.data, write=True)
        originals = [page.read_text() for page in self.homes]
        for old, new in [("3.12 MiB", "6.75 MiB"), ("3,013", "30,013"), ("SWE-smith", "BFCL"),
                         ("group_by(.model)", "group_by(.id)"), ("AMD EPYC", "AMD EPYC · fastest")]:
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
        next(g for g in self.data["groups"] if g["id"] == "swe-outcomes")["transport"] = "pipe"
        with self.assertRaisesRegex(ValueError, "verified stable"):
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
        for name in ("render_chart", "memory_chart"):
            render = getattr(stable_report, name)
            for end in ("</text>", "</title>", "</desc>"):
                def broken(*args):
                    return render(*args).replace(end, " 1.2.3" + end)
                with patch.object(stable_report, name, broken), self.assertRaisesRegex(ValueError, "version"):
                    stable_report.comparison(self.data, write=True)


if __name__ == "__main__":
    unittest.main()
