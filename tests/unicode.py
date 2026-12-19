"""Test every valid Unicode scalar through JSON escapes and sample malformed input."""

import argparse
import json
import random
import subprocess


def escape(text, uppercase):
    # Python's UTF-16 encoder supplies the code units independently of rjaq.
    units = text.encode("utf-16-be").hex()
    if uppercase:
        units = units.upper()
    return "".join("\\u" + units[i:i + 4] for i in range(0, len(units), 4))


def corpus():
    rng = random.Random(0xD800)
    for start in range(0, 0x110000, 256):
        if 0xD800 <= start < 0xE000:
            continue
        text = "".join(chr(n) for n in range(start, start + 256))
        yield '"' + escape(text, rng.getrandbits(1)) + '"', text

    # Also exercise boundaries between unescaped UTF-8, JSON escapes and
    # adjacent high/low surrogate pairs in both object keys and values.
    alphabet = ['"', "\\", "\0", "\n", "a", "雪", "🚀", "\u0301", "\u2028",
                "\ud7ff", "\ue000", "\uffff", "\U00010000", "\U0010ffff"]
    for _ in range(512):
        text = "".join(rng.choices(alphabet, k=rng.randrange(1, 48)))
        mixed = "".join(escape(ch, rng.getrandbits(1)) if rng.getrandbits(1)
                        else json.dumps(ch, ensure_ascii=False)[1:-1] for ch in text)
        yield '{"' + mixed + '":"' + mixed + '"}', {text: text}


def invalid():
    for high in (0xD800, 0xD801, 0xD83D, 0xDBFF):
        prefix = f'"\\u{high:04x}'
        for suffix in ('"', 'a"', '\\\\"', '\\u"', '\\uDC0"'):
            yield prefix + suffix
        for bad in (0, 0xD7FF, 0xD800, 0xDBFF, 0xE000, 0xFFFF):
            yield prefix + f'\\u{bad:04X}"'
    for low in (0xDC00, 0xDE00, 0xDFFF):
        yield f'"\\u{low:04x}"'
        yield f'"\\u{low:04x}\\ud800"'
    for bad in "/:;@G`g~雪":
        for i in range(4):
            yield '"\\u' + "0" * i + bad + "0" * (3 - i) + '"'
    for literal in (r'"\u"', r'"\u0"', r'"\u00"', r'"\u000"', r'b"\x"', r'b"\x0"', r'b"\xgg"'):
        yield literal


def check(program, documents):
    stdin = "".join(line + "\n" for line, _ in documents).encode()
    result = subprocess.run([program, "-c", "."], input=stdin, capture_output=True, timeout=90)
    if result.returncode or result.stderr:
        raise AssertionError(f"{program} valid Unicode rejected: {result.stderr[:500]!r}")
    lines = result.stdout.split(b"\n")
    if lines.pop() or len(lines) != len(documents):
        raise AssertionError(f"{program} expected {len(documents)} complete JSON records")
    for i, (line, (_, expected)) in enumerate(zip(lines, documents)):
        if json.loads(line.decode("utf-8")) != expected:
            raise AssertionError(f"{program} changed record {i} starting with {expected!r}")

    data = 'b"' + "".join(f"\\x{i:02X}" for i in range(256)) + '"'
    result = subprocess.run([program, "-jr", "."], input=data.encode(), capture_output=True, timeout=5)
    if result.returncode or result.stderr or result.stdout != bytes(range(256)):
        raise AssertionError(f"{program} failed hexadecimal byte escape round trip")

    # Verify exact spelling as well as decoding. jaq uses byte escapes
    # outside printable ASCII and named escapes for backspace and form feed.
    special = {8: r"\b", 9: r"\t", 10: r"\n", 12: r"\f", 13: r"\r", 34: r'\"', 92: r"\\"}
    expected = 'b"' + "".join(special.get(i, chr(i) if 32 <= i < 127 else f"\\x{i:02x}")
                              for i in range(256)) + '"\n'
    result = subprocess.run([program, "-c", "."], input=data.encode(), capture_output=True, timeout=5)
    if result.returncode or result.stderr or result.stdout != expected.encode():
        raise AssertionError(f"{program} failed canonical byte-string output")
    text = "".join(chr(i) for i in range(256))
    raw = json.dumps(text, ensure_ascii=False).encode()
    result = subprocess.run([program, "-c", "."], input=raw, capture_output=True, timeout=5)
    if result.returncode or result.stderr or result.stdout != raw.replace(b"\x7f", b"\\u007f") + b"\n":
        raise AssertionError(f"{program} failed canonical control character output")

    malformed = list(invalid())
    for text in malformed:
        result = subprocess.run([program, "-c", "."], input=text.encode(), capture_output=True, timeout=5)
        if result.returncode != 5 or result.stdout or not result.stderr:
            raise AssertionError(f"{program} malformed escape {text!r}: {result}")
    print(f"{program} passed 1,112,064 scalar escapes, 512 mixed records, "
          f"256 byte escapes and {len(malformed)} malformed records")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", help="path to the rjaq binary")
    parser.add_argument("--reference", help="also check a jaq executable")
    args = parser.parse_args()
    records = list(corpus())
    check(args.program, records)
    if args.reference:
        check(args.reference, records)
