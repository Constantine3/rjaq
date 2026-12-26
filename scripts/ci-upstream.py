"""Run and verify the pinned upstream inventory on the CLI built by core."""
from pathlib import Path
import subprocess
import tempfile

from release import check_upstream, require, sha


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
        subprocess.run([candidate, "--run-tests", manual], check=True)


if __name__ == "__main__":
    main()
