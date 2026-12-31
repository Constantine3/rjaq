"""Exercise the same command matrix on independent, nonperiodic small examples."""

import argparse
import json
import os
import runpy
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUN = runpy.run_path(str(ROOT / "run.py"))
COLUMNS = ("job", "exit", "sent", "stdout", "stderr", "output", "match")


def examples(folder, original):
    """Use distinct offsets per filename, reverse the key order and start with a miss."""

    def dump(items):
        return "".join(
            json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n" for item in items
        ).encode()

    result = {}
    for case, job in original.items():
        name = job["input"]["path"]
        numbers = {
            "rows.jsonl": [19, 7, 5, 7, 9, 23, 2],
            "skew.jsonl": [31, 11, 5, 17, 1, 11, 4],
            "outlier.jsonl": [15, 3, 18, 3, 6, 10, 2],
            "tiny.jsonl": ["az", 7, "春", "az", 4, "Q", 0],
            "grow.jsonl": [8, 16, 1, 4, 8, 2, 5],
        }[name]
        records = [{"other": {"n": 100 + i}, "ok": i in (1, 3, 5), "n": n} for i, n in enumerate(numbers)]
        if case == "sparse":
            values = [7, 7, 23]
        elif case in ("repeat", "strings"):
            values = ["x" * n for n in numbers]
        else:
            values = numbers
        data, reference = dump(records), dump(values)
        out = job["output"]["path"]
        (folder / name).write_bytes(data)
        (folder / out).write_bytes(reference)
        describe = RUN["CASES"]["describe"]
        result[case] = dict(
            filter=job["filter"], input=describe(name, data), output=describe(out, reference)
        )
    return result


def check(paths, repo, results, cpu, work=None):
    if not __debug__:
        raise RuntimeError("Use Python without -O")
    os.sched_setaffinity(0, {cpu})
    RUN["IDENTITY"]["isolate"]()
    inventory = json.loads((ROOT / "programs.json").read_bytes())
    RUN["IDENTITY"]["files"](paths, inventory["programs"])
    meta = json.loads((results / "evidence.json").read_bytes())
    assert RUN["locked"](repo) == meta["hashes"]
    streams = []
    rows = []
    details = []
    collect = runpy.run_path(str(repo / RUN["LATENCY"]))["collect"]
    with tempfile.TemporaryDirectory(dir=work) as d:
        folder = Path(d)
        cases = examples(folder, meta["cases"])
        jobs = list(RUN["COMMANDS"]["jobs"](cases))
        assert jobs == meta["jobs"]
        ctx = paths, cases, jobs, streams, folder, collect
        for j, job in enumerate(jobs):
            if "skip" in job:
                continue
            row, detail = RUN["sample"](ctx, j, -2, len(rows))
            sample = dict(zip(RUN["COLUMNS"], row, strict=True))
            rows.append([sample[k] for k in COLUMNS])
            if detail:
                details.append(dict(job=j, **detail))
    RUN["IDENTITY"]["files"](paths, inventory["programs"])
    assert RUN["locked"](repo) == meta["hashes"]
    return dict(
        cpu=cpu,
        checked=RUN["now"](),
        cases=cases,
        columns=COLUMNS,
        streams=streams,
        rows=rows,
        failures=details,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path)
    parser.add_argument("repo", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("cpu", type=int)
    args = parser.parse_args()
    data = check(json.loads(args.paths.read_bytes()), args.repo, args.results, args.cpu)
    print(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
