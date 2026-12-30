"""Field rules for the fixed upgrade fixtures. All other streams stay byte-exact."""

import json


def same(value, expected):
    # Python considers False == 0 and 1.0 == 1, including inside lists.
    if type(value) is not type(expected):
        return False
    if isinstance(expected, list):
        return len(value) == len(expected) and all(same(a, b) for a, b in zip(value, expected))
    return value == expected


def has_message(value):
    if not isinstance(value, str) or not value.strip():
        return False
    # JSON escapes can introduce lone surrogates even in valid UTF-8 input.
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def fields(event, expected, agent):
    if not isinstance(event, dict):
        return ["object"]
    required = expected.copy()
    kind = required.get("kind")
    errors = []
    if kind == "diagnostic":
        if not has_message(event.get("message")):
            errors.append("message")
        for key in ("recoverable", "line", "byte", "column", "path", "file"):
            if key in event and key not in required:
                errors.append(key)
        if not agent and "code" not in event:
            required.pop("code", None)
        if "code" in event and "code" not in required:
            errors.append("code")
    elif "limit_bytes" in required:
        if "kind" in event and kind is None:
            errors.append("kind")
        if "code" in event:
            errors.append("code")
        for key in ("file", "plan", "input_rows", "group_count", "output_rows"):
            if not agent and key not in event:
                required.pop(key)
        for key in ("peak_bytes", "spill_bytes", "merge_write_bytes", "encoded_rows",
                    "payload_buffers", "peak_group_rows", "merge_passes", "peak_merge_bytes",
                    "peak_accumulator_bytes", "peak_pipeline_bytes", "peak_output_bytes"):
            value = event.get(key)
            if type(value) is not int or value < 0:
                errors.append(key)
            elif key == "peak_bytes" and value > required["limit_bytes"]:
                errors.append(key)
            elif key.startswith("peak_") and key.endswith("_bytes") and type(event.get("peak_bytes")) is int:
                if value > event["peak_bytes"]:
                    errors.append(key)
        if type(event.get("materialized")) is not bool:
            errors.append("materialized")
    errors.extend(k for k, v in required.items() if k not in event or not same(event[k], v))
    return errors


def stream_errors(value, expected):
    if not isinstance(value, list) or len(value) != 2:
        return ["pair"]
    if expected[0] is None:  # The diagnostic prose can change, the path cannot.
        errors = [] if has_message(value[0]) else ["message"]
    else:
        errors = [] if same(value[0], expected[0]) else ["path"]
    if not same(value[1], expected[1]):
        errors.append("path" if expected[0] is None else "value")
    return errors


def invalid_constant(_):
    raise ValueError("non-JSON number")


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate field")
    return obj


def validate(stream, data, expected, agent):
    # Never use splitlines here. RS is a delimiter in JSON sequences.
    framed = isinstance(expected[0], list)
    chunks = data.split(b"\n")
    if chunks.pop() != b"":
        return [f"{stream}[{len(chunks) + 1}].LF"]
    if len(chunks) != len(expected):
        return [f"{stream}[{min(len(chunks), len(expected)) + 1}].count"]
    errors = []
    for index, (line, spec) in enumerate(zip(chunks, expected), 1):
        prefix = f"{stream}[{index}]."
        if framed and not line.startswith(b"\x1e"):
            errors.append(prefix + "RS")
            continue
        if line.endswith(b"\r"):
            errors.append(prefix + "LF")
            continue
        try:
            value = json.loads(line[int(framed):].decode("utf-8"),
                               object_pairs_hook=unique, parse_constant=invalid_constant)
        except (ValueError, RecursionError):
            errors.append(prefix + "json")
            continue
        bad = stream_errors(value, spec) if framed else fields(value, spec, agent)
        errors.extend(prefix + key for key in bad)
    return errors
