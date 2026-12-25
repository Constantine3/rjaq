"""The schema 1 inventory is pinned here, independently of the executable."""

import hashlib
import json
import re

from upgrade_events import invalid_constant


# Freeze the original minimum. Adding a spelling to the current CLI must not
# retroactively require it in an older executable.
BASE_OPTIONS = """
    --arg --argjson --args --ascii-output --capabilities --check --color-output
    --compact-output --exit-status --explain --from --from-file --group-stats
    --help --in-place --indent --join-output --json-errors --jsonargs --library-path
    --max-group-bytes --max-groups --monochrome-output --no-spill --null-input
    --output --raw-input --raw-input0 --raw-output --raw-output0 --rawfile --run-tests
    --seq --slurp --slurpfile --sort-keys --spill-dir --stream --stream-errors
    --tab --to --unbuffered --version
""".split()
OPTIONS = BASE_OPTIONS.copy()


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate field")
    return obj


def inventory(data):
    if not data.endswith(b"\n") or data.count(b"\n") != 1 or b"\r" in data:
        raise ValueError("framing")
    try:
        obj = json.loads(data.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid_constant)
    except (ValueError, RecursionError):
        raise ValueError("json") from None
    if not isinstance(obj, dict) or type(obj.get("schema")) is not int or obj["schema"] != 1:
        raise ValueError("schema")
    names = obj.get("options")
    if (not isinstance(names, list)
            or any(not isinstance(n, str) or not re.fullmatch(r"--[a-z][a-z0-9]*(-[a-z0-9]+)*", n)
                   for n in names)
            or names != sorted(set(names))):
        raise ValueError("options")
    return names


def evidence(names):
    # Never copy unknown option names or extra fields into shared output.
    if names is None:
        return None
    data = "\n".join(names).encode("ascii")
    return dict(count=len(names), sha256=hashlib.sha256(data).hexdigest())
