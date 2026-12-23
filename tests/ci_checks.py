"""Exercise the PR job in an isolated tree with deliberately broken inputs."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def check_differential_failure(work):
    program = work / "mismatch"
    program.write_text("""#!/bin/sh
case "$2" in
    "def ordinary:"*) echo ordinary; exit 0 ;;
    *) echo optimized; echo diagnostic >&2; exit 5 ;;
esac
""")
    program.chmod(0o755)
    output = work / "differential"
    run = subprocess.run([sys.executable, ROOT / "tests/differential.py", program, "--output", output],
                         capture_output=True, text=True)
    if not run.returncode or "projection seed=617 differs" not in run.stderr:
        raise AssertionError(f"expected a differential failure, got {run.returncode}\n{run.stderr}")
    report = json.loads((output / "failure.json").read_text())
    if (report["seed"], report["ordinary_status"], report["optimized_status"]) != (617, 0, 5):
        raise AssertionError(report)
    replay_failure(program, output, report)


def replay_failure(program, output, report):
    data = (output / "input.jsonl").read_bytes()
    if not data:
        raise AssertionError("missing comparison input")
    for mode in ("ordinary", "optimized"):
        replay = subprocess.run([program, *report[mode]], input=data, capture_output=True)
        if (replay.stdout != (output / f"{mode}.stdout").read_bytes()
                or replay.stderr != (output / f"{mode}.stderr").read_bytes()
                or replay.returncode != report[f"{mode}_status"]):
            raise AssertionError(f"could not replay {mode}")


def check_planner_failure(work):
    # Both commands return the same wrong bytes with the correct exit status.
    # Only the independent answer can catch this.
    program = work / "wrong answer"
    program.write_text("#!/bin/sh\necho 315\n")
    program.chmod(0o755)
    output = work / "planner"
    run = subprocess.run([sys.executable, ROOT / "tests/planner.py", program, "--output", output],
                         capture_output=True, text=True)
    if not run.returncode or "path.direct.success.compact differs" not in run.stderr:
        raise AssertionError(f"expected a planner failure, got {run.returncode}\n{run.stderr}")
    report = json.loads((output / "failure.json").read_text())
    if (report["case"] != "path.direct.success.compact" or report["fixture"] != "path.success"
            or report["program"] != str(program) or report["expected_status"] != 0
            or report["ordinary"] != ["-c", "def original: .; original | (.usage.total)"]
            or report["optimized"] != ["-c", ".usage.total"]
            or (output / "input.jsonl").read_bytes() != b'{"usage":{"total":314}}\n'
            or (output / "expected.stdout").read_bytes() != b"314\n"
            or (output / "expected.stderr").read_bytes() != b""):
        raise AssertionError(report)
    replay_failure(report["program"], output, report)


def main():
    with tempfile.TemporaryDirectory(prefix="rjaq-checks-") as tmp:
        work = Path(tmp)
        for directory in ("src", "scripts", "docs"):
            shutil.copytree(ROOT / directory, work / directory, ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("README.md", "README.zh-CN.md"):
            shutil.copy(ROOT / name, work)

        def check(code, diagnostic):
            run = subprocess.run(["./scripts/ci.sh", "check"], cwd=work, text=True, capture_output=True)
            log = run.stdout + run.stderr
            if run.returncode != code or diagnostic not in log:
                raise AssertionError(f"expected {code} and {diagnostic!r}, got {run.returncode}\n{log}")

        check(0, "Benchmark charts are up to date")
        main = work / "src/main.rt"
        source = main.read_text()
        main.write_text(source.replace("#![dialect(Rattle)]", "// missing dialect"))
        check(1, "src/main.rt must declare")
        main.write_text(source)
        roadmap = work / "docs/roadmap.zh-CN.md"
        roadmap.write_text(roadmap.read_text() + "\n999999\n")
        check(1, "Mismatch in docs/roadmap")
        check_differential_failure(work)
        check_planner_failure(work)
    print("Rejected both broken fixtures and replayed differential and planner failures")


if __name__ == "__main__":
    main()
