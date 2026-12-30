"""Record or verify local inputs for a source-built peer. See docs/peer-builds.md."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import sys


FIELDS = {"revision", "target", "toolchain", "arguments", "path_mapping",
          "sources", "lockfile", "executable", "runtime"}
DIGEST = re.compile(r"[0-9a-f]{64}")
TOKEN = re.compile(r"[a-zA-Z0-9_.+-]+")
PRIVATE = re.compile(r"(?:^|[-_.+])(token|secret|password|credential|api[-_]?key|"
                     r"bearer|authorization)(?:$|[-_.+])", re.I)


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


def read_object(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("expected a regular JSON file")
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    if not isinstance(data, dict):
        raise ValueError("expected an object")
    return data


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def capture(specification):
    """Read only the public fields and files explicitly listed by the operator."""
    spec = read_object(specification)
    if (spec.keys() != FIELDS or
            not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", spec["revision"]) or
            not spec["revision"].strip("0")):
        raise ValueError("missing or invalid metadata")
    if not all(isinstance(spec[key], list) for key in ("arguments", "sources", "runtime")):
        raise ValueError("expected lists")
    if not spec["sources"] or not spec["arguments"]:
        raise ValueError("missing source inputs or build arguments")
    for token in [spec["target"], spec["toolchain"], spec["path_mapping"], *spec["arguments"]]:
        if not TOKEN.fullmatch(token) or PRIVATE.search(token):
            raise ValueError("expected public build tokens")

    seen = set()

    def describe(name):
        if not isinstance(name, str) or name in seen:
            raise ValueError("invalid or repeated path")
        seen.add(name)
        path = specification.parent
        for part in name.split("/"):
            if part in (".", "..") or not TOKEN.fullmatch(part):
                raise ValueError("expected a relative path")
            path /= part
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode):
                raise ValueError("symlink in input path")
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("expected a regular file")
        if name == spec["executable"] and (not info.st_size or not info.st_mode & 0o111):
            raise ValueError("missing executable bytes or execute bit")
        return {"path": name, "mode": f"{stat.S_IMODE(info.st_mode):04o}", "sha256": digest(path)}

    record = {**spec, "format": "peer-build-v1"}
    for field in ("sources", "runtime"):
        record[field] = [describe(name) for name in sorted(spec[field])]
    for field in ("lockfile", "executable"):
        record[field] = describe(spec[field])
    return record


def verify(actual, reference):
    # Never open paths or run arguments obtained from a historical record.
    expected = read_object(reference)
    unused = expected.pop("unused_archive_sha256")
    recorded = expected["executable"]["sha256"]
    if not DIGEST.fullmatch(recorded) or recorded == hashlib.sha256(b"").hexdigest():
        raise ValueError("invalid executable digest")
    if unused is not None and (not DIGEST.fullmatch(unused) or
                               unused in (recorded, actual["executable"]["sha256"])):
        raise ValueError("invalid or conflicting unused archive digest")
    if expected == actual:
        return "exact"
    # A rebuild may differ in the executable bytes alone.
    if expected == {
        **actual, "executable": {**actual["executable"], "sha256": recorded},
    }:
        return "rebuild"
    raise ValueError("missing or contradictory evidence")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    record = modes.add_parser("record", help="write a separate JSON record to stdout")
    record.add_argument("spec", type=Path)
    record.add_argument("--unused-archive", type=Path)
    check = modes.add_parser("verify", help="compare current local files with an existing record")
    check.add_argument("spec", type=Path)
    check.add_argument("reference", type=Path)
    args = parser.parse_args()
    try:
        actual = capture(args.spec)
        if args.mode == "record":
            archive = args.unused_archive
            actual["unused_archive_sha256"] = None
            if archive is not None:
                if not stat.S_ISREG(archive.lstat().st_mode):
                    raise ValueError("expected a regular archive")
                inputs = [*actual["sources"], actual["lockfile"], *actual["runtime"]]
                if any(archive.samefile(args.spec.parent / entry["path"]) for entry in inputs):
                    raise ValueError("archive is a declared input")
                actual["unused_archive_sha256"] = digest(archive)
                if actual["unused_archive_sha256"] == actual["executable"]["sha256"]:
                    raise ValueError("archive cannot be the executable")
            print(json.dumps(actual, indent=2, sort_keys=True))
            return 0
        result = verify(actual, args.reference)
    except (KeyError, OSError, TypeError, ValueError, RecursionError):
        # A path or a malformed field can itself contain private data.
        print("invalid: missing or contradictory build evidence", file=sys.stderr)
        return 2
    print(result)
    return 0 if result == "exact" else 1


if __name__ == "__main__":
    sys.exit(main())
