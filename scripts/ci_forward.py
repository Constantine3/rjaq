"""Check the verified source CLI against the pinned Linux release."""
from pathlib import Path
import subprocess
import sys
import tempfile

import release
import discovery
import upgrade


BASELINE = release.metadata("v0.17.0", "779e0872f6c762d834eb7c6bdd1e5dddeeb14a15b0d780055ce0d12229fed335")
PROFILE = ("--agent-cli", "both", "--discovery", "after", "--jq-slurp", "after")


def main():
    candidate = release.ROOT / "bazel-bin/rjaq"
    digest = release.sha(candidate.with_suffix(".verdict"))
    release.require(release.sha(candidate) == digest, "CLI differs from its verdict")
    release.require(digest != BASELINE["sha256"], "expected a distinct source build")
    print("Forward upgrade SHA-256: before", BASELINE["sha256"], "after", digest, flush=True)
    print("Replay from the repository root: python3 scripts/ci_forward.py", flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        old = release.previous_asset(work, BASELINE, None)
        after = upgrade.identity(candidate, 5)
        report = work / "report"
        subprocess.run([sys.executable, release.ROOT / "tests/upgrade.py", "--before", old,
                        "--after", candidate, *PROFILE, "--output", report], check=True)
        release.require(release.sha(candidate) == after["sha256"] == digest, "CLI changed during upgrade")
        release.require(release.sha(old) == BASELINE["sha256"], "control changed during upgrade")
        identity = dict(before=dict(version=BASELINE["version"], sha256=BASELINE["sha256"], agent_cli=True),
                        after=dict(after, agent_cli=True))
        release.check_upgrade_report((report / "report.json").read_bytes(), identity, None, discovery.OPTIONS,
                                     release.SLURP_CHANGES)
        print(f"Verified {len(release.UPGRADE_CASES)} cases including combined slurp and discovery addition ({len(discovery.OPTIONS)} options)")


if __name__ == "__main__":
    main()
