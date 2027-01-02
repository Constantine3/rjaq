"""Compare the streaming log plans with materialized input and, optionally, pinned jq."""
import argparse
import json
from pathlib import Path
import random
import subprocess

from jq_compatibility import ENV, PINS, digest

QUERIES = (
    "map(select(.ok)) | group_by(.id) | map(length)",
    "map(select(.ok)) | group_by(.id) | map({id:.[0].id,n:length,first:.[0].n})",
    "map(select(.p.x>.n)) | group_by(.obj.id) | map(max_by(.n) | .id)",
    "max_by(.id) | {n,id}", "max_by(.obj.id) | .p.x", "max_by(.id) | .p, .obj.id",
    "max_by(.) | [.id,.n]", "max_by(.id) | {id,again:.id}", "max_by(.id) | .[0]",
    "first | .obj.id", "last|.p.x", "[.[0].obj.id,.[-1].id]", ".[0,-1].p", "{id:.[0].id,end:.[-1]}",
    "map(select(.ok)|.p.x) | sort | .[-1]", "map(.obj.id) | sort | .[]",
    "[.[]|.id] | sort | .[(length * 0.95 | floor)]", "map(.id // 0) | sort | .[0,1,2]",
)


def sources():
    rng = random.Random(442671)

    def field():
        return rng.choice([None, True, False, 0, 3, 7, "雪", "a", [], [1], {}, dict(x=1, id=3), dict(id=None, x=7)])

    def row():
        if rng.random() < 0.08:
            return field()
        return dict(ignored="t" * rng.choice([0, 7, 320, 4148]), p=field(), obj=field(),
                    n=field(), id=field(), ok=rng.randrange(2) == 1)

    for i in range(64):
        data = b"".join(json.dumps(row(), ensure_ascii=False).encode() + b"\n" for _ in range(i % 17))
        malformed = i % 10 == 5
        structured = i % 4 == 3
        if malformed:
            data += b'{"bad":"\\q"}\n'
        if i % 13 == 7:
            data += b'{"id":4,"\\u0069d":2,"p":{"x":1},"p":2}\n'
        yield data, ["-ecs", *(["--json-errors"] if structured else [])], not (structured or malformed)


def run(program, args, data):
    r = subprocess.run([program, *args], env=ENV, input=data, timeout=15, capture_output=True)
    return r.returncode, r.stdout, r.stderr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--jq", type=Path)
    args = parser.parse_args()
    pinned, = [h for h, name in (s.split() for s in PINS.read_text().splitlines()) if name == "jq"]
    if args.jq and digest(args.jq) != pinned:
        parser.error("use the pinned official jq")
    ordinary = "def allrows: .; allrows | ({})"
    for query in QUERIES:
        for expr, plan in [(query, "aggregate"), (ordinary.format(query), "records")]:
            code, text, err = run(args.program, ["--explain", "-sc", expr], b"")
            if code or err or json.loads(text)["plan"] != plan:
                raise ValueError(f"wrong control plan for {expr}")
    total = refs = 0
    for i, (data, flags, shared) in enumerate(sources()):
        for query in QUERIES:
            actual = run(args.program, [*flags, query], data)
            controls = [("records", args.program, ordinary.format(query))]
            if args.before:
                controls.append(("before", args.before, query))
            if args.jq and shared:
                refs += 1
                controls.append(("jq", args.jq, query))
            for label, tool, expr in controls:
                expected = run(tool, [*flags, expr], data)
                if actual[0] < 0 or actual != expected:
                    raise ValueError(f"fixture {i}, {query} vs {label}: {actual!r} != {expected!r}")
            total += 1
    print(f"{total} matched materialized results, {refs} live jq comparisons")


if __name__ == "__main__":
    main()
