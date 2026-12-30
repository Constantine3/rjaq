"""Run python3 tests/changelog_loss_checks.py without Git or network access."""

from contextlib import chdir
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from textwrap import indent
from types import MappingProxyType
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import changelog_loss
import doc_pairs
import doc_reviews


EN, ZH, RECORD = "CHANGELOG.md", "CHANGELOG.zh-CN.md", "CHANGELOG.i18n.json"
HEADERS = ("# Notes\n\n[简体中文](CHANGELOG.zh-CN.md)\n\n## Unreleased\n\n",
           "# 记录\n\n[English](CHANGELOG.md)\n\n## 尚未发布\n\n")
GAMMA = ("- `lgamma` handles tiny inputs.\n  Keep finite rows with `select(lgamma | isfinite)`.\n",
         "- `lgamma` 处理极小输入。\n  `select(lgamma | isfinite)` 保留有限结果。\n")
YAML = ("- Quote YAML keys such as `<<` and `=`.\n", "- 给 `<<` 和 `=` 等 YAML 键加引号。\n")
PLAIN = ("- Keep the destination unchanged.\n", "- 保留原有文件。\n")
OTHER = ("- Read from a pipe.\n", "- 从管道读取。\n")


def release(tag, *entries, day="2026-12-27"):
    heading = f"\n## [{tag}](https://github.com/Constantine3/rjaq/releases/tag/{tag}) · {day}\n\n"
    return tuple(heading + "".join(entry[i] for entry in entries) for i in range(2))


def snapshot(*entries, headers=HEADERS):
    files, pages = {}, []
    for i, name in enumerate((EN, ZH)):
        text = headers[i] + "".join(entry[i] for entry in entries)
        pages.append(doc_pairs.parse_sections(name, text))
        files[name] = text.encode()
    reviews = doc_reviews.records(zip(*pages, strict=True))
    files[RECORD] = json.dumps(reviews, ensure_ascii=False).encode()
    return files


