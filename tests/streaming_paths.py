"""Check executable selection in the streaming runner without a build."""

from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import streaming


class StreamingPaths(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temp.name)
        for name in ("rjaq", "bin/rjaq", "bin/missing", "with spaces/rjaq"):
            path = Path(name)
            path.parent.mkdir(exist_ok=True)
            path.write_text('#!/bin/sh\necho "$0" >> calls\n')
            path.chmod(0o755)

    def invoke(self, *args):
        # Run one ordinary/streaming pair and its optional baseline. Keep the
        # real argument parser, subprocess calls and executable lookup.
        def skip(*args):
            return 0

        checks = patch.multiple(streaming, check_sequences=skip, check_filters=skip, check_limits=skip,
                                chain=lambda *cases: [(".", b"1", False)])
        with patch.dict(os.environ, PATH="bin"), checks:
            with patch.object(sys, "argv", ["streaming.py", *args]), redirect_stdout(io.StringIO()):
                streaming.main()

    def calls(self):
        return Path("calls").read_text().splitlines()

    def test_explicit_candidate(self):
        self.invoke("./rjaq", "--baseline", "with spaces/rjaq")
        self.assertEqual(self.calls(), ["./rjaq", "./rjaq", "with spaces/rjaq"])

    def test_explicit_baseline(self):
        self.invoke("with spaces/rjaq", "--baseline", "./rjaq")
        self.assertEqual(self.calls(), ["with spaces/rjaq", "with spaces/rjaq", "./rjaq"])

    def test_bare_names_search_path(self):
        self.invoke("rjaq", "--baseline", "rjaq")
        self.assertEqual(self.calls(), ["bin/rjaq"] * 3)

    def test_missing_candidate(self):
        with self.assertRaises(FileNotFoundError) as error:
            self.invoke("./missing")
        self.assertEqual(error.exception.filename, "./missing")
        self.assertFalse(Path("calls").exists())

    def test_missing_baseline(self):
        with self.assertRaises(FileNotFoundError) as error:
            self.invoke("./rjaq", "--baseline", "./missing")
        self.assertEqual(error.exception.filename, "./missing")
        self.assertEqual(self.calls(), ["./rjaq", "./rjaq"])

    def test_empty_baseline_is_not_skipped(self):
        with self.assertRaises(OSError):
            self.invoke("./rjaq", "--baseline", "")


if __name__ == "__main__":
    unittest.main()
