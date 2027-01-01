"""Require compilable production faults to fail their own AnTT obligations.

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
    "identity": ("src/eval.rt", "eval-eval_leaf", "returns-clause-identity"),
    "empty": ("src/eval.rt", "eval-eval_leaf", "returns-clause-empty"),
    "comma": ("src/eval.rt", "eval-eval_comma", "returns-clause-comma"),
    "pipe": ("src/eval.rt", "eval-pipe_step", "returns-clause-dispatch"),
    "map": ("src/eval/calls.rt", "eval-calls-map_result", "returns-clause-one"),
    "catch": ("src/eval/product.rt", "eval-product-catch_step", "returns-clause-dispatch"),
    "stream": ("src/main.rt", "serial_records", "records-preserved"),
    "prepared": ("src/eval/paths.rt", "eval-paths-key_result", "returns-clause-dispatch"),
    "scope": ("src/validate.rt", "validate-same_symbol", "returns-clause-symbol"),
    "scope2": ("src/validate.rt", "validate-same_symbol", "returns-clause-symbol"),
    "binding": ("src/eval.rt", "eval-local_lookup", "returns-clause-nearest"),
    "binding2": ("src/eval.rt", "eval-bind_step", "returns-clause-scoped"),
}
LOCAL = {
    "binding2",
    "binding",
    "scope2",
    "scope",
    "prepared",
}
MATCH = "if matches!(expr, Expr::Id) { emit(input) }"
COMMA = "match visit((left, input)) {\n        Ok(()) => visit((right, input)),"
COMMITTED = "Ok(()) => {}\n                Err(error) => break Err(error),"
REPLAY = "if read(()).ok().flatten().is_some() { let _ = apply(&value); }"
PUSH = "map_push(out, value);"
FLATTEN = "if let Value::Array(items) = &value { out.extend_from_slice(items); } else { " + PUSH + " }"
MUTANTS = [
    ("identity", "missing-input", MATCH, MATCH.replace("Expr::Id", "Expr::Literal(_)")),
    ("identity", "swallowed-error", MATCH, MATCH.replace("emit(input)", "emit(input).or(Ok(()))")),
    ("empty", "extra-output", MATCH, MATCH.replace("Expr::Id", "Expr::Id | Expr::Empty")),
    ("comma", "swapped-branches", COMMA, "match visit((right, input)) {\n        Ok(()) => visit((left, input)),"),
    ("pipe", "dropped-result", "Ok(v) => next(Ok((right, v))),", "Ok(_) => Ok(()),"),
    ("pipe", "dropped-signal", "Err(s) => next(Err(s)),", "Err(_) => Ok(()),"),
    ("map", "extra-flatten", PUSH, FLATTEN),
    ("catch", "swallowed-break", "_ => body,", "Err(Signal::Break(_)) => Ok(()),\n        _ => body,"),
    ("stream", "replayed-record", COMMITTED, COMMITTED.replace("{}", "{ " + REPLAY + " }")),
    ("prepared", "deferred-key-read",
     "=> Err(Signal::Diagnostic(d, Origin::Input(log))),",
     "=> Ok(Err(Signal::Diagnostic(d, Origin::Input(log)))),"),
    ("scope", "ignored-arity",
     "(Name::Filter(a, i), Name::Filter(b, j)) => *a == *b && *i == *j,",
     "(Name::Filter(a, _), Name::Filter(b, _)) => *a == *b,"),
    ("scope2", "mixed-namespaces",
     "(Name::Label(a), Name::Label(b)) => *a == *b,",
     "(Name::Label(a), Name::Label(b)) | (Name::Var(a), Name::Label(b)) => *a == *b,"),
    ("binding", "lost-nearest",
     "if key == name { break Some(value); }",
     "if key == name { break Some(value).filter(|_| false); }"),
    ("binding2", "bound-as-input",
     "Ok(value) => next(Ok(((context, input), value))),",
     "Ok(value) => next(Ok(((context, value), value))),"),
]


def validate(controls, sources):
    edits = {}
    for kind, label, before, after in controls:
        original = sources[TARGETS[kind][0]]
        if not before or original.count(before) != 1:
            raise ValueError(f"review {label} against the current source")
        edits[label] = original.replace(before, after)
    # Overlapping snippets can produce the same implementation.
    if (not edits or len(edits) != len(controls) or set(sources.values()) & set(edits.values())
            or len(set(edits.values())) != len(edits)):
        raise ValueError("each negative control needs a distinct ID and a different implementation")
    return edits


def rejected(kind, bridge, exit_code, diagnosis):
    # An unrelated type error, broken toolchain or timeout is an infrastructure
    # failure. Require the solver diagnostic within this public proof body.
    _, function, obligation = TARGETS[kind]
    name = f"{function}-{obligation}"
    lines = bridge.splitlines()
    start, = [i for i, line in enumerate(lines) if line.startswith(name + " ")]
    end = next((i for i in range(start + 1, len(lines))
                if lines[i] and not lines[i][0].isspace()), len(lines))
    locations = re.findall(r"(?m)^\s*--> proofs/Lib\.antt:(\d+):\d+\s*$", diagnosis)
    if not (exit_code == 1 and diagnosis.count("error:") == 1
            and "`grind_qf` finds no proof" in diagnosis and len(locations) == 1
            and start < int(locations[0]) <= end):
        raise ValueError(f"expected rejection inside {name} (exit {exit_code})\n{diagnosis[:1200]}")


def build_rejected(project, env, binary):
    # Execute only the two rejected variants in the temporary project.
    rattle = "../rattle+/rattle"
    library = ROOT / "bazel-bin/external/rattle+/library"
    bodies = [library / dep / f"{dep}.rtb" for dep in ("core", "os", "access", "global", "alloc", "heap", "std")]
    subprocess.run([rattle, "object", "--crate-name", "rjaq", "--threads", "2", "-O3", "--whole-program",
                    "--output", binary + ".rts", "rjaq.rtb", *bodies], cwd=project, env=env, timeout=300, check=True)
    subprocess.run([rattle, "link", "--unproved", "--crate-name", "rjaq", "--output", binary, binary + ".rts"],
                   cwd=project, env=env, timeout=60, check=True)


def swallowed_break(project, env):
    build_rejected(project, env, "jump-mutant")
    query = "label $out | ((try (1,break $out,2) catch 9),3)"
    result = subprocess.run([project / "jump-mutant", "-nc", query], input=b"", capture_output=True,
                            cwd=project, env=env, timeout=10)
    if (result.returncode, result.stdout, result.stderr) != (0, b"1\n3\n", b""):
        raise ValueError(f"expected the swallowed break to expose 3: {result}")


def replayed_record(project, env):
    from semantic_replay import stream_runs

    build_rejected(project, env, "stream-mutant")
    for name, result in stream_runs(project / "stream-mutant", "-ec", "(., .) | .", b"1\n2\n3\n"):
        # The original also has six lines and status zero. Only the bytes differ.
        if (result.returncode, result.stdout, result.stderr) != (0, b"1\n1\n1\n1\n3\n3\n", b""):
            raise ValueError(f"missing committed-record replay on {name}: {result}")


def run(work):
    # Use Bazel's pinned driver, logic and standard library interfaces. Avoid
    # writing to the checkout, its runfiles or the developer's proof cache.
    driver = ROOT / "bazel-bin/rjaq.dev"
    for dep in driver.with_suffix(".dev.runfiles").glob("rattle+*"):
        (work / dep.name).symlink_to(dep)
    project = work / "project"
    project.mkdir()
    for name in ("src", "proofs", "specs"):
        shutil.copytree(ROOT / name, project / name)
    shutil.copyfile(driver, project / "rjaq.dev")
    sources = {name: (project / name).read_text() for name, _, _ in TARGETS.values()}
    bridge = (project / "proofs/Lib.antt").read_text()
    compiler = ["../rattle+/rattle", "bodies", "--threads", "2", "--crate-name", "rjaq"]
    for option, extension in (("--interface", "rti"), ("--codegen-interface", "rtc")):
        for dep in ("core", "std"):
            compiler.extend([option, f"../rattle+/library/{dep}/{dep}.{extension}"])
    compiler.extend(["--output", "rjaq.rtb", "--export-output", "rjaq.rtg", "src/main.rt"])
    env = dict(os.environ, RATTLE_DEV_STATE=str(work / "state"), LC_ALL="C.UTF-8")
    edits = validate(MUTANTS, sources)

    # Check the unmodified function before each group of isolated edits.
    def trial(path, function, text):
        (project / path).write_text(text)
        subprocess.run(compiler, cwd=project, check=True, env=env, timeout=180)
        return subprocess.run(["bash", "rjaq.dev", "--only", function],
                              cwd=project, env=env, text=True, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=600)

    for path, function in dict.fromkeys(TARGETS[k][:2] for k, *_ in MUTANTS):
        result = trial(path, function, sources[path])
        if result.returncode or "rjaq passes its trial" not in result.stdout:
            raise ValueError(f"unchanged {function} trial failed\n{result.stdout[:1200]}")
        for kind, label, _, _ in MUTANTS:
            if TARGETS[kind][:2] != (path, function):
                continue
            result = trial(path, function, edits[label])
            rejected(kind, bridge, result.returncode, result.stdout)
            if kind == "catch":
                swallowed_break(project, env)
            elif kind == "stream":
                replayed_record(project, env)
            namespace = "local" if kind in LOCAL else ("jq" if path.startswith("src/eval") else "rjaq")
            print(f"{namespace}.{kind}/{label}", flush=True)
        (project / path).write_text(sources[path])


if __name__ == "__main__":
    subprocess.run(["bazel", "build", "//:rjaq.dev"], cwd=ROOT, check=True)
    with tempfile.TemporaryDirectory() as directory:
        run(Path(directory))
