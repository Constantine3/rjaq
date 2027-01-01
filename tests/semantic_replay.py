"""Exercise the semantic rules on the verdict-checked CLI without a peer binary."""
import argparse
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import tempfile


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
    "jq.reduce": [
        ('reduce empty as $x (7; error("dead"))', b'null\n', b'7\n'),
        ('reduce (1,2) as $x (empty; error("dead"))', b'null\n', b''),
        ('reduce (1,2) as $x (0; empty)', b'null\n', b''),
        ('7 as $x | ((reduce (2,3) as $x ($x; 10*. + $x)), $x)', b'null\n', b'723\n7\n'),
        ('reduce (1,2) as $x (0; .+$x, .-$x)', b'null\n', b'3\n-1\n1\n-3\n'),
        ('first(reduce (1,2) as $x (0; .+$x, error($x)))', b'null\n', b'3\n'),
        ('reduce (1,error("source")) as $x (0; .+$x)', b'null\n', b'', '-c', 5, b'Error: "source"\n'),
        ('reduce (1,2) as $x (0; .+$x, error($x))', b'null\n', b'3\n', '-c', 5, b'Error: 2\n'),
        # Force the branching replay arm even when the selected first
        # update is silent. Its unread suffix must not surface a fault.
        ('reduce (2,error("unused")) as $x (7; if $x==2 then empty else ((.+$x,.-$x)|.) end)',
         b'null\n', b''),
        ('reduce (2,3) as $x (7; if $x==2 then .+$x else ((.+$x,empty)|.) end)', b'null\n', b'12\n'),
        # The single-result first turn must hand its new state to a branching turn.
        ('reduce (1,2) as $x (0; if $x==1 then .+$x else ((.+$x,.-$x)|.) end)', b'null\n', b'3\n-1\n'),
        ('reduce (1,2) as $x (0; ((.+$x, .-$x)|.))', b'null\n', b'3\n-1\n1\n-3\n'),
        ('reduce (1,2) as $x (0; ((.+$x, error($x))|.))', b'null\n', b'3\n', '-c', 5, b'Error: 2\n'),
        ('first(reduce (1,2) as $x (0; ((.+$x, error($x))|.)))', b'null\n', b'3\n'),
        ('reduce (1,error("source")) as $x (0; ((.+$x, .-$x)|.))',
         b'null\n', b'', '-c', 5, b'Error: "source"\n'),
        ('reduce (0,1) as $x (3; if $x==0 then ((0,1,2)|.) elif .==0 then empty '
         'elif .==1 then (4,5) else (6,error(17),7) end)', b'null\n', b'4\n5\n6\n', '-c', 5, b'Error: 17\n'),
        ('reduce (.a,.b) as $x ((.c,.d); ((.+$x, .-$x)|.))',
         b'{"a":1,"b":2,"c":3,"d":4}\n', b'6\n2\n4\n0\n7\n3\n5\n1\n'),
        ('label $l | (reduce (1,2) as $x (0; ((.+$x, break $l)|.)),9)', b'null\n', b'3\n'),
    ],
    "jq.update": [
        ("(.[0],.[1]) |= empty", b'[10,20,30,40]\n', b'[20,40]\n'),
        ("(.[1],.[0]) |= empty", b'[10,20,30,40]\n', b'[30,40]\n'),
        ("(.[0],.[0]) |= empty", b'[10,20,30,40]\n', b'[30,40]\n'),
        ("(.[0],.[0]) |= .+1", b'[10,20,30,40]\n', b'[12,20,30,40]\n'),
        ("(.[0],.[0]) |= (.+1,.+2)", b'[10,20,30,40]\n', b'[12,20,30,40]\n'),
        ("(.[1],.[0],.[0]) |= empty", b'[10,20,30,40]\n', b'[40]\n'),
        ("(.[0],.[0]) |= empty", b'[1,2]\n', b'[]\n'),
        ("(.[0],.[0]) |= null", b'[1]\n', b'[null]\n'),
        ("(.[0],.[0]) |= [.]", b'[{"x":[1,2]},false]\n', b'[[[{"x":[1,2]}]],false]\n'),
        ("(.[0],.[0]) |= if . == 0 then empty else .+1 end", b'[0,1,2]\n', b'[2,2]\n'),
        ("(.[0],.[1]) |= if . == 10 then empty else .+1 end", b'[10,20,30,40]\n', b'[20,31,40]\n'),
        ('(.[0],.[0]) |= (.+1,error("unread"))', b'[10,20,30,40]\n', b'[12,20,30,40]\n'),
        ('(.[0],.[0]) |= if . == 10 then empty else error("stop") end',
         b'[10,20,30,40]\n', b'', "-c", 5, b'Error: "stop"\n'),
        ('label $out | ((.[0],.[1]) |= (break $out)),42', b'[10,20,30,40]\n', b'', "-ec", 4, b''),
        ("(.[0],.[1]) |= empty", b'[1,2]\n', b'', "-c", 5, b'Error: index 1 out of bounds\n'),
    ],
    "jq.recursion": [
        ("1 as $x | def f: if . == 0 then $x else 2 as $x | . - 1 | f end; 3 as $x | f", b'2\n', b'1\n'),
        ("1 as $x | def f: if . == 0 then $x else 2 as $x | . - 1 | f end; 3 as $x | f",
         b'0\n1\n4\n', b'1\n1\n1\n'),
        ("3 as $x | def f: if . == 0 then $x else 1 as $x | . - 1 | f end; 2 as $x | f", b'2\n', b'3\n'),
        ("7 as $x | def f: if . == 0 then $x else ., (9 as $x | . - 1 | f) end; 8 as $x | f",
         b'2\n0\n', b'2\n1\n7\n7\n'),
        ("def f: if . == 0 then 7, 9 else ., (. - 1 | f) end; f", b'2\n', b'2\n1\n7\n9\n'),
        ("def f: if . == 0 then empty else ., (. - 1 | f) end; f", b'2\n', b'2\n1\n'),
        ('def f: if . == 0 then error("base") else ., (. - 1 | f) end; f',
         b'2\n', b'2\n1\n', "-c", 5, b'Error: "base"\n'),
        ("def k: 1; def f: if . == 0 then k else . - 1 | f end; def k: 2; f", b'2\n', b'1\n'),
        ("def f: if . == 0 then 1 else . - 1 | f end; def f($x): $x; f, f(3)", b'2\n', b'1\n3\n'),
        ("def f: if . == 0 then 1 else . - 1 | f end; def g: f; def f: 2; g, f", b'2\n', b'1\n2\n'),
        ("def f: if . == 0 then 1 else def f: 9; . - 1 | f end; f", b'2\n', b'9\n'),
        ("def f: if . == 0 then 1 else def f($a): $a; . - 1 | f end; f", b'2\n', b'1\n'),
        ("def f: if . == 0 then empty else . - 1 | f end; f", b'2\n', b'', "-ec", 4, b''),
        ('def f: if . == 0 then error("stop") else ., (. - 1 | f) end; first(f)', b'2\n', b'2\n'),
        ("def f: if . == 0 then 1 else . - 1 | f end; [f, input]", b'2\n73\n', b'[1,73]\n'),
    ],
    "jq.catch": [
        ("try empty catch 9", b'', b'', "-nc", 0, b''),
        ('try (1,error({"n":7}),2) catch (.n,.n+1)', b'', b'1\n7\n8\n', "-nc", 0, b''),
        ("try (1,(0 | .a),2) catch type", b'', b'1\n"string"\n', "-nc", 0, b''),
        ('try (1,error("bad"),2) catch empty', b'', b'1\n', "-nc", 0, b''),
        ("label $out | ((try (1,break $out,2) catch 9),3)", b'', b'1\n', "-nc", 0, b''),
        ('label $out | ((select(error("E"),true) | try break $out catch empty) + empty),42',
         b'10\n', b'42\n', "-ec", 0, b''),
        ('label $out | (((if (error("E"),true) then . else empty end) | try break $out catch empty) + empty),42',
         b'10\n', b'42\n', "-ec", 0, b''),
        ("label $o | ((try (input,break $o,input) catch 9) + empty),input",
         b'1\n2\n3\n', b'3\n', "-nc", 0, b''),
        ('label $o | (try (error("E") + (try break $o catch 9)) catch .),42',
         b'10\n', b'"E"\n42\n', "-ec", 0, b''),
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
    "rjaq.planner": [
        (".k // empty", b'{"k":2,"lost":77}\n{"\\u006b":{"k":null,"left":false},"ignore":4}\n'
         b'{"k":false}\n{"k":null}\n{}\n', b'2\n{"k":null,"left":false}\n', "-ec", 0, b''),
        (".k // empty", b'{"k":null}\n{"k":false}\n{}\n', b'', "-ec", 4, b''),
        (".k // false", b'{"k":0}\n{}\n', b'0\nfalse\n', "-ec", 1, b''),
        (".k // .", b'{"k":false,"sibling":42}\n', b'{"k":false,"sibling":42}\n', "-ec", 0, b''),
        (".k? // empty", b'{"k":3}\n7\n', b'3\n', "-ec", 0, b''),
        (".k // empty", b'{"k":17}\n{"k":9,"s":[1,]}\n{"k":3}\n', b'17\n', "-ec", 5,
         b'{"kind":"diagnostic","line":2,"byte":14,"file":"<stdin>","category":"input",'
         b'"message":"input starting at line 2: expected JSON value at byte 14",'
         b'"status":5,"code":"invalid_input"}\n'),
        (".k // false", b'{"k":17}\n7\n{"s":[1,]}\n', b'17\n', "-ec", 5,
         b'{"kind":"diagnostic","file":"<stdin>","category":"evaluation",'
         b'"message":"cannot index 7 with \\"k\\"","status":5}\n'),
    ],
    "rjaq.stream": [
        ("(., .) | .", b'true\nfalse\n', b'true\ntrue\nfalse\nfalse\n', "-ec", 1, b''),
        ("(., .) | .", b'1\n2\n3\n', b'1\n1\n2\n2\n3\n3\n', "-ec", 0, b''),
        ("if . == 0 then empty else . end", b'2\nfalse\n0\n0\n', b'2\nfalse\n', "-ec", 1, b''),
        ("if . == 0 then empty else . end", b'false\n9\n0\n', b'false\n9\n', "-ec", 0, b''),
        ("empty", b'1\n2\n', b'', "-ec", 4, b''),
        ("(., .) | .", b'', b'', "-ec", 4, b''),
        (".v, .v[]", b'{"v":[6,1]}\n{"v":4}\n[1,]\n', b'[6,1]\n6\n1\n4\n', "-ec", 5,
         b'{"kind":"diagnostic","file":"<stdin>","category":"evaluation",'
         b'"message":"cannot use 4 as iterable (array or object)","status":5}\n'),
        (".v, .v[]", b'{"v":[6,1]}\n[1,]\n{"v":4}\n', b'[6,1]\n6\n1\n', "-ec", 5,
         b'{"kind":"diagnostic","line":2,"byte":3,"file":"<stdin>","category":"input",'
         b'"message":"input starting at line 2: expected JSON value at byte 3",'
         b'"status":5,"code":"invalid_input"}\n'),
    ],
    "rjaq.parallel": [
        ("select(.ok) | .n", b'{"ok":true,"n":false}\n{"ok":false}\n', b'false\n'),
        ('.n', b'{"n":3}\n4\n8\n', b'3\n', "-c", 5,
         b'{"kind":"diagnostic","file":"<stdin>","category":"evaluation",'
         b'"message":"cannot index 4 with \\"n\\"","status":5}\n'),
        ('.n', b'{"n":3}\n[1,]\n4\n', b'3\n', "-c", 5,
         b'{"kind":"diagnostic","line":2112,"byte":3,"file":"<stdin>","category":"input",'
         b'"message":"input starting at line 2112: expected JSON value at byte 3",'
         b'"status":5,"code":"invalid_input"}\n'),
        ('("x" * .n) | length', b'{"n":2}\n{"n":1048576}\n{"n":3}\n', b'2\n1048576\n3\n'),
        ('.n', b'{"n":3}\n{"n":7,"pad":"@window@"}\n{"n":8}\n', b'3\n7\n8\n'),
    ],
}


