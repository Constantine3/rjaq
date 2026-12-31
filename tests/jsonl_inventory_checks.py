"""Exercise the actual serial and peer replay loops without downloading tools."""

from contextlib import redirect_stdout
from dataclasses import replace
import hashlib
import io
import json
import subprocess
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
        (self.root / "unreadable.jsonl").mkdir()
        self.fixtures = list(serial.cases())
        self.data = inventory.evidence()

    replace_whitespace = None

    def run_stub(self, results):
        def run(args, **kwargs):
            case, source, item = next(results)
            # Observe the actual subprocess arguments and on-disk bytes even
            # if a later edit bypasses the driver's input check.
            if case.name == "whitespace" and source == self.replace_whitespace:
                if source == "<stdin>":
                    kwargs["input"] = b""
                else:
                    (kwargs["cwd"] / source).write_bytes(b"")
            inventory.check_input(case, source, kwargs["cwd"], kwargs["input"])
            self.assertEqual(kwargs["stdout"] != subprocess.PIPE, case.closed)
            return subprocess.CompletedProcess(args, item.status, item.stdout, item.stderr)
        return patch.object(subprocess, "run", side_effect=run)

    def peer(self, name="jq"):
        # Use a local stand-in with the normal hash and invocation checks.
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
                            yield case, source, serial.Result(status, out.encode(), err.encode())

        with patch.object(peers, "cases", return_value=self.fixtures), \
                self.run_stub(recorded()) as run, \
                patch.object(inventory, "evidence", return_value=self.data), \
                patch.object(sys, "argv", ["jsonl_order_peers.py", name, str(program)]), \
                redirect_stdout(io.StringIO()):
            peers.main()
            return run.call_count

    def standalone(self, command=None):
        results = [(case, source, case.expected(source, mode)) for case in self.fixtures
                   for source in case.sources() for mode in serial.MODES]
        with patch.object(serial, "cases", return_value=self.fixtures), \
                self.run_stub(iter(results)) as run:
            serial.replay(command or ["serial"], self.root)
            return run.call_count

    def both_reject(self, message):
        for driver in (self.standalone, self.peer):
            with self.subTest(driver=driver.__name__), self.assertRaisesRegex(AssertionError, message):
                driver()

    def test_dispatch_tracer_can_invoke_a_single_cell(self):
        case = next(c for c in self.fixtures if c.name == "keys")
        source = "rows.jsonl"
        (self.root / source).write_bytes(case.data)
        expected = case.expected(source, "exit")
        args = ["strace", "-f", "candidate", "--threads", "2", "-e", "-c", case.query, source]
        with self.run_stub(iter([(case, source, expected)])) as run:
            self.assertEqual(serial.invoke(args, case, source, self.root), expected)
            self.assertEqual(run.call_args.args[0], args)

        (self.root / source).write_bytes(b"")
        with patch.object(subprocess, "run") as run:
            with self.assertRaisesRegex(AssertionError, "wrong file bytes"):
                serial.invoke(args, case, source, self.root)
            run.assert_not_called()

    def test_full_and_limited_columns(self):
        self.assertEqual(90, self.standalone())
        for name, count in [("jq", 90), ("yq", 44), ("jj", 22)]:
            self.assertEqual(count, self.peer(name))

    def test_equal_output_cannot_hide_an_ordinary_invocation_in_exit_mode(self):
        original = serial.checked_invoke
        row = self.data["observations"]
        self.assertEqual(row["keys/rows.jsonl/ordinary"][:3], row["keys/rows.jsonl/exit"][:3])

        def drop_exit(args, *rest, **kwargs):
            if kwargs["key"] == ("keys", "rows.jsonl", "exit"):
                args.remove("-e")
            return original(args, *rest, **kwargs)

        with patch.object(serial, "checked_invoke", drop_exit), \
                patch.object(peers, "checked_invoke", drop_exit):
            self.both_reject("wrong invocation")

    def test_empty_input_cannot_replace_whitespace(self):
        for source in ("<stdin>", "rows.jsonl"):
            with self.subTest(source=source):
                self.replace_whitespace = source
                self.both_reject("whitespace: wrong .* bytes")

    def test_candidate_prefix_and_actual_source_and_query(self):
        prefix = ["adapter", "4", "-e"]
        self.assertEqual(90, self.standalone(prefix))
        key = ("keys", "rows.jsonl", "ordinary")
        for flags in [["-c", ".v"], ["-c", ".", "rows.jsonl"], ["-c", ".v", "other"]]:
            with self.assertRaisesRegex(AssertionError, "wrong invocation"):
                inventory.check_invocation(key, "serial", prefix, prefix + flags, self.fixtures[0], key[1])

    def test_historical_result_types_and_first_error(self):
        key = "two-input-errors/rows.jsonl/structured"
        self.assertEqual([65, 65], self.data["observations"][key][:2])
        for invalid in [None, [], [True, "", ""], [5, 0, ""], [5, "", None]]:
            self.data["results"][65] = invalid
            with self.assertRaisesRegex(AssertionError, "invalid result tuple at index 65"):
                inventory.validate_evidence(self.data)
        for column in (0, 1):
            self.data = inventory.evidence()
            self.data["observations"][key][column] = 30
            with patch.object(Path, "read_text", return_value=json.dumps(self.data)):
                self.both_reject(f"{key}/{inventory.COLUMNS[column]}: recorded result")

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

    def test_duplicate_evidence_key_before_json_decoding_loses_it(self):
        key = "keys/rows.jsonl/ordinary"
        cell = f"{json.dumps(key)}: {json.dumps(self.data['observations'][key])}"
        raw = json.dumps(self.data).replace(cell, f"{cell}, {cell}", 1)
        self.assertNotEqual(raw, json.dumps(self.data))
        with patch.object(Path, "read_text", return_value=raw):
            with self.assertRaisesRegex(AssertionError, f"duplicate evidence key {key}"):
                inventory.evidence()

    def test_recorded_inventory_and_invocation_counts(self):
        cells = list(inventory.EXPECTED)
        for altered in [cells[:-1], cells + cells[:1], cells[:-1] + cells[:1]]:
            with self.assertRaises(AssertionError):
                inventory.exact("invocations", inventory.EXPECTED, altered)
        with self.assertRaisesRegex(AssertionError, "duplicate evidence key"):
            inventory.unique([("key", 1), ("key", 1)])


if __name__ == "__main__":
    unittest.main()
