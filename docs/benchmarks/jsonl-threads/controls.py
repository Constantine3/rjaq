"""Check the recorded JSONL worker controls offline, independently of the timing summary."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import runpy

HERE = Path(__file__).resolve().parent
COUNTS = range(1, 9)
WIDE = ("empty-tail", "wide-first", "two-input-errors", "input-first", "evaluation-first")
# Freeze the two inventories and upgrade profile, even if the current CLI grows.
STABLE = """
    --arg --argjson --args --ascii-output --capabilities --check --color-output
    --compact-output --exit-status --explain --from --from-file --group-stats
    --help --in-place --indent --join-output --json-errors --jsonargs --library-path
    --max-group-bytes --max-groups --max-row-bytes --monochrome-output --no-spill --null-input
    --output --raw-input --raw-input0 --raw-output --raw-output0 --rawfile --run-tests
    --seq --slurp --slurpfile --sort-keys --spill-dir --stream --stream-errors
    --tab --to --unbuffered --version
""".split()
UPGRADE = """
    exit-false exit-empty raw-nul sequence option-end per-file stage-failure in-place-conflict
    dotfile explicit-csv explicit-json recovery stream-errors untagged stats-then-error
    unsupported_group_plan group_limit_exceeded group_budget_exceeded spill_disabled
    spill_io_error invalid_filter explain discovery
""".split()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def load(raw):
    def unique(pairs):
        fields = dict(pairs)
        assert len(fields) == len(pairs), "duplicate JSON field"
        return fields

    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def exact(actual, expected, label):
    # Preserve the distinction between integer counters and JSON booleans.
    if json.dumps(actual, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError(f"unexpected {label}")


def inventory(names):
    return dict(count=len(names), sha256=digest("\n".join(sorted(names)).encode("ascii")))


def upgrade(report, stable, candidate):
    def build(sha):
        return dict(version="0.19.0", agent_cli=True, discovery=True, sha256=sha)

    rows = [dict(id=name, outcome="pass", changed=[], before_errors=[], after_errors=[],
                 timed_out=[False, False]) for name in UPGRADE]
    rows[-1].update(outcome="addition", changed=["inventory"],
                    inventories=[inventory(STABLE), inventory([*STABLE, "--threads"])])
    exact(report, dict(schema=3, before=build(stable), after=build(candidate), cases=rows), "upgrade")


def dispatch(trace, stable, candidate):
    cpus = trace["cpus"]
    assert len(cpus) == 8 and cpus == sorted(set(cpus)) and all(type(c) is int and c >= 0 for c in cpus)
    launched = [[case, "rows.jsonl", mode] for case in WIDE for mode in ("ordinary", "structured")]
    ordered = [
        dict(request=n or "default", starts={"0": 90} if n < 2 else {"0": 80, str(n): 10},
             launched=[] if n < 2 else launched) for n in range(9)
    ]
    limits = dict(
        starts_by_cpus_and_request=[[min(n, k) if min(n, k) > 1 else 0 for n in COUNTS] for k in COUNTS],
        lookup_failure=dict(requested=8, cpu_limit=None, max_workers=0, plan="serial",
                            reason="process CPU limit unavailable"),
        transient_retry=2, launch_failure=[1, 2, 8],
    )
    sizes = {
        "multiple": 32768, "slurp": 5, "unbuffered": 16384, "in-place": 0, "output": 0,
        "existing": 0, "stateful": 53248, "raw": 98304, "color": 90112, "exit": 16384, "empty": 0,
        "tiny-join-first": 9, "tiny-join-last": 9, "tiny-json": 12, "tiny-join": 5,
        "oversized-record": 517, "oversized-reply": 1081352,
    }
    modes = {key: dict(starts=8 if key.startswith("oversized-") else 0,
                       status=5 if key == "existing" else 0, bytes=size) for key, size in sizes.items()}
    exact(trace, dict(stable=stable, candidate=candidate, cpus=cpus, ordered=ordered,
                      limits=limits, modes=modes), "dispatch replay")


def pairs(meta, raw):
    # Every request must have the same candidate's direct serial control in its own block.
    assert digest(raw) == meta["sha256"]
    assert meta["columns"][:7] == ["case", "input", "cpus", "program", "round", "position", "exit"]
    exact([meta["warmups"], meta["samples"]], [1, 5], "round counts")
    groups = {(name, mode, n) for name in meta["cases"] for mode in ("file", "pipe") for n in (1, 2, 4, 8)}
    assert len(groups) == 56
    starts = {}
    for name, mode, n in groups:
        key = f"{name}/{mode}/{n}"
        starts[key + "/default"] = 0
        enabled = mode == "file" and n > 1 and meta["cases"][name]["input"]["bytes"] >= 65536
        starts[key + "/request"] = n if enabled else 0
    exact(meta["dispatch"], starts, "timing controls")
    rows = map(load, raw.splitlines())
    for trial in range(6):
        remaining = groups.copy()
        while remaining:
            block = [next(rows) for _ in range(4)]
            key = block[0][:3]
            assert type(key[2]) is int
            remaining.remove(tuple(key))
            assert sorted(row[3] for row in block) == ["before", "default", "release", "request"]
            for pos, row in enumerate(block):
                assert len(row) == len(meta["columns"])
                exact(row[:7], [*key, row[3], trial, pos, 0], "matched block")
    assert list(rows) == []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=HERE)
    parser.add_argument("--candidate", type=Path, help="also hash the actual candidate file")
    parser.add_argument("--repo", type=Path, help="also verify the reviewed historical file identities")
    args = parser.parse_args()
    files = {name: (args.results / name).read_bytes()
             for name in ("manifest.json", "dispatch.json", "upgrade.json", "samples.jsonl")}
    if args.repo:
        history = runpy.run_path(str(args.repo / "scripts/benchmark_history.py"))["load_inventory"](args.repo)
        for name, data in files.items():
            entry = history[f"docs/benchmarks/jsonl-threads/{name}"]
            assert (len(data), digest(data)) == (entry.size, entry.sha256), name
    meta = load(files["manifest.json"])
    builds = meta["identities"]["programs"]
    stable, before, candidate = [builds[name]["sha256"] for name in ("release", "before", "candidate")]
    assert builds["release"]["tag"] == "v0.19.0"
    assert len({stable, before, candidate}) == 3
    assert all(re.fullmatch("[0-9a-f]{64}", sha) for sha in (stable, before, candidate))
    assert before == builds["before"]["verdict"] and candidate == builds["candidate"]["verdict"]
    if args.candidate:
        assert args.candidate.stat().st_size == builds["candidate"]["bytes"]
        assert digest(args.candidate.read_bytes()) == candidate
    dispatch(load(files["dispatch.json"]), stable, candidate)
    upgrade(load(files["upgrade.json"]), stable, candidate)
    pairs(meta, files["samples.jsonl"])
    print("Verified 810 ordered cases, 64 CPU/request pairs, 17 modes, 23 upgrades and 336 serial pairs")


if not __debug__:
    raise SystemExit("Run with Python assertions enabled")
if __name__ == "__main__":
    main()
