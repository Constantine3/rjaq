"""Run and verify the pinned upstream inventory on the CLI built by core."""
from itertools import zip_longest
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from release import check_upstream, report_rows, require, sha
from upstream import inventory, oracles


def check_manual(report, output, queries):
    # check_upstream already verified a complete, unique set of case numbers.
    # Report rows can be shuffled and several cases can use the same filter.
    suite = "docs/jq-tests.jq"
    _, count = inventory.RELEASE[suite]
    filters = {}
    for label, row in report_rows("upstream.jsonl", report):
        if row["suite"] == suite:
            query = row.get("filter")
            require(isinstance(query, str) and query.strip(" \t") and "\n" not in query and "\r" not in query,
                    f"{label} invalid manual filter for case {row['case']}")
            filters[row["case"]] = b"Testing " + queries.get(row["case"], query).encode()

    # Only a physical LF ends a replay line. Preserve spaces and Unicode
    # separators inside the filter exactly as the CLI printed them.
    lines = output.removesuffix(b"\n").split(b"\n")
    expected = f"{count} out of {count} tests passed".encode()
    summaries = [line for line in lines if re.fullmatch(rb"\d+ out of \d+ tests passed", line.strip())]
    require(summaries == [expected] and lines[-1] == expected, "missing or incorrect manual replay summary")
    ordered = (filters[i] for i in range(1, count + 1))
    for i, (want, got) in enumerate(zip_longest(ordered, lines[:-1]), 1):
        if want != got:
            raise ValueError(f"manual replay case {i}: expected {want!r}, got {got!r}")


def main():
    candidate = Path("bazel-bin/rjaq")
    digest = sha(candidate)
    require(digest == sha(candidate.with_suffix(".verdict")), "CLI differs from its verdict")
    with tempfile.TemporaryDirectory(prefix="rjaq-core-") as tmp:
        report = Path(tmp, "upstream.jsonl")
        manual = Path(tmp, "manual.tests")
        subprocess.run([
            "./scripts/test-upstream.sh", candidate, "--docs", "--manual", "--shell",
            "--units", "--cargo-tests", "--report", report, "--examples-dir", tmp,
        ], check=True)
        data = report.read_bytes()
        check_upstream(data, digest)
        require(sha(candidate) == digest, "CLI changed during the upstream run")
        require(manual.stat().st_size > 0, "no generated manual cases")
        print(f"Verified upstream inventory for SHA-256 {digest}. Replaying manual cases.", flush=True)
        manual, queries = oracles.replay(manual, (r for _, r in report_rows("upstream.jsonl", data)))
        replay = subprocess.run([candidate, "--run-tests", manual], stdout=subprocess.PIPE)
        sys.stdout.buffer.write(replay.stdout)
        sys.stdout.flush()
        replay.check_returncode()
        check_manual(data, replay.stdout, queries)


if __name__ == "__main__":
    main()
