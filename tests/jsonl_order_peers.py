"""Replay one pinned observation column. Never use a peer as the serial oracle."""

import argparse
import hashlib
from pathlib import Path
import tempfile

import jsonl_inventory as inventory
from jsonl_order import MODES, Result, cases, checked_invoke, compare


def arguments(name, case, mode, source):
    paths = [] if source == "<stdin>" else [source]
    if name in ("jj", "yq"):
        if case.query != ".v" or mode == "structured":
            return None
        if name == "jj":
            if mode != "ordinary":
                return None
            return ["-n", *(["-i", source] if paths else []), "v"]
        return [*MODES[mode], "-p", "json", "-o", "json", "-I=0", case.query, *paths]
    return [*MODES[mode], "-c", case.query, *paths]


def main():
    evidence = inventory.evidence()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=evidence["columns"])
    parser.add_argument("program", type=Path)
    args = parser.parse_args()
    program = args.program.resolve()
    digest = hashlib.sha256(program.read_bytes()).hexdigest()
    if digest != evidence["tools"][args.name]["executable_sha256"]:
        parser.error(f"unexpected executable hash {digest}")

    column = evidence["columns"].index(args.name)
    fixtures = list(cases())
    inventory.check_cases(fixtures, MODES, evidence)
    expected = {key for key, row in evidence["observations"].items() if row[column] is not None}
    calls = []
    unsupported = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "unreadable.jsonl").mkdir()
        for case in fixtures:
            if case.path == "rows.jsonl":
                (root / case.path).write_bytes(case.data)
            for source in case.sources():
                for mode in MODES:
                    key = "/".join((case.name, source, mode))
                    index = evidence["observations"][key][column]
                    flags = arguments(args.name, case, mode, source)
                    if flags is None:
                        compare(key, None, index)
                        unsupported.append(key)
                        continue
                    if index is None:
                        raise AssertionError(f"{key}: expected unsupported mode")
                    status, out, err = evidence["results"][index]
                    actual = checked_invoke([program, *flags], case, source, root,
                                            key=(case.name, source, mode), tool=args.name,
                                            prefix=[program], calls=calls)
                    compare(key, Result(status, out.encode(), err.encode()), actual)
    inventory.exact("peer invocations", expected, ("/".join(key) for key in calls))
    inventory.exact("unsupported cells", evidence["observations"].keys() - expected, unsupported)
    print(f"{args.name} reproduced {len(calls)} observations")


if __name__ == "__main__":
    main()
