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
    "offline": ("src/cli.rt", "cli-text_file", "bind-effects"),
    "install": ("src/main.rt", "install", "rename-allowed"),
    "simd": ("src/json/scan.rt", "json-scan-mask_index", "returns-clause-mask"),
    "channel": ("src/file_jobs/window.rt", "file_jobs-window-coalesce", "returns-clause-channel"),
    "jobs": ("src/file_jobs.rt", "file_jobs-combine", "returns-clause-turn"),
    "files": ("src/file_jobs.rt", "file_jobs-next", "returns-clause-order"),
    "publish": ("src/output/batch.rt", "output-batch-settle", "returns-clause-outcome"),
    "leaf": ("src/json.rt", "json-remember_hit", "returns-clause-replace"),
    "column": ("src/aggregate/ordered.rt", "aggregate-ordered-project", "returns-clause-one"),
    "ends": ("src/aggregate/ordered.rt", "aggregate-ordered-remember", "returns-clause-ends"),
    "maxima": ("src/aggregate/winner.rt", "aggregate-winner-replace_best", "returns-clause-decision"),
    "filtered": ("src/aggregate/ordered.rt", "aggregate-ordered-feed", "returns-clause-route"),
    "planner": ("src/planner.rt", "planner-constant_default", "returns-clause-independent"),
    "path-key": ("src/json.rt", "json-retain_path_key", "returns-clause-selected"),
    "identity": ("src/eval.rt", "eval-eval_leaf", "returns-clause-identity"),
    "empty": ("src/eval.rt", "eval-eval_leaf", "returns-clause-empty"),
    "comma": ("src/eval.rt", "eval-eval_comma", "returns-clause-comma"),
    "pipe": ("src/eval.rt", "eval-pipe_step", "returns-clause-dispatch"),
    "map": ("src/eval/calls.rt", "eval-calls-map_result", "returns-clause-one"),
    "reduce": ("src/eval/fold.rt", "eval-fold-reduce_turn", "returns-clause-advance"),
    "recursion": ("src/eval/machine.rt", "eval-machine-restart", "returns-clause-lexical"),
    "catch": ("src/eval/product.rt", "eval-product-catch_step", "returns-clause-dispatch"),
    "protected": ("src/eval/product.rt", "eval-product-try_signal", "returns-clause-dispatch"),
    "update": ("src/eval/update.rt", "eval-update-edit_slot", "returns-clause-pathless"),
    "stream": ("src/main.rt", "serial_records", "records-preserved"),
    "computed": ("src/eval/paths.rt", "eval-paths-index_step", "returns-clause-indexed"),
    "prepared": ("src/eval/paths.rt", "eval-paths-key_result", "returns-clause-dispatch"),
    "scope": ("src/validate.rt", "validate-same_symbol", "returns-clause-symbol"),
    "scope2": ("src/validate.rt", "validate-same_symbol", "returns-clause-symbol"),
    "binding": ("src/eval.rt", "eval-local_lookup", "returns-clause-nearest"),
    "binding2": ("src/eval.rt", "eval-bind_step", "returns-clause-scoped"),
    "constructor": ("src/eval.rt", "eval-constructor", "returns-clause-one"),
    "array_push": ("src/eval.rt", "eval-array_push", "returns-clause-one"),
    "array_collect": ("src/eval.rt", "eval-array_collect", "returns-clause-collection"),
    "field_pair": ("src/eval.rt", "eval-field_pair", "returns-clause-order"),
    "object_key": ("src/json.rt", "json-object_key", "returns-clause-split"),
    "write_slot": ("src/json.rt", "json-write_slot", "returns-clause-order"),
}
LOCAL = {
    "offline",
    "install",
    "simd",
    "channel",
    "jobs",
    "files",
    "publish",
    "leaf",
    "column",
    "ends",
    "maxima",
    "filtered",
    "computed",
    "protected",
    "write_slot",
    "object_key",
    "field_pair",
    "array_collect",
    "array_push",
    "constructor",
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
CONSTANT = "Expr::Empty => true,\n        Expr::Literal(v) => !matches!"
MATCHED_KEY = "else if matched {\n        true\n    } else {\n        crate::ops::string_key(key, name)"
MUTANTS = [
    ("identity", "missing-input", MATCH, MATCH.replace("Expr::Id", "Expr::Literal(_)")),
    ("offline", "unexpected-socket", "pub fn text_file(path: &str) -> Result<String, Failure> {",
     "pub fn text_file(path: &str) -> Result<String, Failure> {\n    let _ = std::net::UdpSocket::bind(\"127.0.0.1:0\");"),
    ("install", "rename-on-error", "    let status = written?;",
     "    if written.is_err() { let _ = fs::rename(temp, path); }\n    let status = written?;"),
    ("simd", "ignored-control", "bytes.simd_lt(Simd::splat(32))",
     "bytes.simd_lt(Simd::splat(31))"),
    ("channel", "mixed-streams", "if part.0 != diagnostic { return false; }",
     "if part.0 != diagnostic && !diagnostic { return false; }"),
    ("jobs", "lost-error", "previous.1 || failed",
     "failed"),
    ("files", "last-first", "if workers.is_empty() { None } else { Some(workers.remove(0)) }",
     "workers.pop()"),
    ("publish", "lost-write-error", "    published?;\n    status",
     "    let _ = published;\n    status"),
    ("leaf", "inverted-hit", "if hit { *last = candidate; }",
     "if !hit { *last = candidate; }"),
    ("column", "lost-prefix", "Ok(Some(value)) => { items.push(value); Ok(()) }",
     "Ok(Some(value)) => { items.clear(); items.push(value); Ok(()) }"),
    ("ends", "lost-first", "if items.len() == 2 { items.pop(); }",
     "if items.len() == 2 { items.remove(0); }"),
    ("maxima", "first-max-tie", "Some(vote) => ops::prefer_order(vote, maximum),",
     "Some(Ordering::Equal) => false, Some(vote) => ops::prefer_order(vote, maximum),"),
    ("filtered", "lost-filter-error", "(Err(e), _) | (_, Err(e)) => Err(e),",
     "(Err(e), _) => Err(e), (Ok(p), Err(_)) => Ok(p),"),
    ("identity", "swallowed-error", MATCH, MATCH.replace("emit(input)", "emit(input).or(Ok(()))")),
    ("empty", "extra-output", MATCH, MATCH.replace("Expr::Id", "Expr::Id | Expr::Empty")),
    ("comma", "swapped-branches", COMMA, "match visit((right, input)) {\n        Ok(()) => visit((left, input)),"),
    ("pipe", "dropped-result", "Ok(v) => next(Ok((right, v))),", "Ok(_) => Ok(()),"),
    ("pipe", "dropped-signal", "Err(s) => next(Err(s)),", "Err(_) => Ok(()),"),
    ("map", "extra-flatten", PUSH, FLATTEN),
    ("reduce", "stale-accumulator", "Ok(Some(next)) => Ok(Progress::Tail(next)),",
     "Ok(Some(_)) => Ok(Progress::Tail(state)),"),
    ("recursion", "stale-locals", "*locals = bound;", "if !bound.is_empty() { *locals = bound; }"),
    ("catch", "swallowed-break", "_ => body,", "Err(Signal::Break(_)) => Ok(()),\n        _ => body,"),
    ("protected", "bypassed-product", "Signal::Break(id) => try_emit(id, downstream, jump),",
     "Signal::Break(_) => { *downstream = false; Ok(()) }"),
    ("planner", "sibling-default", CONSTANT, CONSTANT.replace("Expr::Empty", "Expr::Empty | Expr::Id")),
    ("path-key", "lost-match", MATCHED_KEY, MATCHED_KEY.replace("true", "false")),
    ("update", "shifted-deletion", "items.remove(index);", "items.remove(index.saturating_sub(1));"),
    ("stream", "replayed-record", COMMITTED, COMMITTED.replace("{}", "{ " + REPLAY + " }")),
    ("computed", "key-as-input", "    pipe_step(input, item, next)",
     "    let wrong = match &item { Ok(key) => *key, Err(_) => input };\n    pipe_step(wrong, item, next)"),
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
    ("constructor", "missing-constructor",
     "\n    emit(value)\n}",
     "\n    Ok(())\n}"),
    ("array_push", "last-only",
     "    items.push(item);\n    Ok(())",
     "    items.clear();\n    items.push(item);\n    Ok(())"),
    ("array_collect", "partial-array",
     "Ok(()) => Ok(items),\n        Err(signal) => Err(signal),",
     "Ok(()) => Ok(items),\n        Err(_) => Ok(items),"),
    ("field_pair", "reversed-field",
     "(Ok(k), Ok(v)) => Ok((k, v)),",
     "(Ok(k), Ok(v)) => Ok((v, k)),"),
    ("object_key", "big-key-coercion",
     "Value::Str(name) => Ok(name),\n        other => Err(other),",
     "Value::Str(name) => Ok(name),\n        Value::Big(name) => Ok(name),\n        other => Err(other),"),
    ("write_slot", "first-value-wins",
     "if let Some(field) = items.get_mut(pos) {\n        field.1 = value;",
     "if let Some(_) = items.get_mut(pos) {"),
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
    path, function, obligation = TARGETS[kind]
    if obligation.endswith(("-allowed", "-effects")):
        # Effect checks name a call in the executable. These mutants are
        # compiled in isolation. They must never be linked or executed.
        rule = "DoesNoMore" if obligation.endswith("-allowed") else "DoesNoOther"
        header = f"error: `{function}` has goals that its tactic doesn't prove"
        goals = re.findall(r"(?m)^    goal ([^,]+), line [0-9]+ : (\w+) ", diagnosis)
        sites = re.findall(r"(?m)^\s*--> (.+?):\d+:\d+\s*$", diagnosis)
        if (exit_code != 1 or diagnosis.count("error:") != 1 or not diagnosis.startswith(header + "\n")
                or sites != [path] or goals != [(obligation, rule)] or diagnosis.count("    goal ") != 1):
            raise ValueError(f"expected {function} to fail {obligation} (exit {exit_code})\n{diagnosis[:1200]}")
        return
    name = f"{function}-{obligation}"
    lines = bridge.splitlines()
    start, = [i for i, line in enumerate(lines) if line.startswith(name + " ")]
    end = next((i for i in range(start + 1, len(lines))
                if lines[i] and not lines[i][0].isspace()), len(lines))
    # A solver may return an explicit countermodel or report no proof.
    # Match the diagnostic itself, never an excerpt of source code below it.
    solver = re.search(
        r"(?m)^error: (?:[^\n]* — )?`grind_qf`(?: finds no proof(?:, but the goal may hold)?"
        r"|: the goal does not follow\.)\n[ \t]*--> proofs/Lib\.antt:(\d+):\d+[ \t]*$", diagnosis,
    )
    if not (exit_code == 1 and diagnosis.count("error:") == 1 and solver
            and len(re.findall(r"(?m)^[ \t]*--> ", diagnosis)) == 1
            and start < int(solver[1]) <= end):
        raise ValueError(f"expected rejection inside {name} (exit {exit_code})\n{diagnosis[:1200]}")


def build_rejected(project, env, binary):
    # Execute selected rejected variants only in the temporary project.
    rattle = "../rattle+/rattle"
    library = ROOT / "bazel-bin/external/rattle+/library"
    bodies = [library / dep / f"{dep}.rtb" for dep in ("core", "os", "access", "global", "alloc", "heap", "std")]
    subprocess.run([rattle, "object", "--crate-name", "rjaq", "--threads", "2", "-O3", "--whole-program",
                    "--output", binary + ".rts", "rjaq.rtb", *bodies], cwd=project, env=env, timeout=300, check=True)
    subprocess.run([rattle, "link", "--unproved", "--crate-name", "rjaq", "--output", binary, binary + ".rts"],
                   cwd=project, env=env, timeout=60, check=True)


def stale_accumulator(project, env):
    build_rejected(project, env, "reduce-mutant")
    query = "reduce (1,2) as $x (0; if $x==1 then .+$x else ((.+$x,.-$x)|.) end)"
    result = subprocess.run([project / "reduce-mutant", "-c", query], input=b"null\n", capture_output=True,
                            cwd=project, env=env, timeout=10)
    if (result.returncode, result.stdout, result.stderr) != (0, b"0\n", b""):
        raise ValueError(f"the next row did not receive the stale accumulator: {result}")


def stale_locals(project, env):
    build_rejected(project, env, "recursion-mutant")
    query = "1 as $x | def f: if . == 0 then $x else 2 as $x | . - 1 | f end; 3 as $x | f"
    result = subprocess.run([project / "recursion-mutant", "-c", query], input=b"2\n", capture_output=True,
                            cwd=project, env=env, timeout=10)
    if (result.returncode, result.stdout, result.stderr) != (0, b"2\n", b""):
        raise ValueError(f"expected the leaked local to expose 2: {result}")


def swallowed_break(project, env):
    build_rejected(project, env, "jump-mutant")
    query = "label $out | ((try (1,break $out,2) catch 9),3)"
    result = subprocess.run([project / "jump-mutant", "-nc", query], input=b"", capture_output=True,
                            cwd=project, env=env, timeout=10)
    if (result.returncode, result.stdout, result.stderr) != (0, b"1\n3\n", b""):
        raise ValueError(f"expected the swallowed break to expose 3: {result}")


def bypassed_product(project, env):
    build_rejected(project, env, "protected-mutant")
    # Put the jump in the right operand, which jq evaluates first. Rethrow
    # from the handler so jq 1.8.2 and versions with the lexical jump fix agree.
    query = "label $o | (1 + (try (2,break $o) catch break $o)),42"
    for binary, expected in [(ROOT / "bazel-bin/rjaq", b"3\n"), (project / "protected-mutant", b"3\n42\n")]:
        result = subprocess.run([binary, "-ce", query], input=b"10\n", capture_output=True,
                                cwd=project, env=env, timeout=10)
        if (result.returncode, result.stdout, result.stderr) != (0, expected, b""):
            raise ValueError(f"expected {expected!r} from the protected product: {result}")


def shifted_deletion(project, env):
    # Both implementations succeed and emit one array of the same length.
    build_rejected(project, env, "update-mutant")
    result = subprocess.run([project / "update-mutant", "-c", ".[1] |= empty"],
                            input=b"[10,20,30,40]\n", capture_output=True, cwd=project, env=env, timeout=10)
    if (result.returncode, result.stdout, result.stderr) != (0, b"[20,30,40]\n", b""):
        raise ValueError(f"expected the shifted edit to delete the previous slot: {result}")


def replayed_record(project, env):
    from semantic_replay import stream_runs

    build_rejected(project, env, "stream-mutant")
    for name, result in stream_runs(project / "stream-mutant", "-ec", "(., .) | .", b"1\n2\n3\n"):
        # The original also has six lines and status zero. Only the bytes differ.
        if (result.returncode, result.stdout, result.stderr) != (0, b"1\n1\n1\n1\n3\n3\n", b""):
            raise ValueError(f"missing committed-record replay on {name}: {result}")


def key_as_input(project, env):
    build_rejected(project, env, "key-as-input")
    for query in ("7 as $x | .[(0,1)] | . + $x", "7 as $x | (0,1) as $i | .[$i] | . + $x"):
        run = subprocess.run(["./key-as-input", "-c", query], cwd=project, env=env, input=b"[10,20]\n",
                             capture_output=True, timeout=10)
        if (run.returncode, run.stdout, run.stderr) != (5, b"", b"jq: error (at <stdin>:1): Cannot index number with number (0)\n"):
            raise ValueError(f"expected the key to replace the original input for {query!r}: {run}")


def lost_sibling(project, env):
    from semantic_replay import stream_runs

    build_rejected(project, env, "planner-mutant")
    source = b'{"k":false,"sibling":42}\n'
    for name, result in stream_runs(project / "planner-mutant", "-ec", ".k // .", source, "path"):
        if (result.returncode, result.stdout, result.stderr) != (0, b'{"k":false}\n', b""):
            raise ValueError(f"missing dropped sibling on {name}: {result}")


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
            if kind == "reduce":
                stale_accumulator(project, env)
            elif kind == "recursion":
                stale_locals(project, env)
            elif kind == "catch":
                swallowed_break(project, env)
            elif kind == "protected":
                bypassed_product(project, env)
            elif kind == "stream":
                replayed_record(project, env)
            elif kind == "update":
                shifted_deletion(project, env)
            elif kind == "computed":
                key_as_input(project, env)
            elif kind == "planner":
                lost_sibling(project, env)
            namespace = "local" if kind in LOCAL else ("jq" if path.startswith("src/eval") else "rjaq")
            rule = "planner" if kind == "path-key" else kind
            print(f"{namespace}.{rule}/{label}", flush=True)
        (project / path).write_text(sources[path])


if __name__ == "__main__":
    subprocess.run(["bazel", "build", "//:rjaq.dev"], cwd=ROOT, check=True)
    with tempfile.TemporaryDirectory() as directory:
        run(Path(directory))
