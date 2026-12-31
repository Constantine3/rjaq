"""Require compilable evaluator faults to fail their own AnTT obligations.

Run after the ordinary Rattle build. The trial here is an extra negative control.
It cannot issue a verdict or substitute for either full theorem check.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MATCH = "if matches!(expr, Expr::Id) { emit(input) }"
MUTANTS = [
    ("identity", "missing-input", MATCH.replace("Expr::Id", "Expr::Literal(_)")),
    ("identity", "swallowed-error", MATCH.replace("emit(input)", "emit(input).or(Ok(()))")),
    ("empty", "extra-output", MATCH.replace("Expr::Id", "Expr::Id | Expr::Empty")),
]


def validate(controls):
    labels = {label for _, label, _ in controls}
    replacements = {change for _, _, change in controls}
    if not controls or len(labels) != len(controls) or len(replacements) != len(controls) or MATCH in replacements:
        raise ValueError("each negative control needs a distinct ID and a different implementation")


def rejected(kind, bridge, exit_code, diagnosis):
    # An unrelated type error, broken toolchain or timeout is an infrastructure
    # failure. Require the solver diagnostic within this public proof body.
    name = f"eval-eval_leaf-returns-clause-{kind}"
    lines = bridge.splitlines()
    start, = [i for i, line in enumerate(lines) if line.startswith(name + " ")]
    end = next((i for i in range(start + 1, len(lines))
                if lines[i] and not lines[i][0].isspace()), len(lines))
    locations = re.findall(r"(?m)^\s*--> proofs/Lib\.antt:(\d+):\d+\s*$", diagnosis)
    if not (exit_code == 1 and diagnosis.count("error:") == 1
            and "`grind_qf` finds no proof" in diagnosis and len(locations) == 1
            and start < int(locations[0]) <= end):
        raise ValueError(f"expected rejection inside {name} (exit {exit_code})\n{diagnosis[:1200]}")


def run(work):
    # Use Bazel's pinned driver, logic and standard library interfaces. Avoid
    # writing to the checkout, its runfiles or the developer's proof cache.
    driver = ROOT / "bazel-bin/rjaq.dev"
    for dep in driver.with_suffix(".dev.runfiles").glob("rattle+*"):
        (work / dep.name).symlink_to(dep)
    project = work / "project"
    project.mkdir()
    for name in ("src", "proofs"):
        shutil.copytree(ROOT / name, project / name)
    shutil.copyfile(driver, project / "rjaq.dev")
    source = project / "src/eval.rt"
    original = source.read_text()
    bridge = (project / "proofs/Lib.antt").read_text()
    if original.count(MATCH) != 1:
        raise ValueError("review the identity and empty controls against the new evaluator")
    compiler = ["../rattle+/rattle", "bodies", "--threads", "2", "--crate-name", "rjaq"]
    for option, extension in (("--interface", "rti"), ("--codegen-interface", "rtc")):
        for dep in ("core", "std"):
            compiler.extend([option, f"../rattle+/library/{dep}/{dep}.{extension}"])
    compiler.extend(["--output", "rjaq.rtb", "--export-output", "rjaq.rtg", "src/main.rt"])
    env = dict(os.environ, RATTLE_DEV_STATE=str(work / "state"), LC_ALL="C.UTF-8")
    validate(MUTANTS)
    for kind, label, replacement in [("control", "original", MATCH), *MUTANTS]:
        source.write_text(original.replace(MATCH, replacement))
        subprocess.run(compiler, cwd=project, check=True, env=env, timeout=180)
        result = subprocess.run(["bash", "rjaq.dev", "--only", "eval-eval_leaf"],
                                cwd=project, env=env, text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=600)
        if kind == "control":
            if result.returncode or "rjaq passes its trial" not in result.stdout:
                raise ValueError(f"unchanged semantic trial failed\n{result.stdout[:1200]}")
        else:
            rejected(kind, bridge, result.returncode, result.stdout)
            print(f"jq.{kind}/{label}", flush=True)


if __name__ == "__main__":
    subprocess.run(["bazel", "build", "//:rjaq.dev"], cwd=ROOT, check=True)
    with tempfile.TemporaryDirectory() as directory:
        run(Path(directory))