# Direct printed correspondences outside the initial rule inventory.
PRINTED_CASES = {
    "lemma.index": [
        ("7 as $x | .[(0,1)] | . + $x", b"[10,20]\n", b"17\n27\n"),
        ("7 as $x | (0,1) as $i | .[$i] | . + $x", b"[10,20]\n", b"17\n27\n"),
        ("7 as $x | (0,1) as $x | .[$x] | . + $x", b"[10,20]\n", b"10\n21\n"),
        (".[(1,0,1,8,-1)]", b"[10,20]\n", b"20\n10\n20\nnull\n20\n"),
        ("(1,0,1,8,-1) as $i | .[$i]", b"[10,20]\n", b"20\n10\n20\nnull\n20\n"),
        ('.[("b","absent","a")]', b'{"a":1,"b":2}\n', b"2\nnull\n1\n"),
        ('("b","absent","a") as $i | .[$i]', b'{"a":1,"b":2}\n', b"2\nnull\n1\n"),
        (".[empty]", b"[10,20]\n", b""),
        ("empty as $i | .[$i]", b"[10,20]\n", b""),
        (".[.key]", b'{"key":"k","k":4}\n', b"4\n"),
        (".key as $i | .[$i]", b'{"key":"k","k":4}\n', b"4\n"),
        ('.[(0,error("K"),1)]', b"[10,20]\n", b"10\n", "-c", 5, b'Error: "K"\n'),
        ('(0,error("K"),1) as $i | .[$i]', b"[10,20]\n", b"10\n", "-c", 5, b'Error: "K"\n'),
        (".[(0,true,1)]", b"[10,20]\n", b"10\n", "-c", 5, b"Error: cannot index [10,20] with true\n"),
        ("(0,true,1) as $i | .[$i]", b"[10,20]\n", b"10\n", "-c", 5, b"Error: cannot index [10,20] with true\n"),
        ("label $o | .[(0,break $o,1)]", b"[10,20]\n", b"10\n"),
        ("label $o | (0,break $o,1) as $i | .[$i]", b"[10,20]\n", b"10\n"),
        ('first(.[(0,error("late"))])', b"[10,20]\n", b"10\n"),
        ('first((0,error("late")) as $i | .[$i])', b"[10,20]\n", b"10\n"),
        ('(.[(0,error("K"),1)] + empty),42', b"[10,20]\n", b"42\n"),
        ('(((0,error("K"),1) as $i | .[$i]) + empty),42', b"[10,20]\n", b"42\n"),
        ('((0,error("K"),1) as $i | (.[$i] + empty)),42', b"[10,20]\n", b"", "-c", 5, b'Error: "K"\n'),
        ("[(0,1)]", b"[10,20]\n", b"[0,1]\n"),
        ("(0,1) as $x | [$x]", b"[10,20]\n", b"[0]\n[1]\n"),
    ],
    "eval.bind": [
        ("(1,2) as $x | [.,$x]", b"10\n", b"[10,1]\n[10,2]\n"),
        ("1 as $x | (($x,2) as $x | (.,$x)), $x", b"10\n", b"10\n1\n10\n2\n1\n"),
        ('empty as $x | error("body")', b"10\n", b""),
        ('((1,error("E"),2) as $x | . + $x) + 0', b"10\n", b"11\n", "-c", 5, b'Error: "E"\n'),
        ("label $o | (1,break $o,2) as $x | . + $x", b"10\n", b"11\n"),
        ('first((1, error("late")) as $x | . + $x)', b"10\n", b"11\n"),
    ],
}


