"""Exercise the evaluator check with captured CLI results."""

import json
import subprocess
import unittest
from unittest.mock import patch

import semantics


class EvaluatorOutput(unittest.TestCase):
    def check(self, rows, stdout, stderr=b"", status=0):
        result = subprocess.CompletedProcess([], status, stdout, stderr)
        pairs = [({"value": value}, value) for value in rows]
        with patch("subprocess.run", return_value=result) as run, patch("builtins.print"):
            semantics.check("example", {".value": pairs})
        source = "".join(json.dumps(v, ensure_ascii=False) + "\n" for v, _ in pairs)
        run.assert_called_once_with(["example", "-c", "--", ".value"], input=source.encode(),
                                    capture_output=True, timeout=15)

    def test_record_boundaries(self):
        for rows, output in (([1], b"1\n"), ([1, 2], b"1\n2\n")):
            self.check(rows, output)
            for index, byte in enumerate(output):
                if byte != 10:
                    continue
                for delimiter in ("", "\r", "\r\n", "\v", "\f", "\u0085", "\u2028", "\u2029", "\n\n"):
                    changed = output[:index] + delimiter.encode() + output[index + 1:]
                    with self.subTest(output=changed), self.assertRaisesRegex(AssertionError, r"\.value"):
                        self.check(rows, changed)
            for warning in (b"warning\n", b" ", b"\xff"):
                with self.subTest(warning=warning), self.assertRaisesRegex(AssertionError, r"\.value.*stderr"):
                    self.check(rows, output, stderr=warning)
            with self.assertRaisesRegex(AssertionError, r"\.value.*exited 5"):
                self.check(rows, output, status=5)

    def test_data_and_order(self):
        text = "a\u0085\u2028\u2029b"
        self.check([text], f'"{text}"\n'.encode())
        for output in (b"", b"1\n", b"1\n2\n3\n", b"2\n1\n", b"1\n3\n",
                       b"1\nbad\n", b'1\n"\xff"\n', b"1\n2\x00\n"):
            with self.subTest(output=output), self.assertRaisesRegex(AssertionError, r"\.value"):
                self.check([1, 2], output)


if __name__ == "__main__":
    unittest.main()
