"""Independent malformed-record probes. Preserve prefix and diagnostics separately from valid timings."""

import json
import tempfile
from pathlib import Path


def inputs(folder, cases):
    # Keep the same file names and queries. An invalid value lies between two good values.
    # Both surrounding values pass the sparse predicate. Neither is a truthiness sentinel.
    leading = {"rows.jsonl": 3, "skew.jsonl": 7, "outlier.jsonl": 9, "tiny.jsonl": "雪", "grow.jsonl": 5}

    def wire(value):
        return (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode()

    result = {}
    for key, spec in cases.items():
        name = spec["input"]["path"]
        n = leading[name]
        good = wire(dict(n=n, ok=True))
        bad = b'{"n":2,"ok":true,"tail":[1,]}\n'
        later = wire(dict(n=17, ok=True))
        payload = good + bad + later
        try:
            json.loads(bad)
        except json.JSONDecodeError as error:
            assert error.lineno == 1 and error.colno == 27
        else:
            raise ValueError("malformed control accepted")
        data = folder / name
        data.write_bytes(payload)
        expected = wire("x" * n if key in ("repeat", "strings") else n)
        out = folder / spec["output"]["path"]
        out.write_bytes(expected)
        result[key] = dict(
            filter=spec["filter"],
            input=dict(path=name, bytes=len(payload)),
            output=dict(path=out.name, bytes=len(expected)),
        )
    return result


def check(ctx, sample, directory):
    paths, cases, jobs, _, folder, collect = ctx
    streams = []
    rows = []
    notes = {}
    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        root = Path(scratch)
        examples = inputs(root, cases)
        badctx = paths, examples, jobs, streams, root, collect
        for j, job in enumerate(jobs):
            if "skip" in job:
                continue
            row, detail = sample(badctx, j, -3, len(rows))
            rows.append(row)
            if detail:
                notes[str(j)] = detail
    (directory / "invalid.json").write_text(
        json.dumps(dict(streams=streams, rows=rows, notes=notes), separators=(",", ":"), ensure_ascii=False)
        + "\n"
    )