def run(program, options, query, data, files=(), cwd=None):
    return subprocess.run(
        [program, *options, query, *files], input=data, capture_output=True, timeout=10, cwd=cwd,
        env={**os.environ, "NO_COLOR": "1", "LC_ALL": "C"},
    )


def stream_runs(program, option, query, data, plan="records"):
    # A different reader can preserve the bytes while bypassing the path under test.
    with tempfile.TemporaryDirectory() as root:
        filename = "rows.jsonl"
        (Path(root) / filename).write_bytes(data)
        for name, files, stdin in (("<stdin>", (), data), (filename, (filename,), b"")):
            flags = [option, "--json-errors"]
            explain = run(program, ["--explain", *flags], query, stdin, files, root)
            if explain.returncode or explain.stderr or json.loads(explain.stdout)["plan"] != plan:
                raise ValueError(f"expected {plan} for {query!r} on {name}: {explain}")
            yield name, run(program, flags, query, stdin, files, root)


def planner_runs(program, option, query, data):
    plan = "path" if query in (".k // empty", ".k // false") else "records"
    yield from stream_runs(program, option, query, data, plan)
    # The identity definition inhibits planner shortcuts without changing the filter.
    control = f"def ordinary: .; ordinary | ({query})"
    yield from stream_runs(program, option, control, data, "records")

