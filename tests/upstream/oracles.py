"""Select reviewed jq answers when the pinned jaq corpus disagrees."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
MANUAL = "docs/jq-tests.jq"
SHELL = "docs/shelltest.rs"


def controls():
    indexed = {}
    for line in (HERE.parent / "jq/cases.jsonl").read_text().splitlines():
        name, flags, query, data, answer = json.loads(line)
        if name.startswith("probe.jaq/"):
            suite, number = name.removeprefix("probe.jaq/").rsplit("/", 1)
            if flags != ("-nc" if suite == SHELL else "-c"):
                raise ValueError(f"{name}: wrong control flags")
            indexed[suite, int(number)] = ("jq", query, data, answer)
    if len(indexed) != 121:
        raise ValueError("expected the 121 pinned jq controls")
    for line in (HERE / "extensions.jsonl").read_text().splitlines():
        suite, number, query, data, answer = json.loads(line)
        if (suite, number) in indexed:
            raise ValueError("overlapping jaq controls")
        indexed[suite, number] = ("extension", query, data, answer)
    if len(indexed) != 129:
        raise ValueError("expected eight extension controls")
    return indexed


def check(row, suite, number, control):
    source, query, data, answer = control
    if suite == SHELL:
        command = query
        if source == "jq":
            if data != "0\n":
                raise ValueError("unexpected input_filename fixture")
            command = f"echo 0 | jaq --null-input '{query}'"
        same = row.get("command") == command
        got = [row.get("exit"), row.get("output"), ""]
    else:
        # The bridge sends a bare value. Each pinned jq control ends its
        # single input line with LF to avoid jq 1.8.2's line-zero bug.
        same = row.get("filter") == query and data == row.get("input", "") + "\n"
        got = [row.get(key) for key in ("exit", "stdout", "stderr")]
    if not same:
        raise ValueError(f"{suite} case {number} no longer matches its {source} control")
    row["oracle"] = source
    row["jaq_match"] = row["passed"]
    row["target"] = answer
    # A match against the old result is also a failure here. Never rely
    # on the absence of diagnostic fields to accept a case.
    row["passed"] = row["jaq_match"] is False and type(got[0]) is int and got == answer


def apply(rows, suite, indexed):
    for (name, number), control in indexed.items():
        if name == suite:
            check(rows[number - 1], name, number, control)


def separate_literals(block, row):
    """Restore separators between adjacent bare results in the jaq manual."""
    values = row.get("expected", [])
    if len(values) < 2 or not all(value in ("true", "false", "null") for value in values):
        return block
    query, data, output = block.split(b"\n", 2)
    if output != "".join(values).encode():
        return block
    if (query, data) != (row["filter"].encode(), row["input"].encode()):
        raise ValueError("manual filter or input changed for adjacent literals")
    return b"\n".join([query, data, *[v.encode() for v in values]])


def replay(manual, rows):
    """Derive a separate --run-tests file, leaving the pinned manual intact."""
    cases = [row for row in rows if row["suite"] == MANUAL]
    revised = {r["case"]: r for r in cases if "oracle" in r}
    if not revised:
        return manual, {}
    indexed = controls()
    if revised.keys() != {n for suite, n in indexed if suite == MANUAL}:
        raise ValueError("incomplete manual controls")
    blocks = manual.read_bytes().split(b"\n\n")
    for row in cases:
        if "oracle" not in row:
            index = row["case"] - 1
            blocks[index] = separate_literals(blocks[index], row)
    queries = {}
    for number, row in revised.items():
        source, query, _, answer = indexed[MANUAL, number]
        program, data, *_ = blocks[number - 1].decode().lstrip("\n").split("\n")
        if row["oracle"] != source or row["target"] != answer or program != query or query != row["filter"]:
            raise ValueError(f"manual case {number}: changed control")
        # These filters still yield infinite values internally. Only the
        # JSON writer clamps them, which the original CLI run checked.
        if number in {11, 344, 358, 451}:
            continue
        status, output, error = answer
        if status == 5:
            prefix = "jq: error (at <stdin>:1): "
            if not error.startswith(prefix) or not error.endswith("\n"):
                raise ValueError(f"manual case {number}: unexpected jq error")
            # --run-tests checks values. Preserve any preceding results
            # and check the exact catch value for the final runtime error.
            query = f"try ({query}) catch ."
            output += json.dumps(error[len(prefix):-1], ensure_ascii=False) + "\n"
        elif status or error:
            raise ValueError(f"manual case {number}: unsupported outcome")
        queries[number] = query
        blocks[number - 1] = f"{query}\n{data}\n{output.removesuffix(chr(10))}".encode()
    path = manual.with_name("manual-jq.tests")
    path.write_bytes(b"\n\n".join(blocks))
    return path, queries
