"""Exercise the actual serial and peer replay loops without downloading tools."""

from contextlib import redirect_stdout
from dataclasses import replace
import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import jsonl_inventory as inventory
import jsonl_order as serial
import jsonl_order_peers as peers


class ReplayInventory(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.fixtures = list(serial.cases())
        self.data = inventory.evidence()

    def peer(self, name="jq"):
        # Let the ordinary hash check accept this local stand-in. Only invoke
        # is mocked, so the driver still has to select every supported cell.
        program = Path(__file__)
        self.data["tools"][name]["executable_sha256"] = hashlib.sha256(program.read_bytes()).hexdigest()
        column = self.data["columns"].index(name)

        def recorded():
            for case in self.fixtures:
                for source in case.sources():
                    for mode in serial.MODES:
                        index = self.data["observations"][f"{case.name}/{source}/{mode}"][column]
                        if index is not None:
                            status, out, err = self.data["results"][index]
                            yield serial.Result(status, out.encode(), err.encode())

        with patch.object(peers, "cases", return_value=self.fixtures), \
                patch.object(peers, "invoke", side_effect=recorded()) as invoke, \
                patch.object(inventory, "evidence", return_value=self.data), \
                patch.object(sys, "argv", ["jsonl_order_peers.py", name, str(program)]), \
                redirect_stdout(io.StringIO()):
            peers.main()
            return invoke.call_count

    def standalone(self):
        results = [case.expected(source, mode) for case in self.fixtures
                   for source in case.sources() for mode in serial.MODES]
        with patch.object(serial, "cases", return_value=self.fixtures), \
                patch.object(serial, "invoke", side_effect=results) as invoke:
            serial.replay(["serial"], self.root)
            return invoke.call_count

    def both_reject(self, message):
        for driver in (self.standalone, self.peer):
            with self.subTest(driver=driver.__name__), self.assertRaisesRegex(AssertionError, message):
                driver()

    def test_full_and_limited_columns(self):
        self.assertEqual(90, self.standalone())
        for name, count in [("jq", 90), ("yq", 44), ("jj", 22)]:
            self.assertEqual(count, self.peer(name))

    def test_same_count_substitution(self):
        keys = next(c for c in self.fixtures if c.name == "keys")
        self.fixtures = [keys if c.name == "two-input-errors" else c for c in self.fixtures]
        cells = [(c.name, source, mode) for c in self.fixtures
                 for source in c.sources() for mode in serial.MODES]
        self.assertEqual((90, 84), (len(cells), len(set(cells))))
        self.both_reject("missing .*two-input-errors.*repeated .*keys")

    def test_missing_fixture(self):
        self.fixtures.pop()
        self.both_reject("missing .*closed")

    def test_modified_input_and_filter(self):
        first = self.fixtures[0]
        for change in [dict(data=b"{}"), dict(query="."), dict(closed=True), dict(path="other")]:
            self.fixtures[0] = replace(first, **change)
            self.both_reject("keys: unexpected")

    def test_duplicate_source_and_changed_flag(self):
        with patch.object(serial.Case, "sources", return_value=["<stdin>", "<stdin>"]):
            self.both_reject("replay cells: missing .*rows.jsonl.*repeated")
        with patch.dict(serial.MODES, {"exit": []}):
            self.both_reject("unexpected replay modes")

    def test_changed_support_is_not_a_skipped_comparison(self):
        with patch.object(peers, "arguments", return_value=None):
            with self.assertRaisesRegex(AssertionError, "keys/rows.jsonl/ordinary"):
                self.peer()

    def test_evidence_cannot_drop_a_cell_or_change_its_support(self):
        key = "keys/rows.jsonl/ordinary"
        row = self.data["observations"].pop(key)
        with self.assertRaisesRegex(AssertionError, "observations: missing"):
            inventory.validate_evidence(self.data)
        self.data["observations"][key] = row
        row[0] = None
        with self.assertRaisesRegex(AssertionError, "changed support"):
            inventory.validate_evidence(self.data)
        row[0] = -1
        with self.assertRaisesRegex(AssertionError, "invalid observation index"):
            inventory.validate_evidence(self.data)

    def test_recorded_inventory_and_invocation_counts(self):
        cells = list(inventory.EXPECTED)
        for altered in [cells[:-1], cells + cells[:1], cells[:-1] + cells[:1]]:
            with self.assertRaises(AssertionError):
                inventory.exact("invocations", inventory.EXPECTED, altered)
        with self.assertRaisesRegex(AssertionError, "duplicate evidence key"):
            inventory.unique([("key", 1), ("key", 1)])


if __name__ == "__main__":
    unittest.main()