def parallel_runs(program, option, query, data):
    # A public dispatch decision does not prove a successful launch.
    # Before consuming any stdout, hold the coordinator on a full pipe.
    # 2110 prefix rows produce 4220 bytes. Errors at 2112 and 2113 lie in
    # distinct 64-row batches. The input-window case grows only its pad.
    if sys.platform != "linux":
        raise ValueError("ordered worker verification requires Linux procfs")
    import fcntl
    prefix = b'{"n":1,"ok":true}\n' * 2110
    output = b'1\n' * 2110
    filename = "rows.jsonl"
    with tempfile.TemporaryDirectory() as root:
        data = data.replace(b"@window@", b"x" * 524288)
        (Path(root) / filename).write_bytes((prefix + data).ljust(65536, b" "))
        for workers, tasks in ((1, 1), (2, 3)):
            command = [program, "--threads", str(workers), "--json-errors", option, query, filename]
            with subprocess.Popen(command, cwd=root, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, pipesize=4096,
                                  env={**os.environ, "NO_COLOR": "1", "LC_ALL": "C"}) as child:
                try:
                    if fcntl.fcntl(child.stdout, fcntl.F_GETPIPE_SZ) >= len(output):
                        raise ValueError("worker witness needs a pipe smaller than the prefix")
                    with selectors.DefaultSelector() as ready:
                        ready.register(child.stdout, selectors.EVENT_READ)
                        if not ready.select(timeout=10):
                            raise ValueError(f"no output for {command!r}")
                    live = len(list(Path(f"/proc/{child.pid}/task").iterdir()))
                    stdout, stderr = child.communicate(timeout=10)
                finally:
                    if child.poll() is None:
                        child.kill()
                        child.wait(timeout=5)
                if live != tasks or not stdout.startswith(output):
                    raise ValueError(f"{command!r}: expected prefix with {tasks} live tasks, got {live}. "
                                     "Check procfs, CPU affinity, memory limits and worker launch.")
                yield filename, subprocess.CompletedProcess(
                    command, child.returncode, stdout[len(output):], stderr)


