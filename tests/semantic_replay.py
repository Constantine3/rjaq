"""Exercise the semantic rules on the verdict-checked CLI without a peer binary."""
import argparse
import os
from pathlib import Path
import subprocess


# Each case fixes the query, input and output. The optional last three fields
# override the usual -c, successful status and empty diagnostic stream.
CASES = {
    "jq.identity": [
        (".", b'null\nfalse\ntrue\n-7\n', b'null\nfalse\ntrue\n-7\n'),
        (".", b'{"a":[1,{"b":"x"}]}\n[{},[]]\n', b'{"a":[1,{"b":"x"}]}\n[{},[]]\n'),
        (".", b'"a\\u0000b"\n', b'"a\\u0000b"\n'),
        ("[.]", b'{"n":17}\n{"n":18}\n', b'[{"n":17}]\n[{"n":18}]\n'),
        (". as $prior | .", b'["two",true]\n', b'["two",true]\n'),
        (".", b'false\n', b'false\n', "-ec", 1, b''),
        (".", b'false\n{bad}\n', b'false\n', "-c", 5,
         b'Error: input starting at line 2: expected byte string at byte 2\n'),
    ],
    "jq.empty": [
        ("empty", b'null\nfalse\n0\n{}\n[]\n', b''),
        ("[empty]", b'null\n{"key":1}\n', b'[]\n[]\n'),
        ("empty, .", b'17\n18\n', b'17\n18\n'),
        ("., empty", b'null\nfalse\n', b'null\nfalse\n'),
        ('empty | error("unreachable")', b'1\n', b''),
        ("empty", b'false\n', b'', "-ec", 4, b''),
        ("empty", b'false\n{bad}\n', b'', "-c", 5,
         b'Error: input starting at line 2: expected byte string at byte 2\n'),
    ],
    "jq.comma": [
        (". + 1, . + 2", b'2\n3\n', b'3\n4\n4\n5\n'),
        ("(.+10, .+11), (.-1, .)", b'3\n', b'13\n14\n2\n3\n'),
        ("empty, .", b'false\n', b'false\n'),
        ("., empty", b'null\n', b'null\n'),
        ("empty, empty", b'0\n', b'', "-ec", 4, b''),
        ("(., .), .", b'{"a":[1]}\n', b'{"a":[1]}\n{"a":[1]}\n{"a":[1]}\n'),
        ('(., error("left")), 99', b'2\n3\n', b'2\n', "-c", 5, b'Error: "left"\n'),
        ('., (7, error("right"))', b'2\n3\n', b'2\n7\n', "-c", 5, b'Error: "right"\n'),
        ('label $l | ((., break $l), 99)', b'2\n3\n', b'2\n3\n'),
    ],
    "jq.pipe": [
        ("(.+1, .+2) | (., . * 10)", b'2\n3\n', b'3\n30\n4\n40\n4\n40\n5\n50\n'),
        (".[] | .k", b'[{"k":false},{"k":null},{}]\n', b'false\nnull\nnull\n'),
        ('empty | error("unreachable")', b'0\n', b''),
        ('(1, 2) | empty', b'0\n', b'', "-ec", 4, b''),
        ('(1, 2, 3) | if . == 2 then empty else . end', b'0\n', b'1\n3\n'),
        ('(7, error("left"), 8) | empty', b'0\n', b'', "-c", 5, b'Error: "left"\n'),
        ('(7, error("left")) | (., . + 1)', b'0\n1\n', b'7\n8\n', "-c", 5, b'Error: "left"\n'),
        ('(7, 8, 9) | if . == 8 then error("right") else . end',
         b'0\n1\n', b'7\n', "-c", 5, b'Error: "right"\n'),
        ('((1, error("pipe"), 2) | .+1) + 10', b'0\n', b'12\n', "-c", 5, b'Error: "pipe"\n'),
        ('label $l | (1, break $l, 3) | . + 20', b'0\n', b'21\n'),
        ('label $l | (1, 2, 3) | if . == 2 then break $l else . end', b'0\n', b'1\n'),
    ],
    "jq.map": [
        ("map(if . == 1 then empty else ., [.] end)", b'[2,1,3]\n', b'[2,[2],3,[3]]\n'),
        ("map(if . == 0 then empty else 4,5 end)", b'[0,1]\n', b'[4,5]\n'),
        ("[.[] | (if . == 1 then empty else ., [.] end)]", b'[2,1,3]\n', b'[2,[2],3,[3]]\n'),
        ("map(if . == 1 then empty else ., [.] end) | flatten(1)", b'[2,1,3]\n', b'[2,2,3,3]\n'),
        ("map(., [.])", b'[]\n[[],[1,2]]\n', b'[]\n[[],[[]],[1,2],[[1,2]]]\n'),
        ("map(empty)", b'[]\n[1,2]\n', b'[]\n[]\n'),
        ('map(if . == 2 then (., error("first")) elif . == 3 then error("later") else . end)',
         b'[1,2,3]\n', b'', "-c", 5, b'Error: "first"\n'),
        ('label $l | (map(if . == 2 then (., break $l) elif . == 3 then error("later") else . end), 99)',
         b'[1,2,3]\n', b'', "-ec", 4, b''),
        ('def map(f): [17]; map(error("shadowed"))', b'[1,2]\n', b'[17]\n'),
        ("map(.)", b'[1,[2],false]\n', b'[1,[2],false]\n'),
        ("map(., [.])", b'{"z":2,"a":1}\n', b'[2,[2],1,[1]]\n'),
    ],
}


def run(program, options, query, data):
    return subprocess.run(
        [program, *options, query], input=data, capture_output=True, timeout=10,
        env={**os.environ, "NO_COLOR": "1", "LC_ALL": "C"},
    )


def check(program, rule):
    cases = CASES[rule]
    if not cases:
        raise ValueError(f"{rule} has no replay cases")
    for query, source, expected, *overrides in cases:
        option, code, errors = overrides or ("-c", 0, b"")
        result = run(program, [option], query, source)
        if (result.returncode, result.stdout, result.stderr) != (code, expected, errors):
            raise ValueError(f"{rule} failed {option} {query!r} on {source!r}, got "
                             f"{result.returncode}, {result.stdout!r}, {result.stderr!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    parser.add_argument("rules", nargs="*")
    args = parser.parse_args()
    program = args.program.resolve(strict=True)
    rules = args.rules or list(CASES)
    if not rules or len(set(rules)) != len(rules) or not set(rules) <= CASES.keys():
        parser.error("select distinct, registered semantic rules")
    for rule in rules:
        check(program, rule)
    print("Semantic replay passed: " + ", ".join(rules))


if __name__ == "__main__":
    main()
