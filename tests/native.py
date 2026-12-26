"""Match the generated Rattle inventory to the results of one native run."""

from pathlib import Path
import re
import sys


def records(path):
    # Only LF separates records. Do not silently accept other control bytes.
    text = path.read_bytes().decode()
    if text and not text.endswith("\n"):
        raise ValueError(f"{path}: incomplete final record")
    return text.removesuffix("\n").split("\n") if text else []


def check(inventory, log):
    # The pinned test-list writer emits a 64-bit hex ID and a name, optionally
    # followed by "panics " and hex message bytes. An ignored test cannot pass.
    ids, remaining = set(), set()
    for number, line in enumerate(records(inventory), 1):
        match = re.fullmatch(r"([0-9a-f]{16}) (\S+)(?: panics (?:[0-9a-f]{2})*)?", line)
        if not match or not match[2].isprintable():
            raise ValueError(f"{inventory}:{number}: ignored or invalid test {line!r}")
        test_id, name = match.groups()
        if test_id in ids or name in remaining:
            raise ValueError(f"{inventory}:{number}: duplicate test ID or name {line!r}")
        ids.add(test_id)
        remaining.add(name)
    if not ids:
        raise ValueError(f"{inventory}: empty test list")

    lines = records(log)
    # A direct harness run has no Bazel preamble.
    header = ['exec ${PAGER:-/usr/bin/less} "$0" || exit 1', "Executing tests from //:rjaq_test"]
    if len(lines) >= 3 and lines[:2] == header and re.fullmatch("-+", lines[2]):
        lines = lines[3:]
    for line in lines[:-1]:
        match = re.fullmatch(r"ok[ \t]+(\S+)", line)
        if not match or match[1] not in remaining:
            raise ValueError(f"{log}: failed, unexpected or repeated test {line!r}")
        remaining.remove(match[1])
    if remaining:
        raise ValueError(f"{log}: missing result for {min(remaining)}")
    if not lines or lines[-1] != f"{len(ids)} passed, 0 failed":
        raise ValueError(f"{log}: missing or incorrect summary for {len(ids)} tests")
    return len(ids)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(f"Usage: {sys.argv[0]} TEST_LIST TEST_LOG")
    try:
        count = check(Path(sys.argv[1]), Path(sys.argv[2]))
    except (OSError, ValueError) as error:
        sys.exit(f"Native test check failed: {error}")
    print(f"Verified all {count} generated native tests ran exactly once")
