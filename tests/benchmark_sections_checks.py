"""Exercise the historical section and link map in a checkout with no Git history."""

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from urllib.parse import quote
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import benchmark_sections as history
from doc_pairs import REPOSITORY_BLOB


class Sections(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temp.name)
        for directory in ("scripts", ".github/ISSUE_TEMPLATE", "docs/benchmarks"):
            Path(directory).mkdir(parents=True)
        pages = Path("scripts/doc-pages.json")
        pages.write_text(json.dumps({"required": [history.TEMPLATE, "docs/guide.md", "README.md",
                                                  history.REPORT, "docs/benchmark-history/groups.md"],
                                     "pending": {}}))
        inventory = patch.object(history.docs, "INVENTORY", pages)
        inventory.start()
        self.addCleanup(inventory.stop)
        self.first = "docs/benchmarks/first.jsonl"
        self.second = "docs/benchmarks/second.json"
        self.gap = "docs/benchmarks/old.jsonl"
        self.raw = Path("scripts/benchmark-history.tsv")
        self.raw.write_text("path\tbytes\tsha256\n")
        for name in (self.first, self.second, self.gap):
            self.record(name)
        self.old = "v0.6.0/docs/ai-benchmarks.md#scale-with-the-number-of-groups"
        self.report = Path(history.REPORT)
        self.topic = Path("docs/benchmark-history/groups.md")
        self.topic.parent.mkdir()
        self.report.write_text(
            "# Report\n[Runs](benchmarks/first.jsonl) [Topics](benchmark-history/groups.md)\n"
            "## Choosing comparison tools\n[Metadata](benchmarks/second.json)\n"
            "## Nested groups and output\n[Details](benchmark-history/groups.md#nested-groups-and-output)\n"
        )
        Path(history.TRANSLATION).write_text(
            "# 报告\n[数据](benchmarks/first.jsonl) [专题](benchmark-history/groups.zh-CN.md)\n"
            "## 选择工具\n[元数据](benchmarks/second.json)\n"
            "## 嵌套分组\n[详情](benchmark-history/groups.zh-CN.md#嵌套分组)\n"
        )
        self.mapping = {
            "report": {"en": history.REPORT, "zh-CN": history.TRANSLATION},
            "archives": json.loads((ROOT / history.MAP).read_text())["archives"],
            "unlinked": [self.gap],
            "topics": {
                history.REPORT: {"report": "报告", "choosing-comparison-tools": "选择工具"},
                self.topic.as_posix(): {"nested-groups-and-output": "嵌套分组"},
            },
            "sections": {"report": [1, self.first], "choosing-comparison-tools": [2, self.second],
                         "nested-groups-and-output": [2, self.first, "@" + self.old]},
            "incoming": {
                history.TEMPLATE: ["#choosing-comparison-tools"],
                "docs/guide.md": ["#", "@v0.14.0/docs/guide.md"],
                "README.md": ["#nested-groups-and-output"],
            },
        }
        history.MAP.write_text(json.dumps(self.mapping, ensure_ascii=False))
        self.survey = f"{REPOSITORY_BLOB}main/{history.TRANSLATION}#选择工具"
        for suffix, title in (("", "Build"), (".zh-CN", "构建")):
            filename = f"docs/guide{suffix}.md"
            report = f"ai-benchmarks{suffix}.md"
            fragment = "嵌套分组" if suffix else "nested-groups-and-output"
            heading = "嵌套分组" if suffix else "Nested groups and output"
            description = "测量说明" if suffix else "Measurement notes"
            self.topic.with_suffix(f"{suffix}.md").write_text(
                f"# {title}\n[Report](../{report})\n## {heading}\n{description}\n"
                f"[Repeat](../benchmarks/first.jsonl)\n[Earlier]({REPOSITORY_BLOB}{self.old})\n")
            Path(filename).write_text(
                f"# {title}\n[Report]({report})\n[Old]({REPOSITORY_BLOB}v0.14.0/{filename})\n")
            Path(f"README{suffix}.md").write_text(
                f"[Guide]({filename}#{title.lower()}) [Data](docs/{report}#{fragment})\n")
            Path(f".github/PULL_REQUEST_TEMPLATE{suffix}.md").write_text(
                f"[Survey]({self.survey if suffix else history.SURVEY})\n"
                + ("" if suffix else f"<!-- 调研 {history.SURVEY} -->\n"))
        self.form_survey = quote(self.survey, safe=":/#")
        Path(history.FORM).write_text(
            "body:\n  - type: textarea\n    id: comparisons\n    attributes:\n"
            f"      label: Compare\n      description: |\n        [Survey]({history.SURVEY})\n"
            f"        [Survey in Simplified Chinese]({self.form_survey})\n")
        self.assertEqual(history.check_sections(), (3, 3, 2))

    def record(self, name):
        content = (json.dumps(name) + "\n").encode()
        Path(name).write_bytes(content)
        with self.raw.open("a") as stream:
            stream.write(f"{name}\t{len(content)}\t{hashlib.sha256(content).hexdigest()}\n")

    def reject(self, path, old, new, error):
        path = Path(path)
        text = path.read_text()
        self.assertIn(old, text)
        try:
            path.write_text(text.replace(old, new, 1))
            with self.assertRaisesRegex(ValueError, error):
                history.check_sections()
        finally:
            path.write_text(text)

    def test_sections_keep_each_origin_and_occurrence(self):
        self.reject(self.report, "Nested groups and output", "Retired", "nested-groups-and-output")
        self.reject(self.report, "## Choosing", "### Choosing", "choosing-comparison-tools")
        self.reject(self.topic, "Nested groups and output", "Retired", "nested-groups-and-output")
        self.reject(self.report, "first.jsonl", "second.json", "first.jsonl")
        self.reject(self.report, "first.jsonl", "missing.jsonl", "missing.jsonl")
        self.reject(history.MAP, '"report": [1', '"report": [1], "report": [1', "duplicate entry report")
        self.reject(history.MAP, self.gap, self.second, "old.jsonl")
        self.reject(history.MAP, self.first, self.second, "first.jsonl")

    def test_registered_measurement_needs_a_destination(self):
        extra = "docs/benchmarks/new.jsonl"
        self.record(extra)
        with self.assertRaisesRegex(ValueError, "new.jsonl"):
            history.check_sections()
        self.report.write_text(self.report.read_text() + "## More\n[New](benchmarks/new.jsonl)\n")
        zh = Path(history.TRANSLATION)
        zh.write_text(zh.read_text() + "## 更多\n[新增](benchmarks/new.jsonl)\n")
        self.mapping["topics"][history.REPORT]["more"] = "更多"
        self.mapping["sections"]["more"] = [2, extra]
        history.MAP.write_text(json.dumps(self.mapping))
        self.assertEqual(history.check_sections(), (4, 4, 3))

    def test_archived_languages_and_destinations(self):
        self.reject(self.topic, self.old, "v0.11.0/docs/ai-benchmarks.md", "nested-groups-and-output")
        self.reject(self.topic, "scale-with-the-number-of-groups", "missing", "checked archive")
        self.reject(self.topic, "v0.6.0/docs/ai-benchmarks.md", "v0.6.0/docs/ai-benchmarks.zh-CN.md", "checked archive")
        self.reject(history.MAP, "null]", '"docs/ai-benchmarks.zh-CN.md"]', "historical locales")
        self.reject("docs/guide.zh-CN.md", "v0.14.0/docs/guide.zh-CN.md", "v0.14.0/docs/guide.md",
                    "must link to docs/guide.zh-CN.md")
        self.reject("README.zh-CN.md", "#构建", "#build", "broken section link")
        self.reject("README.zh-CN.md", "#嵌套分组", "#报告", "README.zh-CN.md")

    def test_balanced_deletions_still_fail(self):
        for suffix in ("", ".zh-CN"):
            page = Path(f"docs/guide{suffix}.md")
            page.write_text(page.read_text().replace(f"[Report](ai-benchmarks{suffix}.md)", ""))
        with self.assertRaisesRegex(ValueError, "docs/guide.md"):
            history.check_sections()

    def test_generated_comparison_route(self):
        Path("docs/benchmarks/stable.json").touch()
        for suffix in ("", ".zh-CN"):
            path = Path(f"README{suffix}.md")
            path.write_text(path.read_text().partition(" [Data]")[0])
        with self.assertRaisesRegex(ValueError, "README.md"):
            history.check_sections()

    def test_topic_links_are_bilingual_and_unique(self):
        zh = self.topic.with_suffix(".zh-CN.md")
        self.reject(self.topic, "[Repeat]", "![Repeat]", "nested-groups-and-output")
        self.reject(zh, "测量说明", "Measurement notes", "missing localized section text")
        self.reject(zh, "测量说明", "<!-- release-benchmark: historical -->", "release marker")
        self.reject(zh, "first.jsonl", "second.json", "嵌套分组")
        self.reject(zh, "## 嵌套分组", "### 嵌套分组", "嵌套分组")
        self.reject(history.TRANSLATION, "#嵌套分组", "#构建", "嵌套分组")
        self.reject(history.TRANSLATION, "groups.zh-CN.md#嵌套分组", "groups.md#nested-groups-and-output", "must link to")
        self.reject(self.report, "[Details]", "![Details]", "nested-groups-and-output")
        self.reject(self.report, "[Topics]", "![Topics]", "groups.md")
        self.reject(self.report, "[Topics](benchmark-history/groups.md)",
                    '<a href="benchmark-history/groups.md"></a>', "groups.md")
        self.reject(history.FORM, self.form_survey, history.SURVEY, "performance.yml")
        self.reject(history.MAP, '"report": "报告"', '"nested-groups-and-output": "报告"', "duplicate")
        self.reject(history.MAP, '"report": "报告"', '"report": "测试"', "测试")
        self.reject(history.MAP, '"zh-CN": "docs/ai-benchmarks.zh-CN.md"', '"zh-CN": null', "report")
        self.reject(zh, "scale-with-the-number-of-groups", "missing", "checked archive")
        for page in (self.topic, zh):
            page.write_text(page.read_text().partition("[Earlier]")[0])
        with self.assertRaisesRegex(ValueError, "nested-groups-and-output"):
            history.check_sections()

    def test_forms_and_pr_editor(self):
        self.reject(history.FORM, "id: comparisons", "id: notes", "performance.yml")
        self.reject(history.FORM, "[Survey in Simplified Chinese]", "[Survey]", "performance.yml")
        self.reject(history.FORM, "[Survey in Simplified Chinese]", "![Survey in Simplified Chinese]", "performance.yml")
        self.reject(history.FORM, "[Survey]", "~~~md\n        [Survey]", "performance.yml")
        self.reject(history.FORM, history.SURVEY, history.SURVEY.split("#")[0], "performance.yml")
        self.reject(history.TEMPLATE, "<!-- 调研", "调研", "editor")
        self.reject(history.TEMPLATE, "[Survey]", "![Survey]", "PULL_REQUEST_TEMPLATE")
        self.reject(history.TEMPLATE, "[Survey]", "[]", "PULL_REQUEST_TEMPLATE")
        self.reject(history.TEMPLATE, history.SURVEY, "../docs/ai-benchmarks.md#choosing-comparison-tools",
                    "absolute main URL")


if __name__ == "__main__":
    unittest.main()
