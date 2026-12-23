"""Compare the optimized CLI with the ordinary evaluator, including failures."""

import argparse
import json
from pathlib import Path
import random
import subprocess

SEEDS = (617, 701, 20261220)


def wire(rows):
    return b"".join(json.dumps(row, separators=(",", ":")).encode() + b"\n" for row in rows)


def cases(seed):
    rng = random.Random(seed)
    rows = [dict(run=i % 5, id=i % 83, seq=rng.randrange(4), n=rng.randrange(-20, 21),
                 tag=rng.choice(["ok", "retry", "error", None])) for i in range(570)]
    rng.shuffle(rows)
    data = wire(rows)
    projection = 'select(.tag == "error" and .n > -5) | {id,n}'
    yield "projection", [], projection, data, 0
    yield "projection-error", [], projection, data + b"1\n", 5
    base = "group_by([.run,.id]) | map(max_by(.seq) | {run,id,n,tag})"
    nested = "group_by(.run) | map({ids:(unique_by(.id)|length), values:(group_by(.id)|map(.[0].n))})"
    for limit in [2048, 1048576]:
        flags = ["-s", "--max-group-bytes", str(limit)]
        yield "pipeline", flags, base + " | group_by(.tag) | map(length)", data, 0
        yield "nested", flags, nested, data, 0
        yield "mixed", flags, nested, data + b'{"id":12.0,"n":null,"run":1}\n', 0
        yield "lookup", flags, base + " | group_by(.run) | map(map(.id) as $ids | {ids:$ids})", data, 0
        yield "late-error", flags, base + " | map(.n) | add", data + b'{"run":7,"n":"bad"}\n', 5
        yield "parse-first", flags, base, data + b'1\n{"id":', 5


def check(program, output, seed, name, flags, query, data, status):
    # A function definition prevents the input planner from fusing the filter.
    plain = ["-c", *(["-s"] if "-s" in flags else []), "def ordinary: .; ordinary | (" + query + ")"]
    optimized = ["-c", *flags, query]
    report = dict(seed=seed, case=name, ordinary=plain, optimized=optimized, expected_status=status)
    compare(program, output, report, data, (status,))


def compare(program, output, report, data, statuses, expected=None):
    """Run both argv lists on identical bytes and preserve a failing pair for replay."""
    results = {}
    for mode in ("ordinary", "optimized"):
        try:
            p = subprocess.run([program, *report[mode]], input=data, capture_output=True, timeout=30)
            results[mode] = (p.returncode, p.stdout, p.stderr)
        except subprocess.TimeoutExpired as error:
            report[mode + "_error"] = str(error)
            results[mode] = (None, error.stdout or b"", error.stderr or b"")
        except OSError as error:
            report[mode + "_error"] = str(error)
            results[mode] = (None, b"", b"")
    ordinary = results["ordinary"]
    if (ordinary[0] in statuses and ordinary == results["optimized"]
            and (expected is None or ordinary == expected)):
        return

    output.mkdir(parents=True, exist_ok=True)
    report["program"] = str(program)
    (output / "input.jsonl").write_bytes(data)
    if expected is not None:
        results["expected"] = expected
    for mode, (code, out, err) in results.items():
        report[mode + "_status"] = code
        (output / (mode + ".stdout")).write_bytes(out)
        (output / (mode + ".stderr")).write_bytes(err)
    (output / "failure.json").write_text(json.dumps(report, indent=2) + "\n")
    name = report["case"]
    if "seed" in report:
        name += f" seed={report['seed']}"
    raise AssertionError(f"{name} differs, see {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program")
    parser.add_argument("--output", type=Path, default=Path("out/ci/differential"))
    args = parser.parse_args()
    count = 0
    for seed in SEEDS:
        for case in cases(seed):
            check(args.program, args.output, seed, *case)
            count += 1
    print(f"{count} differential cases matched stdout, stderr and status for seeds {SEEDS}")


if __name__ == "__main__":
    main()