class ChangelogLoss(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Only synthetic targets are visible to the trusted link checks.
        directory = cls.enterClassContext(TemporaryDirectory())
        cls.enterClassContext(chdir(directory))
        for name, data in snapshot(PLAIN).items():
            Path(name).write_bytes(data)

    def test_equal_count_loss_and_restoration_with_fresh_reviews(self):
        tail = [(f"- Item {i}.\n", f"- 条目 {i}。\n") for i in range(21)]
        base, sync = snapshot(GAMMA, *tail), snapshot(YAML, *tail)
        self.assertNotEqual(base[RECORD], sync[RECORD])
        sync["scripts/doc_pairs.py"] = b"raise AssertionError"
        rows = changelog_loss.compare(MappingProxyType(base), MappingProxyType(sync))
        self.assertEqual([(r["path"], r["section"], r["language"], r["index"]) for r in rows],
                         [(EN, "Unreleased", "en", 1), (ZH, "尚未发布", "zh-CN", 1)])
        self.assertEqual([r["entry"] for r in rows], [line.rstrip() for line in GAMMA])
        for row in rows:
            self.assertEqual(row["kind"], "loss")
            self.assertEqual(row["markers"], ["lgamma", "select(lgamma | isfinite)"])
            self.assertTrue(row["reason"])
        self.assertEqual(json.loads(json.dumps(rows)), changelog_loss.compare(base, sync))
        self.assertEqual(changelog_loss.compare(base, snapshot(YAML, GAMMA, *tail)), [])
        self.assertEqual(base, snapshot(GAMMA, *tail))
        self.assertEqual(sync[RECORD], snapshot(YAML, *tail)[RECORD])

    def test_mixed_top_level_indentation(self):
        tail = [(f"- Item {i}.\n", f"- 条目 {i}。\n") for i in range(21)]
        plain = snapshot(GAMMA, *tail)
        for spaces in (1, 2, 3):
            first = tuple(indent(text, " " * spaces) + "\n" for text in GAMMA)
            replacement = tuple(indent(text, " " * spaces) + "\n" for text in YAML)
            base = snapshot(first, *tail)
            sync = snapshot(replacement, *tail)
            restored = snapshot(replacement, GAMMA, *tail)
            with self.subTest(spaces=spaces, case="loss"):
                rows = changelog_loss.compare(base, sync)
                self.assertEqual([(r["language"], r["index"], r["kind"]) for r in rows],
                                 [("en", 1, "loss"), ("zh-CN", 1, "loss")])
                self.assertEqual([r["entry"] for r in rows], [s.rstrip() for s in first])
            with self.subTest(spaces=spaces, case="preserved"):
                self.assertEqual(changelog_loss.compare(plain, base), [])
                self.assertEqual(changelog_loss.compare(base, plain), [])
            with self.subTest(spaces=spaces, case="restored"):
                self.assertEqual(changelog_loss.compare(base, restored), [])
                self.assertEqual(changelog_loss.compare(plain, restored), [])

    def test_indented_parent_keeps_nested_items_and_wrapped_lines(self):
        nested = ("  - Extra checks.\n    Read once.\n", "  - 补充检查。\n    只读取一次。\n")
        for spaces in (1, 2, 3):
            parent = tuple(indent(a + b, " " * spaces) for a, b in zip(GAMMA, nested))
            base = snapshot(parent, PLAIN)
            with self.subTest(spaces=spaces):
                rows = changelog_loss.compare(base, snapshot(PLAIN))
                self.assertEqual([r["entry"] for r in rows], [s.rstrip() for s in parent])
                self.assertEqual(changelog_loss.compare(base, snapshot(parent, OTHER, PLAIN)), [])

                # A paragraph after a blank line ends the previous list.
                paragraph = ("\nMore changes\n\n", "\n其他变更\n\n")
                later = snapshot(PLAIN, paragraph, parent, OTHER)
                removed = snapshot(PLAIN, paragraph, OTHER)
                rows = changelog_loss.compare(later, removed)
                self.assertEqual([(r["index"], r["kind"]) for r in rows], [(2, "loss"), (2, "loss")])

    def test_promotion_reorder_reflow_and_correction(self):
        before = ("- `--capabilities` lists available file formats in a single report.\n",
                  "- `--capabilities` 在报告中列出所有可用文件格式。\n")
        after = ("- `--capabilities` lists supported file formats in a single report.\n",
                 "- `--capabilities` 在报告中列出全部可用文件格式。\n")
        reflow = ("- Keep the destination\n  unchanged.\n", "- 保留\n  原有文件。\n")
        sub = ("\n### Commands\n\n", "\n### 命令\n\n")
        base = snapshot(before, PLAIN, GAMMA)
        candidate = snapshot(release("v0.18.0", reflow, sub, GAMMA, after))
        self.assertEqual(changelog_loss.compare(base, candidate), [])
        self.assertEqual(changelog_loss.compare(base, snapshot(reflow, GAMMA, before)), [])

        # Substantial edits during promotion still deserve human attention.
        discovery = ("- Run `--discovery` before upgrading.\n", "- 升级前运行 `--discovery`。\n")
        expanded = ("- Run `--discovery` and inspect `discovery.json`.\n",
                    "- 运行 `--discovery` 并检查 `discovery.json`。\n")
        moved = snapshot(release("v0.18.0", reflow, sub, GAMMA, after, expanded))
        rows = changelog_loss.compare(snapshot(before, PLAIN, GAMMA, discovery), moved)
        self.assertEqual([(r["index"], r["kind"]) for r in rows], [(4, "review"), (4, "review")])

    def test_history_and_changed_old_dates_do_not_count(self):
        base = snapshot(GAMMA, release("v0.17.0", GAMMA))
        old = release("v0.17.0", GAMMA, day="2026-12-25")
        rows = changelog_loss.compare(base, snapshot(release("v0.18.0", YAML), old))
        self.assertEqual([r["kind"] for r in rows], ["loss", "loss"])

    def test_fences_comments_and_nested_items(self):
        nested = ("- Keep files.\n  - Read once.\n", "- 保留文件。\n  - 只读取一次。\n")
        hidden = "```\n## Unreleased\n- `lgamma`\n```\n<!--\n- `select(lgamma | isfinite)`\n-->\n"
        rows = changelog_loss.compare(snapshot(nested, GAMMA), snapshot(nested, (hidden, hidden)))
        self.assertEqual([(r["index"], r["kind"]) for r in rows], [(2, "loss"), (2, "loss")])

    def test_one_sided_prose_and_repeated_identifiers(self):
        for i, lang in enumerate(("en", "zh-CN")):
            changed = list(PLAIN)
            changed[i] = OTHER[i]
            rows = changelog_loss.compare(snapshot(PLAIN), snapshot(changed))
            self.assertEqual([(r["language"], r["kind"]) for r in rows], [(lang, "review")])
        repeated = ("- Export `toxml` fragments.\n", "- 导出 `toxml` 片段。\n")
        rows = changelog_loss.compare(snapshot(repeated, repeated), snapshot(repeated))
        self.assertEqual([(r["index"], r["markers"], r["kind"]) for r in rows],
                         [(2, [], "review"), (2, [], "review")])

    def test_renames_partial_and_ambiguous_matches(self):
        renamed = tuple(text.replace("lgamma", "newname") for text in GAMMA)
        mention = ("- Read about `lgamma`.\n", "- 介绍 `lgamma`。\n")
        for candidate in (snapshot(renamed), snapshot(mention), snapshot(mention, renamed)):
            rows = changelog_loss.compare(snapshot(GAMMA), candidate)
            self.assertEqual([r["kind"] for r in rows], ["review", "review"])

    def test_wrapped_rewrites_and_shared_candidates_require_review(self):
        shorter = tuple(text.splitlines()[0] + "\n" for text in GAMMA)
        rows = changelog_loss.compare(snapshot(GAMMA), snapshot(shorter))
        self.assertEqual([r["kind"] for r in rows], ["review", "review"])
        combined = tuple(a.strip() + " " + b[2:] for a, b in zip(GAMMA, YAML))
        rows = changelog_loss.compare(snapshot(GAMMA, YAML), snapshot(combined))
        self.assertEqual([(r["language"], r["index"], r["kind"]) for r in rows],
                         [("en", 1, "review"), ("en", 2, "review"),
                          ("zh-CN", 1, "review"), ("zh-CN", 2, "review")])

    def test_missing_wrapped_caveat_with_all_identifiers_intact(self):
        intro = ("- `reader` preserves repeated keys while copying many records from a large stream.\n",
                 "- `reader` 复制大型输入流中的多条记录时保留重复的键和值。\n")
        warning = ("  Writes may fail.\n", "  仍可能失败。\n")
        full = tuple(a + b for a, b in zip(intro, warning))
        rows = changelog_loss.compare(snapshot(full), snapshot(intro))
        self.assertEqual([r["kind"] for r in rows], ["review", "review"])

    def test_literal_html_and_line_endings(self):
        literal = ("- Allow `<!--` in text.\n", "- 正文中允许 `<!--`。\n")
        base = snapshot(literal, GAMMA)
        crlf = {path: data.replace(b"\n", b"\r\n") for path, data in base.items()}
        self.assertEqual(changelog_loss.compare(base, crlf), [])
        rows = changelog_loss.compare(base, snapshot(literal, YAML))
        self.assertEqual([r["kind"] for r in rows], ["loss", "loss"])

    def test_original_pairing_and_digest_checks_on_both_inputs(self):
        base = snapshot(GAMMA)
        invalid = [
            ({**base, RECORD: snapshot(OTHER)[RECORD]}, "stale review"),
            (snapshot((GAMMA[0], YAML[1])), "inline code"),
            (snapshot((GAMMA[0], "说明。\n")), "lists"),
            (snapshot(GAMMA, headers=(HEADERS[0], HEADERS[1].replace("尚未发布", "新版"))), "pending"),
            (snapshot(GAMMA, headers=(HEADERS[0].replace("CHANGELOG.zh-CN.md", "CHANGELOG.md"), HEADERS[1])), "switch"),
            (snapshot(GAMMA, ("## Unreleased\n", "## 尚未发布\n")), "duplicate section"),
            ({**base, ZH: b"\xff"}, "utf-8"),
            ({**base, RECORD: "[]"}, RECORD),
            ({}, EN),
        ]
        for files, reason in invalid:
            for label, inputs in (("base", (files, base)), ("candidate", (base, files))):
                with self.subTest(reason=reason, label=label):
                    with self.assertRaisesRegex(ValueError, label + ": .*" + reason):
                        changelog_loss.compare(*inputs)


if __name__ == "__main__":
    unittest.main()
