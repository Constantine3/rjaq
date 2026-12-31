"""Reproduce the Linux x86-64 slot boundaries and error precedence with two verified CLIs."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import tempfile

QUERY = "group_by(.k)|map({id:.[0].k,n:length,t:(map(select(.ok))|length)})"
RESIDENT = ("three", "repeated", "mixed", "five")
KEYS = [[0, 1, 2], [0, 1, 2, 0, 1], [0, 1, 0, 1, 0, "x"], list(range(5))]
LIMITS = [range(314, 387), (487, 488), (559, 560, 561), (415, 416, 422)]
PRESERVE = b"preserve\n"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wire(value):
    return (json.dumps(value, separators=(",", ":")) + "\n").encode()


def cases():
    for label, keys, budgets in zip(RESIDENT, KEYS, LIMITS, strict=True):
        for amount in budgets:
            yield label, keys, amount, False
            if label == "three":
                yield label, keys, amount, True


def check(name, label, limit, broken, direct, status, data, dest, event, answer, count):
    code = None
    if broken:
        code = "invalid_input"
        assert (event["line"], event["byte"]) == (4, 3)
    elif label == "five":
        code = "spill_disabled" if limit == 415 else "group_budget_exceeded"
    elif name == "before":
        if label == "three" and 344 <= limit <= 385 or label == "repeated" and limit == 488:
            code = "group_budget_exceeded"
        elif label == "mixed" and limit >= 560:
            code = "spill_disabled" if limit == 560 else "group_budget_exceeded"
    if code:
        assert (status, data, dest) == (5, b"", None if direct else PRESERVE)
        assert (event["status"], event["code"]) == (5, code)
    else:
        assert status == 0
        assert (data, dest) == ((answer, None) if direct else (b"", answer))
        assert (event["input_rows"], event["group_count"], event["output_rows"]) == (count, 3, 1)
        assert event["output_bytes"] == len(answer)
        assert event["kind"] == "group-stats" and not event["materialized"]
        assert 0 < event["peak_bytes"] <= event["limit_bytes"] == limit
        assert event["spill_bytes"] == event["merge_write_bytes"] == event["merge_passes"] == 0
        if name == "after":
            assert event["peak_bytes"] == {"three": 314, "repeated": 458, "mixed": 531}[label]


def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    identities = json.loads(Path(__file__).with_name("programs.json").read_bytes())["programs"]
    with tempfile.TemporaryDirectory() as scratch, args.output.open("xb") as log:
        root = Path(scratch)
        for name, cli in (("before", args.before.resolve()), ("after", args.after.resolve())):
            assert digest(cli) == identities[name]["sha256"]
            for label, keys, limit, broken in cases():
                payload = b"".join(wire(dict(k=k)) for k in keys) + (b"[1,]\n" if broken else b"")
                answer = wire([dict(id=k, n=keys.count(k), t=0) for k in dict.fromkeys(keys)])
                for direct in (True, False):
                    out = root / "existing.json"
                    if not direct:
                        out.write_bytes(PRESERVE)
                    opts = [] if direct else ["-o", out.name]
                    cmd = [cli, "-cs", "--json-errors", "--group-stats", "--no-spill",
                           "--max-group-bytes", str(limit), *opts, QUERY]
                    p = subprocess.run(cmd, cwd=root, input=payload, capture_output=True, timeout=6)
                    dest = None if direct else out.read_bytes()
                    if not direct:
                        out.unlink()
                    event = json.loads(p.stderr)
                    log.write(wire(dict(program=name, case=label, budget=limit, malformed=broken,
                                        mode="stdout" if direct else "file", status=p.returncode,
                                        stdout=p.stdout.decode(), dest=dest.decode() if dest is not None else None,
                                        stderr=event)))
                    check(name, label, limit, broken, direct, p.returncode, p.stdout,
                          dest, event, answer, len(keys))
                    assert not list(root.iterdir())
            assert digest(cli) == identities[name]["sha256"]


if __name__ == "__main__":
    main()
