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
    "jq.catch": [
        ("try empty catch 9", b'', b'', "-nc", 0, b''),
        ('try (1,error({"n":7}),2) catch (.n,.n+1)', b'', b'1\n7\n8\n', "-nc", 0, b''),
        ("try (1,(0 | .a),2) catch type", b'', b'1\n"string"\n', "-nc", 0, b''),
        ('try (1,error("bad"),2) catch empty', b'', b'1\n', "-nc", 0, b''),
        ("label $out | ((try (1,break $out,2) catch 9),3)", b'', b'1\n', "-nc", 0, b''),
        ('first((try (1,2) catch 9),error("late"))', b'', b'1\n', "-nc", 0, b''),
        ('try (1,error("body"),3) catch (2,error("handler"))',
         b'', b'1\n2\n', "-nc", 5, b'Error: "handler"\n'),
        ('(try (1,2) catch 9) | if .==2 then error("down") else . end',
         b'', b'1\n', "-nc", 5, b'Error: "down"\n'),
        ("try ((try . catch 9) | error(.)) catch .", b"17\n23\n", b"17\n23\n"),
        ("try (1,error(.),2) catch .", b'17\n23\n{"n":7}\n{"n":8}\n[1,2]\n[2,1]\n',
         b'1\n17\n1\n23\n1\n{"n":7}\n1\n{"n":8}\n1\n[1,2]\n1\n[2,1]\n'),
        ("try (1,(0 | .a),2) catch .", b'', b'1\n"cannot index 0 with \\"a\\""\n', "-nc", 0, b''),
        ("try (1,input,2) catch (type,.)", b'[1,]\n',
         b'1\n"string"\n"input starting at line 1: expected JSON value at byte 3"\n', "-nc", 0, b''),
        ("(try (1,2) catch 9) | if .==2 then .a else . end",
         b'', b'1\n', "-nc", 5, b'Error: cannot index 2 with "a"\n'),
        ("try (1,error(17),2) catch (.,.+1,error(19),20)", b'', b'1\n17\n18\n', "-nc", 5, b'Error: 19\n'),
        ("try (1,error(17),input) catch (.,input)", b'73\n75\n', b'1\n17\n73\n', "-nc", 0, b''),
        ("label $out | ((try (1,error(17),2) catch (.,break $out,9)),3)", b'', b'1\n17\n', "-nc", 0, b''),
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
