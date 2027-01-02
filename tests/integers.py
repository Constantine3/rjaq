"""Check signed integer arithmetic as exact decimal output, including overflow."""

import argparse
from fractions import Fraction
import itertools
import json
import sys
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
    if b:
        r = abs(a) % abs(b)
        rem = str(-r if a < 0 else r)
    else:
        shown = str(a)
        if len(shown) >= 30:
            shown = shown[:26] + "..."
        rem = json.dumps(f"number ({shown}) and number (0) cannot be divided (remainder) "
                         "because the divisor is zero")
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


def ratios():
    n = 5 * 10**307
    yield from [(5*n, 4*n), (3*n, 4*n), (-5*n, 2*n), (10**400, 10**400),
                (1, 2**1074), (3, 2**1075), (1, 2**1075), (2**52 - 1, 2**1074),
                (5, 5 * 2**1022), (0, n*4), (0, -n*4), (10**400, -3)]
    # Straddle midpoints at 1, the next binade, the normal/subnormal
    # boundary and overflow. A difference in the last digit must survive.
    scale = 10**400
    for a, b in [(2**53 + 1, 2**53), (2**53 + 3, 2**53), (2**54 - 1, 2**53),
                 (2**53 - 1, 2**1075), (1, 2**1075), (2**1024 - 2**970, 1)]:
        for delta in (-1, 0, 1):
            yield a * scale + delta, b * scale
    # Exact quarter-ulp steps at 1. The last tie carries into the exponent.
    q = 2**54
    for top in (q + 2, q + 3, q + 5, q + 6, 2*q - 3, 2*q - 2):
        for a, b in itertools.product((top, -top), (q, -q)):
            yield a * 10**320, b * 10**320
    rng = random.Random(400)
    for _ in range(160):
        digits = rng.choice([309, 310, 400, 750])
        gap = rng.choice([0, 1, 18, 253, 307, 308, 309, 323, 324, 325])
        a = rng.randrange(10**(digits - 1), 10**digits) * rng.choice([-1, 1])
        b = rng.randrange(1, 10**max(1, digits - gap)) * rng.choice([-1, 1])
        yield a, b
        yield b, a


def expected_ratio(a, b):
    if not a and b < 0:
        return -0.0
    try:
        return float(Fraction(a, b))
    except OverflowError:
        return -sys.float_info.max if (a < 0) != (b < 0) else sys.float_info.max


def check_division(program):
    def run(args, data=""):
        p = subprocess.run([program, *args], input=data, capture_output=True,
                           encoding="utf-8", timeout=30)
        if p.returncode or p.stderr or not p.stdout.endswith("\n"):
            raise AssertionError(f"division failed: {p.returncode}, {p.stderr!r}, {p.stdout!r}")
        return json.loads(p.stdout)

    values = list(ratios())
    inputs = run(["-c", "map(.[0] / .[1])"], json.dumps(values))
    literals = []
    # Bound the size of each filter argument independently of the total case count.
    for i in range(0, len(values), 16):
        code = ", ".join(f"{a} / ({b})" for a, b in values[i:i+16])
        literals.extend(run(["-cn", f"[{code}]"]))
    for (a, b), x, y in zip(values, inputs, literals, strict=True):
        expected = expected_ratio(a, b)
        if any(type(v) not in (int, float) or float(v).hex() != expected.hex() for v in (x, y)):
            raise AssertionError(f"{a} / {b}: expected {expected}, input {x}, literal {y}")

    # Even a numerator outside binary64 range must raise a catchable error.
    code = "[((., -., 0) | try (. / 0) catch .), . / 10.0, 10.0 / ., . % 7]"
    pos, neg, zero, mixed, tiny, rem = run(["-c", code], str(10**309))
    if ((mixed, tiny, rem) != (sys.float_info.max, 0.0, 10**309 % 7)
            or not all(msg.endswith("cannot be divided because the divisor is zero")
                       for msg in (pos, neg, zero))):
        raise AssertionError("division controls changed")
    print(f"{program} passed {len(values)} integer ratios as inputs and filter literals")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", help="path to the rjaq binary")
    parser.add_argument("--reference", help="also check a jaq executable")
    args = parser.parse_args()
    values = list(pairs())
    check(args.program, values)
    check_division(args.program)
    if args.reference:
        # jaq reports a different error message for remainder by zero.
        check(args.reference, [(a, b) for a, b in values if b])
