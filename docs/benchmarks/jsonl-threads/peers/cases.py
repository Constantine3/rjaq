"""Generate the ordered JSONL inputs and expected compact output for the worker survey."""

import argparse
import hashlib
import json
from pathlib import Path


SIZE = 32_768
REPEAT = '"x" * .n'
QUERIES = {
    "field": ("rows", ".n"),
    "sparse": ("rows", "select(.ok) | .n"),
    "skew": ("skew", ".n"),
    "outlier": ("outlier", ".n"),
    "tiny": ("tiny", ".n"),
    "repeat": ("grow", REPEAT),
    "strings": ("rows", REPEAT),
}


def line(value):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def describe(name, data):
    return {"path": name, "bytes": len(data), "rows": data.count(b"\n"),
            "sha256": hashlib.sha256(data).hexdigest()}


def generate(folder):
    """Create missing fixtures, verify existing ones and return the ordered manifest."""
    root = Path(folder)
    root.mkdir(parents=True, exist_ok=True)

    def save(name, data):
        dest = root / name
        if dest.exists():
            if dest.read_bytes() != data:
                raise ValueError(f"Different fixture already exists: {name}")
        else:
            dest.write_bytes(data)
        return describe(name, data)

    def record(i, width=48):
        return line({"n": i % 31 + 1, "ok": i % 32 == 0, "pad": "a" * width})

    # The ordinary rows and grow file reproduce the internal worker workloads.
    rows = [record(i) for i in range(SIZE)]
    normal = b"".join(rows)
    inputs = {"rows": save("rows.jsonl", normal)}
    for name, position, width in (("skew", 0, 393_216), ("outlier", SIZE // 2, 524_288)):
        altered = rows.copy()
        altered[position] = record(position, width)
        inputs[name] = save(name + ".jsonl", b"".join(altered))
    inputs["tiny"] = save("tiny.jsonl", b''.join(line({"n": n}) for n in ("a", 0, "雪")))
    inputs["grow"] = save("grow.jsonl", b'{"n":2}\n{"n":1048576}\n{"n":1}\n')

    # Derive bytes from the row index or literals without invoking any measured tool.
    numbers = [f"{i % 31 + 1}\n".encode() for i in range(SIZE)]
    field = b"".join(numbers)
    outputs = {
        "field": field,
        "sparse": b"".join(numbers[::32]),
        "skew": field,
        "outlier": field,
        "tiny": '"a"\n0\n"雪"\n'.encode(),
        "repeat": b'"xx"\n"' + b"x" * 1_048_576 + b'"\n"x"\n',
        "strings": b"".join(b'"' + b"x" * (i % 31 + 1) + b'"\n' for i in range(SIZE)),
    }
    result = {
        case: {"filter": query, "input": inputs[source], "output": save(case + ".out", outputs[case])}
        for case, (source, query) in QUERIES.items()
    }
    save("manifest.json", (json.dumps(result, indent=2) + "\n").encode())
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(generate(parser.parse_args().folder), indent=2))
