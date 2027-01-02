"""Regression tests for retaining individual pending changelog entries."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from changelog_loss import compare

EN = "CHANGELOG.md"
HEAD = "# Notes\n\n## Unreleased\n\n"
GAMMA = "- `lgamma` handles tiny inputs.\n  Keep finite rows with `select(lgamma | isfinite)`.\n"
YAML = "- Quote YAML keys such as `<<` and `=`.\n"
PLAIN = "- Keep the destination unchanged.\n"
OTHER = "- Read from a pipe.\n"


def release(tag, *entries, day="2026-12-27"):
    heading = f"\n## [{tag}](https://github.com/Constantine3/rjaq/releases/tag/{tag}) · {day}\n\n"
    return heading + "".join(entries)


def snapshot(*entries):
    return {EN: (HEAD + "".join(entries)).encode()}


class ChangelogLoss(unittest.TestCase):
    def test_equal_count_loss_and_restoration_across_migration(self):
        base = {**snapshot(GAMMA, OTHER), "legacy.md": b"obsolete"}
        rows = compare(base, snapshot(YAML, OTHER))
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["path"], rows[0]["index"], rows[0]["kind"]), (EN, 1, "loss"))
        self.assertIn("lgamma", rows[0]["markers"])
        self.assertFalse(compare(base, snapshot(OTHER, YAML, GAMMA)))

    def test_promote_reorder_reflow_and_local_correction(self):
        base = snapshot(GAMMA, YAML, PLAIN)
        for changed in (GAMMA, GAMMA.replace("\n  ", " "), GAMMA.replace("handles", "accepts")):
            for result in (snapshot(PLAIN, changed, YAML), snapshot(YAML, release("v0.20.0", PLAIN, changed))):
                with self.subTest(result=result):
                    self.assertEqual(compare(base, result), [])

    def test_old_releases_and_changed_dates_cannot_hide_losses(self):
        for date in ("2026-12-27", "2026-12-28"):
            base = snapshot(GAMMA, release("v0.19.0", YAML))
            changed = snapshot(release("v0.19.0", YAML, GAMMA, day=date))
            self.assertEqual(compare(base, changed)[0]["kind"], "loss")

    def test_indented_items_nested_content_and_caveats(self):
        for indent in ("", " ", "  ", "   "):
            entry = indent + GAMMA.replace("\n  ", "\n  " + indent)
            removed = compare(snapshot(entry, YAML), snapshot(YAML))
            self.assertEqual([r["index"] for r in removed], [1])
            first_line = entry.splitlines()[0] + "\n"
            self.assertEqual(compare(snapshot(entry), snapshot(first_line))[0]["kind"], "review")
        nested = "- Read `json` from a pipe.\n  - Keep `.x` too.\n"
        changes = compare(snapshot(nested), snapshot(OTHER))
        self.assertEqual(len(changes), 1)
        self.assertIn(".x", changes[0]["markers"])

    def test_repeated_identifiers_and_shared_candidates_need_review(self):
        for before, after, expected in [
            (snapshot(GAMMA, GAMMA), snapshot(GAMMA), 1),
            (snapshot(PLAIN), snapshot(OTHER), 1),
            (snapshot(GAMMA), snapshot(GAMMA.replace("lgamma", "tgamma")), 1),
            (snapshot(GAMMA, YAML), snapshot(GAMMA.rstrip() + " " + YAML[2:]), 2),
            (snapshot(GAMMA), snapshot(GAMMA.replace("tiny", "small"), GAMMA.replace("tiny", "normal")), 1),
        ]:
            with self.subTest(result=after):
                rows = compare(before, after)
                self.assertEqual([r["kind"] for r in rows], ["review"] * expected)

    def test_fences_comments_and_line_endings(self):
        before = snapshot(GAMMA)
        for text in ("<!--\n" + GAMMA + "-->\n", "```sh\n" + GAMMA + "```\n"):
            self.assertEqual(compare(before, snapshot(text))[0]["kind"], "loss")
        self.assertFalse(compare(before, {EN: before[EN].replace(b"\n", b"\r\n")}))
        self.assertIn("<!--", compare(snapshot("- Escape `<!--`.\n"), snapshot())[0]["markers"])

    def test_invalid_snapshots_rejected_on_each_side(self):
        for bad in ({}, {EN: b"\xff"}, {EN: b"\r"}, snapshot("## Unreleased\n"),
                    {EN: b"## Other"}, {EN: b"### Unreleased"}, {EN: "not bytes"}):
            for before, after in ((bad, snapshot()), (snapshot(), bad)):
                with self.subTest(files=bad), self.assertRaises(ValueError):
                    compare(before, after)


if __name__ == "__main__":
    unittest.main()
