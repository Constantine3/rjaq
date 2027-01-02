"""Compare jq CLI observations independently of the model replay expectations."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import resource
import subprocess
import sys
import tempfile

from jq_source import LARGE_REPEAT, REPEAT_INPUT
import semantic_replay

DATA = Path(__file__).resolve().parent / "jq"
PINS = DATA.parents[1] / "scripts/stable.sha256"
CHANNELS = ("exit", "stdout", "stderr")
STUDIES = ("model", "probe", "queue", "record", "effect")
ENV = dict(PATH="/usr/bin:/bin", TZ="UTC", LC_ALL="C.UTF-8", PAGER="less", NO_COLOR="1")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def family(name):
    if ".test:" in name:
        return "upstream"
    if name.startswith("probe.issue/"):
        return "queue"
    if name.startswith("probe.record/"):
        return "record"
    if name.startswith("probe.effect/"):
        return "effect"
    return "probe" if name.startswith("probe.") else "model"


def load(data=DATA):
    cases, gaps = {}, {}
    for line in (data / "cases.jsonl").read_text().splitlines():
        name, flags, program, stdin, expected = json.loads(line)
        require(name and name not in cases, f"Duplicate case {name}")
        require(flags in ("-c", "-ce", "-ec", "-nc", "-nce", "-sc", "-Rc"), f"{name} flags")
        require(isinstance(stdin, str) and isinstance(program, str), f"{name} input")
        require(len(expected) == 3 and type(expected[0]) is int
                and all(isinstance(x, str) for x in expected[1:]), f"{name} jq observation")
        cases[name] = (flags, program, stdin, expected)
    for line in (data / "gaps.jsonl").read_text().splitlines():
        name, channel, observed = json.loads(line)
        require(name in cases and channel in CHANNELS, f"Unknown gap {name} {channel}")
        require(channel not in gaps.setdefault(name, {}), f"Duplicate gap {name} {channel}")
        expected = cases[name][3][CHANNELS.index(channel)]
        require(observed != expected, f"{name} already matches jq on {channel}")
        gaps[name][channel] = observed

    upstream = [c for k, c in cases.items() if family(k) == "upstream"]
    require(len(upstream) == 879 and sum(c[3][0] == 3 for c in upstream) == 19,
            "Expected all seven jq suites including 19 compile failures")
    repeat = ("-c", "try (. * 1000000000) catch .")
    require(cases.get(LARGE_REPEAT) == (*repeat, "", [0, "", ""])
            and cases.get(REPEAT_INPUT) == (*repeat, '"abc"\n', [0, '"Repeat string result too long"\n', ""]),
            "Expected the original large repetition input and jq result")
    # Project only invocation and input. Never copy rjaq's expected observations.
    for group in (semantic_replay.CASES, semantic_replay.PRINTED_CASES):
        for rule, items in group.items():
            for index, (query, raw, _, *options) in enumerate(items, 1):
                key = f"{rule}/{index}"
                require(key in cases and cases[key][:3] ==
                        (options[0] if options else "-c", query, raw.decode()), f"Missing replay {key}")
    return cases, gaps


def modules(root, data=DATA):
    for name, contents in json.loads((data / "modules.json").read_text()).items():
        path = Path(name)
        require(not path.is_absolute() and ".." not in path.parts, f"Invalid module {name}")
        target = root / "tests/modules" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(contents)


def output(raw):
    if len(raw) <= 4096:
        try:
            return raw.decode()
        except UnicodeDecodeError:
            pass
    return {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}


def bound_repetition():
    # A regression previously generated 3 GB. Keep allocation failures
    # in the child and respect any tighter limits inherited from CI.
    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    bound = 384 << 20
    resource.setrlimit(resource.RLIMIT_AS, (bound if soft == resource.RLIM_INFINITY else min(soft, bound), hard))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def observe(binary, name, case, root):
    flags, query, stdin, _ = case
    upstream = family(name) == "upstream" or name == REPEAT_INPUT
    args = ["-L", "tests/modules", flags, "--"] if upstream else [flags]
    if name.startswith("probe.jaq/"):
        args = [flags, "--"]
    limit = bound_repetition if name == LARGE_REPEAT or name.startswith("probe.repeat/") else None
    p = subprocess.run([binary, *args, query], input=stdin.encode(), capture_output=True,
                       timeout=15, cwd=root, env=ENV, preexec_fn=limit)
    require(p.returncode >= 0, f"{name} failed with signal {-p.returncode}")
    err = p.stderr
    if name == "jq.test:1982":
        # jq includes the absolute path of this imported module in the diagnostic.
        err = err.replace(str(root).encode() + b"/tests/modules/", b"tests/modules/")
    return [p.returncode, output(p.stdout), output(err)]


def differences(expected, actual):
    return {k: v for k, x, v in zip(CHANNELS, expected, actual, strict=True) if x != v}


def compare(cases, gaps, root, binary, jq, strict):
    counts = {group: Counter() for group in ("upstream", *STUDIES)}
    failed = []
    for name, case in cases.items():
        expected = case[3]
        if jq:
            reference = observe(jq, name, case, root)
            require(reference == expected, f"{name} pinned jq changed: {reference!r}")
        observed = observe(binary, name, case, root)
        diff = differences(expected, observed)
        group = counts[family(name)]
        group["exact" if not diff else "stderr only" if observed[:2] == expected[:2]
              else "output or exit"] += 1
        known = gaps.get(name, {})
        if diff != known or (strict and diff):
            failed.append(f"{name}: jq {expected!r}, observed {observed!r}, recorded gaps {known!r}")
    for label, n in counts.items():
        print(f"jq {label}: {n['exact']} exact, {n['output or exit']} stdout or exit differences, "
              f"{n['stderr only']} stderr only")
    print(f"Reference: {'pinned jq replay' if jq else 'recorded jq'}.")
    require(not failed, f"{len(failed)} jq compatibility checks failed\n" + "\n".join(failed[:12]))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def replay_audit(cases, root, binary, jq, jaq):
    """Replay the historical observations without constraining future fixes."""
    audit = json.loads((DATA / "audit.json").read_text())
    binaries = {"rjaq": binary, "jq": jq, "jaq": jaq.resolve()}
    for name, path in binaries.items():
        require(digest(path) == audit["sha256"][name], f"Expected archived {name}")
    require(audit["settings"] == ENV, "Audit environment changed")
    for group in STUDIES:
        for name, pair in audit[group].items():
            require(family(name) == group, f"Misclassified {name}")
            case = cases[name]
            for tool, program in binaries.items():
                expected = case[3] if tool == "jq" else pair[tool]
                require(observe(program, name, case, root) == expected, f"{name} archived {tool} changed")
        print(f"Reproduced {len(audit[group])} {group} observations on jq, jaq and {audit['revision'][:7]}")
    require(digest(binaries["jaq"]) == audit["sha256"]["jaq"], "Archived jaq changed")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("program", type=Path)
    p.add_argument("--jq", type=Path, help="also replay with the pinned official jq")
    p.add_argument("--source", type=Path, help="verify original jq fixtures and run --run-tests with --jq")
    p.add_argument("--audit-jaq", type=Path, help="only reproduce the archived studies with jaq and --jq")
    p.add_argument("--strict", action="store_true", help="fail even on recorded differences")
    a = p.parse_args()
    cases, gaps = load()
    binary = a.program.resolve()
    pinned, = [h for h, name in (s.split() for s in PINS.read_text().splitlines()) if name == "jq"]
    before = digest(binary)
    require(before != pinned, "Expected an rjaq candidate")
    jq = a.jq.resolve() if a.jq else None
    if jq:
        require(digest(jq) == pinned, "Expected the official jq from scripts/stable.sha256")
    if a.source:
        from jq_source import verify
        require(jq, "--source requires --jq")
        verify(a.source.resolve(), jq, cases, DATA, ENV)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        modules(root)
        if a.audit_jaq:
            require(jq and not a.strict, "--audit-jaq requires --jq and cannot replace --strict")
            replay_audit(cases, root, binary, jq, a.audit_jaq)
        else:
            compare(cases, gaps, root, binary, jq, a.strict)
    require(before == digest(binary) and (not jq or digest(jq) == pinned), "Executable changed")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(f"jq compatibility: {error}")
