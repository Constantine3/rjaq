"""Exercise the native JSON reader and writer with a reproducible input stream."""

import argparse
import json
import math
import random
import string
import subprocess


def documents():
    rng = random.Random(1402)
    alphabet = '雪🚀"[]{} !é\\' + string.ascii_letters + "".join(map(chr, range(32)))

    def text():
        return "".join(rng.choices(alphabet, k=rng.randrange(16)))

    def value(depth):
        tag = rng.randrange(8 if depth else 6)
        if tag == 0:
            return None
        if tag == 1:
            return rng.choice([True, False])
        if tag == 2:
            return rng.randrange(-(2**63), 2**63)
        if tag == 3:
            return math.ldexp(rng.uniform(-1, 1), rng.randrange(-1072, 1024))
        if tag < 6:
            return text()
        if tag == 6:
            return [value(depth - 1) for _ in range(rng.randrange(6))]
        return {text(): value(depth - 1) for _ in range(rng.randrange(6))}

    for _ in range(12_000):
        yield value(5)
    yield {str(i): i for i in range(1400)}


def check(program):
    def unique_object(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise AssertionError(f"record {i} has duplicate key {key!r}")
            obj[key] = value
        return obj

    values = list(documents())
    data = "\n".join(
        json.dumps(v, ensure_ascii=bool(i % 2), indent=2 if i % 11 == 0 else None)
        for i, v in enumerate(values)
    )
    result = subprocess.run([program, "-c", "."], input=data, encoding="utf-8",
                            stdout=subprocess.PIPE, check=True, timeout=60)
    lines = result.stdout.split("\n")
    if lines.pop() or len(lines) != len(values):
        raise AssertionError("expected one newline-terminated record per input")
    for i, (original, line) in enumerate(zip(values, lines)):
        # Re-encoding catches changes in types, key order and the sign of zero.
        decoded = json.loads(line, object_pairs_hook=unique_object)
        if json.dumps(decoded) != json.dumps(original):
            raise AssertionError(f"record {i} changed: {original!r} -> {line!r}")
    print(f"Passed {len(values)} JSON round trips")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", help="path to the rjaq binary")
    check(parser.parse_args().program)
