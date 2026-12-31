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
# Select the live function and named obligation independently of a diagnostic.
TARGETS = {
    "identity": ("eval_leaf", "identity"),
    "empty": ("eval_leaf", "empty"),
    "comma": ("eval_comma", "comma"),
    "pipe": ("pipe_step", "dispatch"),
}
MATCH = "if matches!(expr, Expr::Id) { emit(input) }"
COMMA = "match visit((left, input)) {\n        Ok(()) => visit((right, input)),"
MUTANTS = [
    ("identity", "missing-input", MATCH, MATCH.replace("Expr::Id", "Expr::Literal(_)")),
    ("identity", "swallowed-error", MATCH, MATCH.replace("emit(input)", "emit(input).or(Ok(()))")),
    ("empty", "extra-output", MATCH, MATCH.replace("Expr::Id", "Expr::Id | Expr::Empty")),
    ("comma", "swapped-branches", COMMA, "match visit((right, input)) {\n        Ok(()) => visit((left, input)),"),
    ("pipe", "dropped-result", "Ok(v) => next(Ok((right, v))),", "Ok(_) => Ok(()),"),
    ("pipe", "dropped-signal", "Err(s) => next(Err(s)),", "Err(_) => Ok(()),"),
]


def validate(controls, original):
    edits = {}
    for _, label, before, after in controls:
        if not before or original.count(before) != 1:
            raise ValueError(f"review {label} against the current evaluator")
        edits[label] = original.replace(before, after)
    # Overlapping snippets can produce the same implementation.
    if (not edits or len(edits) != len(controls) or original in edits.values()
            or len(set(edits.values())) != len(edits)):
        raise ValueError("each negative control needs a distinct ID and a different implementation")
    return edits


def rejected(kind, bridge, exit_code, diagnosis):
    # An unrelated type error, broken toolchain or timeout is an infrastructure
    # failure. Require the solver diagnostic within this public proof body.
    function, clause = TARGETS[kind]
    name = f"eval-{function}-returns-clause-{clause}"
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
    compiler = ["../rattle+/rattle", "bodies", "--threads", "2", "--crate-name", "rjaq"]
    for option, extension in (("--interface", "rti"), ("--codegen-interface", "rtc")):
        for dep in ("core", "std"):
            compiler.extend([option, f"../rattle+/library/{dep}/{dep}.{extension}"])
    compiler.extend(["--output", "rjaq.rtb", "--export-output", "rjaq.rtg", "src/main.rt"])
    env = dict(os.environ, RATTLE_DEV_STATE=str(work / "state"), LC_ALL="C.UTF-8")
    edits = validate(MUTANTS, original)

    # Check the unmodified function before each group of isolated edits.
    def trial(function, text):
        source.write_text(text)
        subprocess.run(compiler, cwd=project, check=True, env=env, timeout=180)
        return subprocess.run(["bash", "rjaq.dev", "--only", "eval-" + function],
                              cwd=project, env=env, text=True, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=600)

    for function in dict.fromkeys(TARGETS[k][0] for k, *_ in MUTANTS):
        result = trial(function, original)
        if result.returncode or "rjaq passes its trial" not in result.stdout:
            raise ValueError(f"unchanged {function} trial failed\n{result.stdout[:1200]}")
        for kind, label, _, _ in MUTANTS:
            if TARGETS[kind][0] != function:
                continue
            result = trial(function, edits[label])
            rejected(kind, bridge, result.returncode, result.stdout)
            print(f"jq.{kind}/{label}", flush=True)


if __name__ == "__main__":
    subprocess.run(["bazel", "build", "//:rjaq.dev"], cwd=ROOT, check=True)
    with tempfile.TemporaryDirectory() as directory:
        run(Path(directory))