def check(program, rule):
    cases = PRINTED_CASES[rule] if rule in PRINTED_CASES else CASES[rule]
    if not cases:
        raise ValueError(f"{rule} has no replay cases")
    for query, source, expected, *overrides in cases:
        option, code, errors = overrides or ("-c", 0, b"")
        if rule == "rjaq.planner":
            results = planner_runs(program, option, query, source)
        elif rule == "rjaq.parallel":
            results = parallel_runs(program, option, query, source)
        elif rule == "rjaq.stream":
            results = stream_runs(program, option, query, source)
        else:
            results = [("<stdin>", run(program, [option], query, source))]
        for name, result in results:
            diagnostic = errors.replace(b"<stdin>", name.encode())
            if (result.returncode, result.stdout, result.stderr) != (code, expected, diagnostic):
                raise ValueError(f"{rule} failed {option} {query!r} on {name} {source!r}, got "
                                 f"{result.returncode}, {result.stdout!r}, {result.stderr!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    parser.add_argument("rules", nargs="*")
    args = parser.parse_args()
    program = args.program.resolve(strict=True)
    registered = [*CASES, *PRINTED_CASES]
    rules = args.rules or registered
    if (not rules or len(set(registered)) != len(registered)
            or len(set(rules)) != len(rules) or not set(rules) <= set(registered)):
        parser.error("select distinct, registered semantic rules")
    for rule in rules:
        check(program, rule)
    print("Semantic replay passed: " + ", ".join(rules))


if __name__ == "__main__":
    main()
