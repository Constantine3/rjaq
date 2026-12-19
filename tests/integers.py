"""Check signed integer arithmetic as exact decimal output, including overflow."""

import argparse
import itertools
import random
import subprocess

LIMIT = 2**63


def pairs():
    bounds = [
        0, 1, -1, 2, -2, 10**9 - 1, 10**9, 10**9 + 1, -10**9,
        LIMIT - 1, LIMIT, LIMIT + 1, -LIMIT - 1, -LIMIT, -LIMIT + 1,
        10**27, -(10**27), 10**72 - 1, 1 - 10**72, 10**72 + 1,
    ]
    yield from itertools.product(bounds, repeat=2)
    rng = random.Random(745)
    lengths = [1, 8, 9, 10, 18, 19, 20, 27, 28, 36, 72, 128, 200]

    def number():
        bound = 10 ** rng.choice(lengths)
        return rng.randrange(1, bound) * rng.choice((-1, 1))

    for _ in range(600):
        yield number(), number()

    # A block contains two base-10^9 limbs. Probe both edges of each block,
    # long runs of carries, asymmetric cross products and exact remainders.
    base = 10**18
    for blocks in (1, 2, 3, 4, 8):
        boundary = base**blocks
        for delta in (-base + 1, -10**9, -1, 0, 1, 10**9, base - 1):
            a = boundary + delta
            for b in (base - 1, base, base + 1, boundary - 2, boundary + 2,
                      123456789876543210 * base + 987654321012345678):
                yield a, b
                yield -a, b
                yield a, -b
                yield -a, -b

    # Carry and borrow across all limbs, including zero-padded middle limbs.
    huge = 10**1000
    yield huge - 1, 1
    yield -huge, -1
    yield huge - 1, huge + 1
    yield -huge + 123, 10**503 - 1
    yield huge + 123, -10**503 + 1
    yield huge, 0


def output(a, b):
    # jaq's integer remainder has the sign of the dividend.
    r = abs(a) % abs(b) if b else 0
    rem = str(-r if a < 0 else r) if b else f'"cannot calculate {a} % 0"'
    return f"[{a + b},{a - b},{a * b},{rem}]"


def check(program, values):
    code = "[.[0] + .[1], .[0] - .[1], .[0] * .[1], (try (.[0] % .[1]) catch .)]"
    data = "".join(f"[{a},{b}]\n" for a, b in values)
    result = subprocess.run([program, "-c", "--", code], input=data,
                            capture_output=True, encoding="utf-8", timeout=60)
    if result.returncode or result.stderr:
        raise AssertionError(f"{program} exited {result.returncode} with {result.stderr}")
    lines = result.stdout.split("\n")
    if lines.pop() or len(lines) != len(values):
        raise AssertionError(f"{program} expected {len(values)} newline-terminated arrays")
    for (a, b), line in zip(values, lines):
        expected = output(a, b)
        if line != expected:
            raise AssertionError(f"{program} [{a},{b}] expected {expected}, got {line}")
    print(f"{program} passed {len(values) * 4} integer operations")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", help="path to the rjaq binary")
    parser.add_argument("--reference", help="also check a jaq executable")
    args = parser.parse_args()
    values = list(pairs())
    check(args.program, values)
    if args.reference:
        check(args.reference, values)
