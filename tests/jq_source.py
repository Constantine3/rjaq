"""Verify the jq 34f7186 test projection against a local source checkout."""
from hashlib import sha256
import json
import re
import subprocess

# jq.test:1641 in the archived transition only checked compilation.
# Its second invocation preserves the source input without editing history.
LARGE_REPEAT = "jq.test:1641"
REPEAT_INPUT = "probe.repeat/runtime"

# All seven tests/*.test and all 19 tests/modules files, including dotfiles.
FIXTURES = "5833f6e182528be9db3e7bf97c3fa23bfa1310da0a9c4903934475e9c99b1062"


def programs(path):
    # jq_test.c splits records on LF. Some programs contain other line separators.
    lines = iter(enumerate(path.read_bytes().split(b"\n"), 1))

    def skip(line):
        text = line.lstrip(b" \t")
        return not text or text.startswith(b"#")

    for number, line in lines:
        if skip(line):
            continue
        negative = line in (b"%%FAIL", b"%%FAIL IGNORE MSG")
        if negative:
            number, line = next(lines)
        stdin = "" if negative else next(lines)[1].decode() + "\n"
        for _, output in lines:
            if skip(output):
                break
        yield number, line.decode(), stdin, negative


def verify(root, jq, cases, data, env):
    tests = root / "tests"
    suites = sorted(tests.glob("*.test"))
    modules = tests / "modules"
    paths = sorted(p for p in modules.rglob("*") if p.is_file())
    hashes = {str(p.relative_to(root)): sha256(p.read_bytes()).hexdigest() for p in suites + paths}
    if sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() != FIXTURES:
        raise ValueError("Expected the pinned jq source fixtures")
    stored = json.loads((data / "modules.json").read_text())
    if stored != {str(p.relative_to(modules)): p.read_text() for p in paths}:
        raise ValueError("Module fixtures changed")

    total = 0
    for path in suites:
        rows = list(programs(path))
        p = subprocess.run([jq, "-L", "tests/modules", "--run-tests", path.relative_to(root)],
                           cwd=root, env=env, input=b"", capture_output=True, timeout=30)
        passed = f"{len(rows)} of {len(rows)} tests passed (0 malformed, 0 skipped)"
        lines = [int(n) for n in re.findall(rb" at line number (\d+)\n", p.stdout)]
        if p.returncode or passed.encode() not in p.stdout or lines != [r[0] for r in rows]:
            raise ValueError(f"jq --run-tests disagrees with projection of {path.name}")
        for number, query, stdin, negative in rows:
            name = f"{path.name}:{number}"
            flags, program, raw, expected = cases[REPEAT_INPUT if name == LARGE_REPEAT else name]
            if (flags, program, raw, expected[0] == 3) != ("-c", query, stdin, negative):
                raise ValueError(f"{name} differs from the jq suite")
        total += len(rows)
    print(f"Verified {total} original jq cases and locations with jq --run-tests")
