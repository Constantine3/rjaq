"""Run and verify the pinned upstream inventory on the CLI built by core."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from release import check_upstream, require, sha
from upstream import inventory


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
        check_upstream(report.read_bytes(), digest)
        require(sha(candidate) == digest, "CLI changed during the upstream run")
        require(manual.stat().st_size > 0, "no generated manual cases")
        print(f"Verified upstream inventory for SHA-256 {digest}. Replaying manual cases.", flush=True)
        replay = subprocess.run([candidate, "--run-tests", manual], stdout=subprocess.PIPE)
        sys.stdout.buffer.write(replay.stdout)
        sys.stdout.flush()
        replay.check_returncode()
        count, _ = inventory.RELEASE["docs/jq-tests.jq"]
        expected = f"{count} out of {count} tests passed".encode()
        lines = replay.stdout.splitlines()
        summaries = [line for line in lines if re.fullmatch(rb"\d+ out of \d+ tests passed", line.strip())]
        require(summaries == [expected] and lines[-1] == expected, "missing or incorrect manual replay summary")


if __name__ == "__main__":
    main()
