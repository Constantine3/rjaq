"""Exercise the trusted prepend-only changelog conflict resolver."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import changelog_merge as merge

EN = "CHANGELOG.md"
HEAD = "# Notes\n\n## Unreleased\n\n"
OLD = "- Keep `old`.\n  More detail.\n"
FIRST = "- First `flag`.\n  Wrap here.\n"
SECOND = "- Next 12 cases.\n"
THIRD = "- Last item.\n"
HISTORY = "\n## 2025-04-15\n\n- Archived.\n"


def snapshot(*entries, old=OLD, history=HISTORY, newline="\n", header=HEAD):
    text = header + "".join(entries) + old + history
    return {EN: ("100644", text.replace("\n", newline).encode())}


class ChangelogMerge(unittest.TestCase):
    def test_orders_composition_and_line_endings(self):
        for newline in ("\n", "\r\n"):
            for first, second in ((FIRST, SECOND), (SECOND, FIRST)):
                def notes(*rows):
                    return snapshot(*rows, newline=newline)

                inputs = [[notes()], notes(first), notes(second)]
                saved = deepcopy(inputs)
                result, diff = merge.propose(*inputs)
                self.assertEqual(inputs, saved)
                self.assertEqual(result, notes(second, first))
                self.assertIn("--- a/CHANGELOG.md\n+++ b/CHANGELOG.md", diff)
                self.assertIn("+  Wrap here.", diff)
                self.assertEqual(merge.propose([notes()], result, notes(THIRD))[0], notes(THIRD, second, first))

    def test_rejects_partial_changes_and_bad_markdown(self):
        for change in ("", FIRST, OLD, "- First   `flag`. Wrap here.\n", "- Same.\n- Same.\n",
                       "- Partial", "+ Plus.\n", "1. Ordered.\n", "---\n", "- # Title\n",
                       "- A.\n  - B.\n", "- A.\n\n  More.\n", "- <!--hidden-->\n",
                       "- [broken](not-a-real-page.md)\n", "- [hidden]: /link\n",
                       "- [comment](README.md#no-such-heading)\n", "- Control\tchar.\n"):
            with self.subTest(change=change), self.assertRaises(ValueError):
                merge.propose([snapshot()], snapshot(FIRST), snapshot(change))

    def test_rejects_changes_outside_pending_section(self):
        for right in (snapshot(SECOND, history=HISTORY + "changed"), snapshot(SECOND, old=""),
                      snapshot(SECOND, header=HEAD + "## Unreleased\n"),
                      snapshot(SECOND, header="## Unreleased\r"),
                      {EN: ("100755", snapshot(SECOND)[EN][1])}, {EN: ("120000", b"link")},
                      {EN: ("100644", b"\xff")}, {}, {**snapshot(SECOND), "other": ("100644", b"edit")}):
            for i in range(3):
                rows = [snapshot(), snapshot(FIRST), snapshot(SECOND)]
                rows[i] = right
                with self.subTest(i=i, files=right), self.assertRaises(ValueError):
                    merge.propose([rows[0]], *rows[1:])
        for bases in ([], [snapshot(), snapshot()], None):
            with self.assertRaises(ValueError):
                merge.propose(bases, snapshot(FIRST), snapshot(SECOND))

    def test_empty_section_and_local_documentation_link(self):
        new = "- Read the [user guide](docs/guide.md).\n"
        result, _ = merge.propose([snapshot(old="")], snapshot(FIRST, old=""), snapshot(new, old=""))
        self.assertEqual(result, snapshot(new, FIRST, old=""))


if __name__ == "__main__":
    unittest.main()
