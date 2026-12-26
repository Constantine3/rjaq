"""Replay one pinned observation column. Never use a peer as the serial oracle."""

import argparse
import hashlib
import json
from pathlib import Path
import tempfile

from jsonl_order import MODES, Result, cases, compare, invoke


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
    evidence = json.loads(Path(__file__).with_name("jsonl_order.json").read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=evidence["columns"])
    parser.add_argument("program", type=Path)
    args = parser.parse_args()
    program = args.program.resolve()
    digest = hashlib.sha256(program.read_bytes()).hexdigest()
    if digest != evidence["tools"][args.name]["executable_sha256"]:
        parser.error(f"unexpected executable hash {digest}")

    column = evidence["columns"].index(args.name)
    checked = 0
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "unreadable.jsonl").mkdir()
        for case in cases():
            if case.path == "rows.jsonl":
                (root / case.path).write_bytes(case.data)
            compare(case.name, evidence["input_sha256"][case.name], hashlib.sha256(case.data).hexdigest())
            for source in case.sources():
                for mode in MODES:
                    key = "/".join((case.name, source, mode))
                    index = evidence["observations"][key][column]
                    flags = arguments(args.name, case, mode, source)
                    if flags is None:
                        compare(key, None, index)
                        continue
                    status, out, err = evidence["results"][index]
                    actual = invoke([program, *flags], case, source, root)
                    compare(key, Result(status, out.encode(), err.encode()), actual)
                    checked += 1
    print(f"{args.name} reproduced {checked} observations")


if __name__ == "__main__":
    main()
