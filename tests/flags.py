"""Byte-level CLI tests for formatting, shared input, files and modules."""

import argparse
import json
import os
from pathlib import Path
import select
import subprocess
import tempfile
import unittest
from unittest.mock import patch


class Flags(unittest.TestCase):
    def check(self, args, data=b"", expected=b"", status=0, *, quiet=False, **env):
        with self.subTest(args=args):
            process = subprocess.run(
                [self.program, *args], input=data, capture_output=True,
                env={**os.environ, "RJ_TEST": "value", **env}, timeout=10,
            )
            self.assertEqual(process.returncode, status, process.stderr)
            self.assertEqual(process.stdout, expected)
            if status == 0 or quiet:
                self.assertEqual(process.stderr, b"")
            if status in (2, 3, 5):
                self.assertTrue(process.stderr)

    def test_single_variable_binding_uses_the_outer_input_and_scope(self):
        for query, data, expected in [
            ("(0,1) as $x | [., $x]", b"[10,20]\n", b"[[10,20],0]\n[[10,20],1]\n"),
            ("1 as $x | ((2 as $x | $x), $x)", b"null\n", b"2\n1\n"),
            ("1 as $x | $x as $y | ((2 as $x | [$x,$y]),$x)", b"null\n", b"[2,1]\n1\n"),
            ("1 as $x | (($x,2) as $x | (.,$x)), $x", b"10\n", b"10\n1\n10\n2\n1\n"),
            ("((1,2) as $x | (., . + $x)) + 0", b"10\n", b"10\n11\n10\n12\n"),
            ("empty as $x | error(99)", b"10\n", b""),
            ("(empty as $x | error(99)) + 0", b"10\n", b""),
            ("label $out | ((1,break $out,2) as $x | . + $x)", b"10\n", b"11\n"),
            ("label $out | (((1,break $out,2) as $x | . + $x) + 0)", b"10\n", b"11\n"),
            ("first((1,input) as $x | . + $x), input", b"10\n73\n", b"11\n73\n"),
        ]:
            self.check(["-c", query], data, expected)

    def test_single_variable_binding_preserves_the_first_fault(self):
        for query in [
            '(1,error("E"),2) as $x | . + $x',
            '((1,error("E"),2) as $x | . + $x) + 0',
            '(1,2) as $x | (.+$x,error("E"))',
        ]:
            with self.subTest(query=query):
                result = subprocess.run([self.program, "-c", query], input=b"10\n",
                                        capture_output=True, timeout=10)
                self.assertEqual((result.returncode, result.stdout, result.stderr),
                                 (5, b"11\n", b'Error: "E"\n'))

    def test_with_entries_finishes_reading_before_conversion(self):
        q = ('{a:1,b:2}|[try with_entries(if .key=="a" then 5 else input end) '
             'catch .,[inputs]]')
        self.check(["-nc", q], b"4 5 6", b'["cannot index 5 with \\"key\\"",[5,6]]\n')

    def test_nested_quantifier_leaves_unneeded_input_unread(self):
        q = '[any((input,error("unread"));first((.,input|select(.)))),input]'
        self.check(["-nc", q], b"false true 99", b"[true,99]\n")

    def test_root_path_short_circuit_leaves_input_for_the_caller(self):
        for selector in [
            '[]',
            '([{p:[]}][] | .p)',
            'if .==0 then ([],[]) else [] end',
            '[range(80)|[]][]',
        ]:
            query = f'0 | [first(getpath({selector}) |= (.,input)), [inputs]]'
            self.check(["-nc", query], b"11 22 33", b"[0,[11,22,33]]\n")
        query = ('0 | [first(getpath([range(80)|[]][]) |= '
                 '(if .<78 then .+1 else (.,input) end)), [inputs]]')
        self.check(["-nc", query], b"11 22 33", b"[78,[11,22,33]]\n")

    def test_delpaths_array_index_order(self):
        data = b"[[0,1,2,3,4,5,6,7,8,9]]\n"
        for query, expected in [
            ("delpaths([[0,4],[0,6]])", b"[[0,1,2,3,5,6,8,9]]\n"),
            ("delpaths([[0,6],[0,4]])", b"[[0,1,2,3,5,7,8,9]]\n"),
            ("delpaths([[0,4],[0,4]])", b"[[0,1,2,3,6,7,8,9]]\n"),
        ]:
            self.check(["-c", query], data, expected)
            self.check(["-c", f". as $saved | {query} | ., $saved"], data, expected + data)

    def test_slice_endpoints_and_reversed_assignment(self):
        data = b"[0,1,2,3]\n"
        self.check(["-c", ".[:2], .[2:], .[-3:-1], .[3:1], (.[3:1] = [9])"], data,
                   b"[0,1]\n[2,3]\n[1,2]\n[]\n[0,1,2,9,3]\n")
        self.check(["-c", ".[{}], (.[-1:-3] |= . + [9]), (.[9:-9] = [8])"], data,
                   b"[0,1,2,3]\n[0,1,2,9,3]\n[0,1,2,3,8]\n")
        self.check(["-c", ".[3:1], (.[3:1] = [9])"], b"[]\n", b"[]\n[9]\n")
        self.check(["-c", ".[-18446744073709551615:18446744073709551615]"], data, data)

    def test_slice_endpoints_on_raw_input_and_bytes(self):
        # Raw input keeps the truncated final sequence together. Bytes use byte offsets.
        data = b"a\xff\xc3\xa9\xe2\x82"
        self.check(["-Rsj", ".[-1:]"], data, b"\xe2\x82")
        self.check(["-Rsj", ".[1:3]"], data, b"\xff\xc3\xa9")
        self.check(["-Rsc", ".[3:1]"], data, b'""\n')
        self.check(["-j", ".[-1:]"], br'b"a\xff\xc3\xa9\xe2\x82"', b"\x82")

    def test_getpath_interleaves_paths_and_replacements(self):
        self.check(["-nc", '{} | [getpath([1,2][] | [input][]) |= input, [inputs]]'],
                   b'["a"] 2 ["b"] 4', b'[{"a":2,"b":4},[]]\n')
        for paths in ['limit(2;inputs | .path)', 'limit(2;inputs) | .path']:
            self.check(["-nc", '{} | getpath(' + paths + ') |= input'],
                       b'{"path":["x"]} {"path":["a"]} {"path":["b"]} {"path":["c"]}',
                       b'{"x":{"path":["a"]},"b":{"path":["c"]}}\n')
        query = ('{y:1} | [getpath(([],input)) |= '
                 '(if isobject then (.,input) else input end),[inputs]]')
        self.check(["-nc", query], b'["y"] 2 {"y":3} 4 5',
                   b'[{"y":2},{"y":4},[5]]\n')

    def test_fresh_constructors_have_no_input_path(self):
        for expr, expected, status in [
            ("empty", b"", 4), ("null", b"null\n", 1), ("[]", b"[]\n", 0),
            ("[empty]", b"[]\n", 0), ("{}", b"{}\n", 0),
            ("path(.)", b"[]\n", 0), ("path(empty)", b"", 4),
        ]:
            self.check(["-ce", expr], b"13\n", expected, status, quiet=True)
        for expr in ['1', '"x"', 'true', 'null', '[]', '{}', '[empty]', '[.][0]', '{a:.}.a']:
            self.check(["-ce", f"path({expr})"], b"13\n", b"", 5)

    def test_constructor_collects_all_values_or_returns_the_first_signal(self):
        self.check(["-nc", '[null,false,7,9,"x",[1,2],[],{},empty]'],
                   expected=b'[null,false,7,9,"x",[1,2],[],{}]\n')
        for expr, prefix in [('[(1,error("bad"),2)]', b""),
                             ('7,[(1,error("bad"),error("later"))],9', b"7\n")]:
            result = subprocess.run([self.program, "-ce", expr], input=b"13\n",
                                    capture_output=True, timeout=10)
            self.assertEqual((result.returncode, result.stdout, result.stderr),
                             (5, prefix, b'Error: "bad"\n'))
        self.check(["-nc", 'try [(1,error("bad"),input)] catch .,input'], b"11\n", b'"bad"\n11\n')
        self.check(["-nce", 'label $out | [(1,break $out,2)],9'], status=4, quiet=True)

    def test_object_constructor_pairs_keys_before_values_and_retains_first_slot(self):
        self.check(["-nc", '{("a","b"):(1,2)}'], expected=b'{"a":1}\n{"a":2}\n{"b":1}\n{"b":2}\n')
        self.check(["-nc", '[{("a","b"):(input,input)},input]'], b"11 12 21 22 99\n",
                   b'[{"a":11},{"a":12},{"b":21},{"b":22},99]\n')
        self.check(["-nc", 'first({("a","b"):(input,input)}),input'],
                   b"11 12 21 22 99\n", b'{"a":11}\n12\n')
        self.check(["-nc", '{z:1,a:2,("z"):(3,4)}'], expected=b'{"z":3,"a":2}\n{"z":4,"a":2}\n')
        self.check(["-nc", 'try {(error("key")):error("value")} catch .'], expected=b'"key"\n')
        self.check(["-nce", '{(error("key")):empty}'], status=4, quiet=True)
        # rjaq extends the JSON-only object rule with jaq's non-text map keys.
        self.check(["-nc", '{("x",7):1}'], expected=b'{"x":1}\n{7:1}\n')
        for key in ("0", "123456789012345678901234567890"):
            query = f'{{({key}):1,"{key}":2}} | [.[{key}],.["{key}"]]'
            self.check(["-nc", query], expected=b'[1,2]\n')

    def test_map_values_stops_after_first_object_replacement(self):
        query = 'first(inputs|[map_values(select(.!=null)|[.,input],[.,input]),input])'
        self.check(["-nc", query], b'{"b":false,"a":1,"c":null} 1000 1001 1002',
                   b'[{"b":[false,1000],"a":[1,1001]},1002]\n')

    def test_unpaired_foreach_projection_keeps_updated_state(self):
        score = '(foreach ("x",1) as $n (0; .+1; .+$n))'
        self.check(["-nc", f"[first({score} * (input // empty)),[inputs]]"],
                   b"null 2 4", b"[6,[4]]\n")
        self.check(["-nc", "[{x:" + score + ",k:(input // empty)},[inputs]]"],
                   b"null 2 4", b'[{"x":3,"k":2},[4]]\n')

    def test_products_keep_attempted_reads(self):
        bad = b"{}\n{"
        msg = b"input starting at line 2: expected JSON value at byte 1"
        for op in [
            "input + empty", "inputs + empty", "select(input) + empty",
            "(if input then . else empty end) + empty",
            "{a:input,b:empty}", r'"\(input)\(empty)"', 'error("E") + input',
            "1 + (input + empty)",
            # A literal-key prefix evaluates single fields without each.
            "{a:[input],b:empty}", "({a:[inputs]} + empty)",
            "{a:([1] | map(input)),b:empty}", "{a:(10 | .[0]),b:[input],c:empty}",
        ]:
            with self.subTest(op=op):
                result = subprocess.run([self.program, "-ce", f"({op}),42"],
                                        input=bad, capture_output=True, timeout=10)
                self.assertEqual((result.returncode, result.stdout, result.stderr),
                                 (5, b"", b"Error: " + msg + b"\n"))
        # The filter never attempts the read. The next outer iteration
        # sees the malformed record after the first output is committed.
        self.check(["-ce", "(empty + input),42"], bad, b"42\n", 5)
        self.check(["-ce", "try (input + empty) catch ."], bad, b'"' + msg + b'"\n')
        self.check(["-ce", "(input + empty),42"], b"{}\n", b"42\n")
        self.check(["-nce", "(input + empty),input"], b"1\n2\n", b"2\n")
        self.check(["-nce", "first(7,input)"], b"{", b"7\n")
        self.check(["-nce", "first(7,input),input"], b"8\n", b"7\n8\n")
        self.check(["-nce", '(error("E") + empty),42'], b"", b"42\n")
        self.check(["-nce", 'try (error("E") + input) catch .'], b"1\n", b'"E"\n')

    def test_product_ends_before_the_second_partner(self):
        q = '(try (error("E") + (7,input)) catch 99),input'
        self.check(["-nce", q], b"7\n8\n", b"99\n7\n")
        # The read belongs to the consumer. Its failure must bypass the
        # producer's handler and retain its location on the first record.
        p = subprocess.run([self.program, "--json-errors", "-nce", "(try 1 catch 99) + input"],
                           input=b"{", capture_output=True, timeout=10)
        self.assertEqual((p.returncode, p.stdout), (5, b""))
        error = json.loads(p.stderr)
        self.assertEqual((error["code"], error["line"], error["byte"]), ("invalid_input", 1, 1))

    def test_product_transfer_needs_a_partner(self):
        for op in ["(break $o) + input", "{a:[break $o],b:[input]}"]:
            label = "label $o | 11, (try (" + op + ") catch 8),42"
            self.check(["-nce", label], b"{", b"11\n", 5)
            self.check(["-ce", label], b"{}\n{", b"11\n", 5)
            self.check(["-nce", "(" + label + "),input"], b"7\n8\n", b"11\n8\n")

        for op in ["(break $o) + empty", "halt + empty", "empty + halt", "halt + input"]:
            self.check(["-nce", "label $o | 11, (" + op + "),42"], b"", b"11\n42\n")
        self.check(["-nce", 'label $o | 11, ((break $o) + error("cancel")),42'], b"", b"11\n")
        for op in ["input + halt", "{a:[input],b:[halt]}"]:
            self.check(["-nce", f"try ({op}) catch 99"], b"{", b"99\n")
            self.check(["-nce", f"try ({op}) catch 99"], b"7\n", b"")

        nested = 'label $o | error("cancel") + ((break $o) + input)'
        self.check(["-nce", "(try (" + nested + ") catch .),input"], b'0\n1\n', b'"cancel"\n1\n')
        self.check(["-nce", "(try (halt + empty[input]) catch 99),input"], b"0\n1\n", b"1\n")
        self.check(["-nce", "(halt + (input[0])[0]) + (stderr | empty)"], b"{", b"")

    def test_product_label_restores_the_original_failure(self):
        body = "label $o | 11, (try ((break $o) + input) catch 8),42"
        self.check(["-nce", f"(try ({body}) catch 19),43"], b"{", b"11\n19\n43\n")
        self.check(["-nce", f"(try ({body}) catch 19),43"], b"7\n", b"11\n43\n")

    def test_protected_product_jump(self):
        for jump in ["break $o", "try break $o catch 9"]:
            for op in [f"({jump}) + empty", f"{{({jump}):empty}}",
                       f"{{a:({jump}),b:empty}}", rf'"\({jump})\(empty)"']:
                self.check(["-ce", f"label $o | ({op}),42"], b"10\n", b"42\n")
            # The left jump wins over a real partner. A right jump must
            # not displace an earlier fault, even inside another try.
            self.check(["-ce", f'label $o | 11, (({jump}) + error("Y")),42'], b"10\n", b"11\n")
            self.check(["-ce", f'label $o | (try (error("E") + ({jump})) catch .),42'],
                       b"10\n", b'"E"\n42\n')
            self.check(["-ce", f"label $o | 11, (label $o | 22, (({jump}) + 1),33),42"],
                       b"10\n", b"11\n22\n42\n")
            # The right side consumes one input per attempted pairing.
            self.check(["-nce", f"label $o | ((({jump}),input) + (input|empty)),input"],
                       b"1\n2\n3\n4\n", b"4\n")
        self.check(["-nce", "label $o | ((try (input,break $o,input) catch 9) + empty),input"],
                   b"1\n2\n3\n", b"3\n")
        self.check(["-nce", "(label $o | ((try break $o catch 9) + input),42),input"],
                   b"1\n2\n", b"2\n")
        # This jump comes from the consumer of 1, not the protected body.
        self.check(["-nce", "(label $o | ((try (1,input) catch 9) | break $o),42),input"],
                   b"7\n8\n", b"7\n")
        self.check(["-nce", "label $o | first(try (1,break $o,input) catch 9),input"],
                   b"7\n8\n", b"1\n7\n")

    def test_protected_jump_file_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            src, dst = root / "in.json", root / "out.json"

            def check(query, data, stdout, status=0, error=b"", *, commit=True):
                for flags, target in [([], None), (["-i"], src), (["-o", dst], dst)]:
                    with self.subTest(query=query, flags=flags):
                        src.write_bytes(data)
                        dst.write_bytes(b"[-1]\n")
                        before = {p: (p.stat().st_ino, p.read_bytes()) for p in root.iterdir()}
                        p = subprocess.run([self.program, "-ce", *flags, query, src.name], cwd=root,
                                           capture_output=True, timeout=10)
                        self.assertEqual((p.returncode, p.stdout, p.stderr),
                                         (status, b"" if target else stdout, error))
                        self.assertEqual(set(root.iterdir()), set(before))
                        for path, original in before.items():
                            if commit and path == target:
                                self.assertEqual(path.read_bytes(), stdout)
                            else:
                                self.assertEqual((path.stat().st_ino, path.read_bytes()), original)

            for prefix in ['select(error("E"),true)', '(if (error("E"),true) then . else empty end)']:
                for jump in ["break $out", "try break $out catch empty"]:
                    query = f"label $out | (({prefix} | {jump}) + "
                    check(query + "empty),42", b"10\n", b"42\n")
                    check(query + "1),42", b"10\n", b"", 5, b'Error: in.json: "E"\n', commit=False)

            for jump in ["break $out", "try break $out catch 9"]:
                body = f"label $out | 11, (({jump}) + input),42"
                check(body, b"10\n7\n", b"11\n")
                check(body, b"10\n{", b"11\n", 5,
                      b"Error: in.json: input starting at line 2: expected JSON value at byte 1\n",
                      commit=False)
                check(f"try ({body}) catch 19", b"10\n{", b"11\n19\n")
                check(f"label $out | 11, (halt + ({jump})),42", b"10\n", b"11\n", commit=False)
            check("label $o | 11, ((try (break $o,halt) catch 9) + empty),42",
                  b"10\n", b"11\n", commit=False)
            check("label $o | first(try (1,break $o) catch 9),42", b"10\n", b"1\n42\n")

    def test_buffered_reads_and_lazy_sources(self):
        # Dropping the pipe leaves the comma source incremental. The
        # empty continuation never asks for its second value.
        for query in [
            "path(foreach (1,input) as $x (.;empty)),42",
            "path(reduce (1,input) as $x (.;empty)),42",
            "((foreach (1,input) as $x (.;.)) |= empty),42",
            "path(foreach ((1,input)|.) as $x (empty;.)),42",
        ]:
            self.check(["-nce", query], b"{", b"42\n")
            self.check(["-nce", f"({query}),input"], b"5\n6\n", b"42\n5\n")
        # The buffered forms have read once by the time the continuation
        # discards the first result.
        for query in [
            "path(foreach ((1,input)|.) as $x (.;empty)),42",
            "path(reduce ((1,input)|.) as $x (.;empty)),42",
            "((foreach ((1,input)|.) as $x (.;.)) |= empty),42",
        ]:
            self.check(["-nce", f"({query}),input"], b"5\n6\n", b"42\n6\n")
        # first can stop after a buffered value. An ordinary error can
        # wait behind that value. A failed read has already consumed input.
        for query, expected in [
            ('first(((1//2) as $x | .) |= (1,error("later"))),42', b"1\n42\n"),
            ('first(path(foreach ((1,error("later"))|.) as $x (.;.))),42', b"[]\n42\n"),
        ]:
            self.check(["-nce", query], expected=expected)

        for query in [
            "first(reduce 1 as $x (.;(1,input)|.))",
            "first(foreach (1//2) as $x (.;(1,input)|.))",
        ]:
            # The first result is visible before the read.
            self.check(["-nce", query + ",42"], b"{", b"1\n42\n")
            self.check(["-nce", query + ",input"], b"5\n6\n", b"1\n5\n")
        # With a buffered update, a second read sees the next record.
        query = "first(reduce (1//2) as $x (.;(1,input)|.)),input"
        self.check(["-nce", query], b"5\n6\n", b"1\n6\n")
        self.check(["-nce", 'first(reduce (1//2) as $x (.;(1,error("later"))|.)),42'],
                   expected=b"1\n42\n")

    def test_product_transfer_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            src, dst = root / "in", root / "out"

            def snapshot():
                return {p.name: (p.read_bytes(), p.stat().st_mode, p.stat().st_ino) for p in root.iterdir()}

            def run(query, flags, edit):
                return subprocess.run([self.program, *options, flags, *edit, query, src],
                                      capture_output=True, timeout=10)

            for options in ([], ["--json-errors"]):
                new = root / ("new-json" if options else "new-plain")
                for edit in (["-i"], ["-o", dst], ["-o", new]):
                    dst.write_bytes(b"keep\n")
                    for record in [b"{}\n7\n", b"{}\n{"]:
                        src.write_bytes(record)
                        before = snapshot()
                        for query, status, stderr in [
                            ("try (halt + input) catch 99", 0, b""),
                            ("try {a:[halt],b:[input]} catch 99", 0, b""),
                            ("try (halt + .a[input]) catch 99", 0, b""),
                            ("try (halt + .[input]) catch 99", 0, b""),
                            ("def f(x): x; try (halt + f(input)) catch 99", 0, b""),
                            ("(halt_error(7) + input)?", 7, b"{}"),
                            ("(halt_error(7) + .a[input])?", 7, b"{}"),
                        ]:
                            with self.subTest(record=record, query=query, options=options, edit=edit):
                                p = run(query, "-ce", edit)
                                self.assertEqual((p.returncode, p.stdout, p.stderr), (status, b"", stderr))
                                self.assertEqual(snapshot(), before)

                    src.write_bytes(b"{}\n{")
                    before = snapshot()
                    for query in [
                        "try (halt + empty[input]) catch 99",
                        'try {a:[error("cancel")],b:[halt],c:input} catch 99',
                    ]:
                        p = run(query, "-ce", edit)
                        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))
                        self.assertEqual(snapshot(), before)

                    src.write_bytes(b"10\n")
                    before = snapshot()
                    for query, control in [
                        ('label $o | error("cancel") + (break $o)', 'error("cancel")'),
                        ('11,(label $o | error("cancel") + (break $o))', 'error("cancel")'),
                        ('label $o | {a:(10 | .[0]),b:[break $o]}', "10 | .[0]"),
                        (r'label $o | "\(error("cancel"))\(break $o)"', 'error("cancel")'),
                    ]:
                        error = run(control, "-c", [])
                        self.assertEqual(error.returncode, 5)
                        self.assertTrue(error.stderr)
                        for flags in ["-c", "-ce"]:
                            with self.subTest(query=query, options=options, flags=flags, edit=edit):
                                p = run(query, flags, edit)
                                self.assertEqual((p.returncode, p.stdout, p.stderr), (5, b"", error.stderr))
                                self.assertEqual(snapshot(), before)

                    # The first read consumes 10. The second one must either
                    # report the malformed record or supply the replacement.
                    query = "(label $o | (break $o) + input),input"
                    src.write_bytes(b"10\n{")
                    before = snapshot()
                    error = run("input", "-ce", [])
                    self.assertEqual(error.returncode, 5)
                    if options:
                        d = json.loads(error.stderr)
                        self.assertEqual((d["code"], d["line"], d["byte"]), ("invalid_input", 2, 1))
                    p = run(query, "-nce", edit)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (5, b"", error.stderr))
                    self.assertEqual(snapshot(), before)
                    src.write_bytes(b"10\n20\n30\n")
                    p = run(query, "-nce", edit)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))
                    self.assertEqual((src if edit == ["-i"] else edit[1]).read_bytes(), b"20\n")

    def test_failed_product_read_aborts_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            src, dst, new = root / "in", root / "out", root / "new"
            src.write_bytes(b"{}\n{")
            dst.write_bytes(b"keep\n")
            src.chmod(0o640)
            dst.chmod(0o644)

            def snapshot():
                return {p.name: (p.read_bytes(), p.stat().st_mode, p.stat().st_ino) for p in root.iterdir()}

            before = snapshot()
            for file, flags, status in [(src, "-ce", 5), (root, "-nce", 2)]:
                for options in ([], ["--json-errors"]):
                    def run(query, edit):
                        argv = [self.program, *options, flags, *edit, query, file]
                        return subprocess.run(argv, capture_output=True, timeout=10)

                    control = run("input", [])
                    self.assertEqual((control.returncode, control.stdout), (status, b""))
                    self.assertTrue(control.stderr)
                    if options:
                        diagnostic = json.loads(control.stderr)
                        self.assertEqual((diagnostic["file"], diagnostic["status"]), (str(file), status))
                        if status == 5:
                            self.assertEqual((diagnostic["code"], diagnostic["line"], diagnostic["byte"]),
                                             ("invalid_input", 2, 1))
                        else:
                            self.assertEqual(diagnostic["category"], "io")
                    edits = [[], ["-o", dst], ["-o", new]]
                    if file == src:
                        edits.append(["-i"])
                    for query, prefix in [
                        ("(input + empty),42", b""), ("7,(inputs + empty),42", b"7\n"),
                        ("(input + empty),false", b""), ("inputs + empty", b""),
                        ("{a:[input],b:empty},42", b""),
                        ("label $o | {a:[break $o],b:[input],c:empty},42", b""),
                        ("label $o | limit(1; (break $o) + input) + empty,42", b""),
                        ("label $o | (break $o) + input", b""),
                        ("label $o | 11,(try ((break $o)+input) catch 8),42", b"11\n"),
                        ("label $o | 11,(try ((try break $o catch 9)+input) catch 8),42", b"11\n"),
                        ("label $o | 11, ((try break $o catch 9) + .a[input]),42", b"11\n"),
                        ("label $o | 11, ((break $o) + .a[input]),42", b"11\n"),
                        ('label $o | error("cancel") + ((break $o) + input)', b""),
                        ('label $o | try {a:[error("cancel")],b:[break $o],c:input} catch 99', b""),
                        ("first(((1//2) as $x | .) |= (1,(label $i | (break $i)+input))),input", b""),
                        ("first(path(foreach ((1,input)|.) as $x (.;.))),input", b""),
                        ("label $o | first(((1//2) as $x | .) |= (1,(break $o)+input)),42", b""),
                        ("label $o | first(path(foreach ((1,(break $o)+input)|.) as $x (.;.))),42", b""),
                        ("7,path(foreach ((1,input)|.) as $x (.;.)),42", b"7\n"),
                        ("path(foreach ((1,input)|.) as $x (.;empty)),42", b""),
                        ("path(reduce ((1,input)|.) as $x (.;empty)),42", b""),
                        ("((foreach ((1,input)|.) as $x (.;.)) |= empty),42", b""),
                        ("path(foreach ((1,input)|.) as $x (.;.)),42", b""),
                        ("first(reduce (1//2) as $x (.;(1,input)|.)),42", b""),
                        ("(label $o | reduce ((1,2)//3) as $x "
                         "(.;if $x==1 then ((1,input)|.) else break $o end)),42", b""),
                        ("label $o | first(reduce (1//2) as $x (.;(1,(break $o)+input)|.)),42", b""),
                        ("first(foreach (1//2) as $x (.;(1,2,input)|.;if .==2 then . else empty end)),42", b""),
                        ("first(([1] as [$x] | .) |= (1,input)),input", b""),
                        ("first((if (1//2) then . else empty end) |= (1,input)),input", b""),
                    ]:
                        for edit in edits:
                            with self.subTest(file=file, options=options, query=query, edit=edit):
                                p = run(query, edit)
                                self.assertEqual((p.returncode, p.stdout, p.stderr),
                                                 (status, b"" if edit else prefix, control.stderr))
                                self.assertEqual(snapshot(), before)

            # An explicit handler can make the edit successful, even if
            # -e later reports an empty result.
            for query, expected, status in [
                ("try (input + empty) catch 99", b"99\n", 0),
                ("try (input + empty) catch false", b"false\n", 1),
                ("try (input + empty) catch empty", b"", 4),
                ("(input + empty)?", b"", 4),
            ]:
                self.check(["-ce", "-o", dst, query, src],
                           status=status, quiet=True)
                self.assertEqual(dst.read_bytes(), expected)

    def test_product_partner_decides_whether_a_binding_error_surfaces(self):
        for left in [".", "select(.bad,true)", "(if (.bad,true) then . else empty end)"]:
            product = f"(({left} as [$a] | $a) + empty)"
            self.check(["-ce", product + ",42"], b"10\n", b"42\n")
            with self.subTest(left=left):
                result = subprocess.run([self.program, "-ce", product + ',error("END")'],
                                        input=b"10\n", capture_output=True, timeout=10)
                self.assertEqual((result.stdout, result.stderr, result.returncode),
                                 (b"", b'Error: "END"\n', 5))

        paired = "((. as [$a] | $a) + 1),42"
        result = subprocess.run([self.program, "-ce", paired], input=b"10\n",
                                capture_output=True, timeout=10)
        self.assertEqual((result.stdout, result.stderr, result.returncode),
                         (b"", b"Error: cannot index 10 with 0\n", 5))
        self.check(["-ce", "(.[0] + empty),42"], b"10\n", b"42\n")
        self.check(["-nce", "10 | ((. as [$a] | $a) + (input|empty)),input"],
                   b"1\n2\n4\n", b"2\n")

        self.check(["-ce", '((. as {(error("key")):$a} | $a) + empty),42'], b"10\n", b"42\n")

    def check_binding_files(self, query, data, output, status=0, *, flags=(), error=b"", commit=True):
        # Check all files, including an unrelated destination and any staging leftovers.
        for target, options in [
            (None, []),
            ("in.json", ["-i"]),
            ("out.json", ["-o", "out.json"]),
            ("new.json", ["-o", "new.json"]),
        ]:
            args = [*flags, "-ce", *options, query, "in.json"]
            with self.subTest(args=args, data=data), tempfile.TemporaryDirectory() as tmp:
                files = {"in.json": data, "out.json": b"[-1]\n"}
                for name, content in files.items():
                    Path(tmp, name).write_bytes(content)
                def snapshot():
                    return {p.name: (p.stat().st_mode, p.stat().st_ino) for p in Path(tmp).iterdir()}
                before = snapshot()
                result = subprocess.run([self.program, *args], cwd=tmp, input=b"",
                                        capture_output=True, timeout=10)
                # An empty result under -e still commits a successful edit.
                if target and commit:
                    files[target] = output
                else:
                    self.assertEqual(snapshot(), before)
                actual = {p.name: p.read_bytes() for p in Path(tmp).iterdir()}
                self.assertEqual((result.returncode, result.stdout, result.stderr, actual),
                                 (status, b"" if target else output, error, files))

    def check_binding_read_failure(self, query, flags, data, line, prefix=b""):
        message = f"input starting at line {line}: expected JSON value at byte 1"
        report = dict(kind="diagnostic", line=line, byte=1, file="in.json", category="input",
                      message=message, status=5, code="invalid_input")
        error = json.dumps(report, separators=(",", ":")) if flags else "Error: in.json: " + message
        self.check_binding_files(query, data, prefix, 5, flags=flags,
                                 error=(error + "\n").encode(), commit=False)

    def check_binding_directory(self, query, flags):
        # A read failure has a different diagnostic and exit status from malformed data.
        with self.subTest(flags=flags), tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([self.program, *flags, "-nce", query, "."], cwd=tmp,
                                    input=b"", capture_output=True, timeout=10)
            message = "Is a directory (os error 21)"
            report = dict(kind="diagnostic", file=".", category="io", message=message, status=2)
            error = json.dumps(report, separators=(",", ":")) if flags else "Error: .: " + message
            self.assertEqual((result.returncode, result.stdout, result.stderr),
                             (2, b"", (error + "\n").encode()))

    def test_product_binding_reaches_a_later_read(self):
        # The bad pattern has no partner. Execution continues to the
        # second generator item, which must not lose a failed read.
        product = "(((.,input) as [$a] | $a) + empty)"
        bad = b"10\n{"
        for flags in [[], ["--json-errors"]]:
            for query in [
                product + ",42", product, "(((.,inputs) as [$a] | $a) + empty),42",
                "(((.,[7]) as [$a] | input) + empty),42",
                "((. as [$a] | $a) + input),42",
                "((. as [$a] | $a) + (input + empty)),42",
            ]:
                self.check_binding_read_failure(query, flags, bad, 2)
            self.check_binding_read_failure("7," + product + ",42", flags, bad, 2, b"7\n")
            self.check_binding_directory("10 | (" + product + ",42)", flags)
            self.check_binding_files("try " + product + " catch 9", bad, b"9\n", flags=flags)
            self.check_binding_files(product + ",42", b"10\n[3]\n", b"42\n", flags=flags)

    def test_product_dynamic_key_preserves_input_failures(self):
        query = "((. as {(input):$a} | $a) + empty),42"
        good = b'{"x":8}\n"x"\n'
        bad = b"{}\n{"
        for flags in [[], ["--json-errors"]]:
            self.check_binding_files(query, good, b"42\n", flags=flags)
            self.check_binding_read_failure(query, flags, bad, 2)
            self.check_binding_read_failure(query, flags, good + bad, 4, b"42\n")
            self.check_binding_directory(query, flags)

        self.check(["-ce", "(. as {(input):$a} | $a) + 1"], good, b"9\n")
        self.check(["-ce", "try ((. as {(input):$a} | $a) + empty) catch 9"], bad, b"9\n")
        self.check(["-ce", 'try ((. as {(error("key")):$a} | $a) + 1) catch .'], b"10\n", b'"key"\n')

    def test_product_binding_error_and_control_order(self):
        for right in ["(break $out)", "halt", "halt(4)"]:
            query = f"((. as [$a] | $a) + {right})"
            self.check_binding_files("label $out | " + query + ",42", b"10\n", b"", 5,
                                     error=b"Error: in.json: cannot index 10 with 0\n", commit=False)
            self.check_binding_files("label $out | (try " + query + " catch 9),42",
                                     b"10\n", b"9\n42\n")
        # A key that fails before any pairing keeps the attempted read.
        query = "label $out | ((. as {((break $out) + input):$a} | $a) + empty),42"
        for flags in [[], ["--json-errors"]]:
            self.check_binding_read_failure(query, flags, b"{}\n{", 2)

    def test_product_binding_catch_migration(self):
        self.check_binding_files("try ((. as [$a] | $a) + empty) catch 9", b"10\n", b"", 4)
        self.check_binding_files("try (. as [$a] | ($a + empty)) catch 9", b"10\n", b"9\n")

        rows = b"101\n102\n"
        self.check_binding_files("10 | (try ((. as [$a] | $a) + input) catch 9),input",
                                 rows, b"9\n102\n", flags=("-n",))
        self.check_binding_files("10 | (try (. as [$a] | ($a + input)) catch 9),input",
                                 rows, b"9\n101\n", flags=("-n",))

    def test_product_binding_preserves_lexical_exits(self):
        # Preparing a key can still unwind before any body is entered.
        for right in ["1", "empty"]:
            query = f"label $out | 11, ((. as {{(break $out):$a}} | $a) + {right}), 99"
            self.check_binding_files(query, b"10\n", b"11\n")

        for binding in [". as $a", "[0] as [$a]"]:
            for jump in ["break $out", "try break $out catch empty"]:
                left = f"{binding} | {jump}"
                for right, expected in [("1", b"11\n"), ("empty", b"11\n99\n")]:
                    query = f"label $out | 11, (({left}) + {right}), 99"
                    self.check_binding_files(query, b"10\n", expected)
                for flags in [[], ["--json-errors"]]:
                    query = f"label $out | 11, (({left}) + input), 99"
                    self.check_binding_read_failure(query, flags, b"10\n{", 2, b"11\n")

        # The first pattern fails. The second succeeds and its protected
        # jump also has no partner. A later failed read must cancel the edit.
        left = "(.,[0],input) as [$a] | try break $out catch empty"
        query = f"label $out | 11, (({left}) + empty), 99"
        self.check_binding_files(query, b"10\n[1]\n", b"11\n99\n")
        self.check_binding_read_failure(query, ["--json-errors"], b"10\n{", 2, b"11\n")

    def test_unpaired_errors_preserve_input_order(self):
        for left in [
            '(error("L"),input)',
            'if true then error("L"),input else . end',
            'def f($x): $x; f(error("L"),input)',
            'def f(g): g; f(error("L"),input)',
            '0 as $x | (error("L"),input)',
            'try error("inner") catch (error("L"),input)',
            'limit(2;error("L"),input)',
            'label $end | (error("L"),input)',
        ]:
            # The first partner consumes 1 and emits nothing. The second
            # pair consumes 2 and 4. Only the final 5 should be left.
            query = f'[try (({left}) + (input|select(.%2==0))) catch .,[inputs]]'
            self.check(["-nc", query], b"1 2 4 5", b"[6,[5]]\n")
        for expr, expected in [
            ('error("L")+input', b'["L",[2,4,5]]\n'),
            ('{a:error("L"),b:input,c:empty}', b"[[2,4,5]]\n"),
            ('{(error("L")):input,b:input}', b'["L",[4,5]]\n'),
            (r'"\(error("L"))\(input)\(empty)"', b"[[2,4,5]]\n"),
            ('{a:(error(9),input)} + empty', b"[[2,4,5]]\n"),
            ('[0,1,2,3,4][error(9),input] + empty', b"[[2,4,5]]\n"),
            ('first((1,error("L"))+(input,input))', b"[2,[2,4,5]]\n"),
        ]:
            self.check(["-nc", f"[try ({expr}) catch .,[inputs]]"], b"1 2 4 5", expected)

    def test_fold_input_order_and_cancellation(self):
        data = b"1\n2\n3\n4\n"
        for query, expected in [
            ("[nth((0,1);inputs),[inputs]]", b"[1,[2,3,4]]\n"),
            ("[first(foreach inputs as $v (0; $v,input)),[inputs]]", b"[1,[2,3,4]]\n"),
            ("[reduce inputs as $v ((0,1); .+$v)]", b"[10,11]\n"),
            ("[reduce input as $v (input; [.,$v]),[inputs]]", b"[[2,1],[3,4]]\n"),
            ("[first(reduce inputs as $v (0; .+inputs)),[inputs]]", b"[6,[]]\n"),
            ("[foreach (1,2) as $v (0; .+1,.+2; [.,input])]",
             b"[[1,1],[2,2],[3,3],[2,4],[3],[4]]\n"),
            ("def pair($n): $n,input; [first(reduce (1,2) as $v (0; .+pair($v))),[inputs]]",
             b"[3,[1,2,3,4]]\n"),
            ("[reduce limit(3;inputs) as $v (range(2); if .==0 then empty else .+$v end),[inputs]]",
             b"[7,[4]]\n"),
        ]:
            self.check(["-nc", query], data, expected)

    def test_input_sum_defaults_and_error_order(self):
        data = b'{}\n{"n":null}\n{"n":false}\n{"n":0}\n{"n":2}\n'
        for term in ["$r.n // 0", "if $r.n then $r.n else 0 end"]:
            query = f"reduce inputs as $r (0; . + ({term}))"
            self.check(["-nc", query], b"", b"0\n")
            self.check(["-nc", query], data, b"2\n")
            self.check_sum_errors(query, [
                (b'{"n":2}\n{"n":"bad"}\n{"n":', 'cannot calculate 2 + "bad"', {}),
                (b'{"n":2}\n7\n{"n":', 'cannot index 7 with "n"', {}),
                (b'{"n":2}\n{"n":', 'input starting at line 2: expected JSON value at byte 5',
                 {"line": 2, "byte": 5}),
            ])
        self.check(["-nc", "reduce inputs as $r (0; . + ($r.n // 7))"], data, b"23\n")
        self.check(["-nc", "reduce inputs as $row (-1; . + ($row.tokens // 1.5))"],
                   b'{} {"tokens":2}', b"2.5\n")

    def check_sum_errors(self, query, cases):
        for records, message, location in cases:
            report = dict(kind="diagnostic", **location, file="<stdin>",
                          category="input" if location else "evaluation", message=message, status=5)
            if location:
                report["code"] = "invalid_input"
            for flags, error in [
                ([], "Error: " + message),
                (["--json-errors"], json.dumps(report, separators=(",", ":"))),
            ]:
                with self.subTest(query=query, records=records, flags=flags):
                    p = subprocess.run([self.program, *flags, "-nc", query], input=records,
                                       capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (5, b"", (error + "\n").encode()))

    def test_filtered_nested_sum_error_order(self):
        query = "map(select(.ok) | .response.usage.total_tokens) | add"
        self.check(["-cs", query], b"", b"null\n")
        last = b'{"response":{"usage":true},"ok":false}\n'
        self.check(["-cs", query], last, b"null\n")
        # A later mapper error precedes addition only when its flag passes.
        prefix = (b'{"ok":true,"response":{"usage":{"total_tokens":1}}}\n'
                  b'{"ok":true,"response":{"usage":{"total_tokens":"abc"}}}\n')
        for row, message in [(last, b'cannot calculate 1 + "abc"'),
                             (last.replace(b"false", b"true"), b'cannot index true with "total_tokens"')]:
            for code in (query, "def original: .; original | (" + query + ")"):
                p = subprocess.run([self.program, "-cs", code], input=prefix + row, capture_output=True, timeout=10)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (5, b"", b"Error: " + message + b"\n"))

    def test_nested_input_sum_defaults_and_error_order(self):
        data = (b'{}\n{"usage":null}\n{"usage":{}}\n{"usage":{"total_tokens":null}}\n'
                b'{"usage":{"total_tokens":false}}\n{"usage":{"total_tokens":0}}\n{"usage":{"total_tokens":2}}\n')
        for default, expected in [(0, b"2\n"), (7, b"37\n")]:
            query = f"reduce inputs as $r (0; . + ($r.usage.total_tokens // {default}))"
            self.check(["-nc", query], b"", b"0\n")
            self.check(["-nc", query], data, expected)
            self.check_sum_errors(query, [
                (b'{"usage":{"total_tokens":"bad"}}\n{"usage":', 'cannot calculate 0 + "bad"', {}),
                (b'{"usage":4}\n{"usage":', 'cannot index 4 with "total_tokens"', {}),
                (b'{"usage":{"total_tokens":2}}\n{"usage":', 'input starting at line 2: expected JSON value at byte 9',
                 {"line": 2, "byte": 9}),
            ])
        self.check(["-nc", 'reduce inputs as $row (-1; . + ($row.a["b.c"].d // 1.5))'],
                   b'{} {"a":{"b.c":{"d":2}}}', b"2.5\n")

    def test_indexed_summary_defaults(self):
        query = "{tokens:(.messages[1].usage.total_tokens // 7)}"
        for row, want in [
            (b'{}', 7), (b'{"messages":[]}', 7), (b'{"messages":[{}]}', 7),
            (b'{"messages":[0,{}]}', 7),
            (b'{"messages":[0,{"usage":{"total_tokens":null}}]}', 7),
            (b'{"messages":[0,{"usage":{"total_tokens":false}}]}', 7),
            (b'{"messages":[0,{"usage":{"total_tokens":0}}]}', 0),
            (b'{"messages":[0,{"usage":{"total_tokens":4}}]}', 4),
        ]:
            self.check(["-c", query], row, b'{"tokens":%d}\n' % want)

    def test_indexed_default_keeps_projection_with_whole_array(self):
        messages = b'[{"usage":{"total_tokens":314}}]'
        data = b'{"messages":' + messages + b',"unused":"' + b'x' * (1 << 20) + b'"}'
        tokens = 'tokens:(.messages[0].usage.total_tokens // 7)'
        for query, want in [
            ('{all:.messages,' + tokens + '}', b'{"all":' + messages + b',"tokens":314}\n'),
            ('{' + tokens + ',all:.messages}', b'{"tokens":314,"all":' + messages + b'}\n'),
        ]:
            plan = subprocess.check_output([self.program, "--explain", "-c", query], timeout=10)
            self.assertEqual(json.loads(plan)["plan"], "summary", query)
            self.check(["-c", query], data, want)

    def test_input_sum_replay_and_cancellation(self):
        for query, records, expected in [
            ('def inputs: {"n":7}, {}; reduce inputs as $r (0; . + ($r.n // 0))',
             b'unread', b'7\n'),
            ('[reduce inputs as $r (0; . + ($r.n // empty)), [inputs]]',
             b'{} {"n":1} {"n":4}', b'[[{"n":1},{"n":4}]]\n'),
            ('[reduce inputs as $r (0; . + ($r.n // (1,10)))]',
             b'{} {"n":3} {} {"n":4}', b'[9,18,18,27]\n'),
            ('[reduce inputs as $r ((0,10); . + ($r.n // 0))]',
             b'{"n":2} {} {"n":1}', b'[3,13]\n'),
            ('reduce inputs as $r (0; . + ($r.n // input))',
             b'{} 7 {"n":3}', b'10\n'),
            ('[first(foreach inputs as $r (0; . + ($r.n // 0))), [inputs]]',
             b'{} {"n":1} {"n":4}', b'[0,[{"n":1},{"n":4}]]\n'),
            ('[first(reduce inputs as $r (0; . + ($r.n // (1,input)))), [inputs]]',
             b'{} {"n":2}', b'[3,[]]\n'),
            ('try (reduce inputs as $r (0; . + ($r.n // 0))) catch [.,input]',
             b'{"n":2}\n{"n":"bad"}\n{"n":5}', b'["cannot calculate 2 + \\"bad\\"",{"n":5}]\n'),
            ('try (reduce inputs as $r (0; . + ($r.usage.total_tokens // 7))) catch [.,input]',
             b'{}\n{"usage":{"total_tokens":"bad"}}\n42\n99', b'["cannot calculate 7 + \\"bad\\"",42]\n'),
            ('[reduce inputs as $r (0; . + ($r.a.n // (1,10)))]',
             b'{} {"a":{"n":3}} {} {"a":{"n":4}}', b'[9,18,18,27]\n'),
            ('reduce inputs as $r (0; . + ($r.a.n // input))', b'{} 7 {"a":{"n":3}}', b'10\n'),
        ]:
            self.check(["-nc", query], records, expected)

    def test_branch_after_a_long_fold_prefix(self):
        for n in (2, 33, 256):
            query = (
                "def pair($x): $x,input; "
                f"[first(reduce range(1;{n + 1}) as $v "
                f"(0; if $v == {n - 1} then pair($v) else .+$v end)),[inputs]]"
            )
            self.check(["-nc", query], b"10\n20\n", f"[{2 * n - 1},[10,20]]\n".encode())

    def test_dynamic_key_input_is_shared_by_base_results(self):
        data = b"[[1,2],[3,4]]\n0\n1\n"
        for query, expected in [
            ("[(.[])[input],[inputs]]", b"[1,3,[1]]\n"),
            ("[path((.[])[input]),[inputs]]", b"[[0,0],[1,0],[1]]\n"),
            ("def f(k): ((.[])[k] += 9); [f(input),[inputs]]", b"[[[10,2],[12,4]],[1]]\n"),
            ("[((.[])[input:] |= []),[inputs]]", b"[[[],[]],[1]]\n"),
            ("[try empty[input|.x] catch .,[inputs]]", b"[[1]]\n"),
            ("[(reduce input as $i (.[input]; .[$i])) += 5]", b"[[[1,2],[8,4]]]\n"),
            ("def input: 1,0; [(.[])[input],[inputs]]", b"[2,1,4,3,[0,1]]\n"),
            ("def f($x): .; [first(f(0,1) |= (.,input)),[inputs]]", b"[[[1,2],[3,4]],[0,1]]\n"),
        ]:
            self.check(["-c", query], data, expected)
        self.check(["-nc", "[[1,2],[3,4]] | [((.[])[input|.[0]] += 9),[inputs]]"],
                   b"[0]\n[1]\n", b"[[[10,2],[12,4]],[[1]]]\n")
        self.check(["-c", "[.[input,1],[inputs]]"], b"[10,20,30]\n0\n1\n2\n",
                   b"[10,20,[1,2]]\n")

    def test_prepared_key_order_and_catches(self):
        for query, output in [
            ("empty[input],[inputs]", b"[1]\n"),
            ("empty[input|.x],[inputs]", b"[1]\n"),
            ("(.a[input|.x] + empty),[inputs]", b"[1]\n"),
            ("empty[inputs],[inputs]", b"[0,1]\n"),
            ("empty[input][input],[inputs]", b"[]\n"),
            ("def input: 4; empty[input],[inputs]", b"[0,1]\n"),
            ("first(7,empty[input]),[inputs]", b"7\n[0,1]\n"),
        ]:
            self.check(["-nc", query], b"0 1", output)
        self.check(["-nce", "empty[input]"], status=4, quiet=True)
        self.check(["-nce", "empty[input],42"], expected=b"42\n")
        # Only a catch around the read or the path can suppress the error.
        for query, output in [
            ("empty[input?],42", b"42\n"),
            ("(empty[input])?,42", b"42\n"),
            ("try empty[input] catch [.,[inputs]]",
             b'["input starting at line 1: expected JSON value at byte 3",[]]\n'),
            ("first(7,empty[input])", b"7\n"),
        ]:
            self.check(["--json-errors", "-nce", query], b"[1,]", output)
        self.check_sum_errors('try empty[input] catch error("later")',
                              [(b"[1,]", '"later"', {})])

    def test_dynamic_key_read_failure_preserves_files(self):
        # Each case runs on stdout and on three disposable staging paths.
        # A directory on Linux raises a real read error with no InputLog.
        cases = [
            ("-nce", b"[1,]", query, prefix, 1, 3) for query, prefix in [
                ("7,empty[input],42", b"7\n"),
                ("empty[input|.x],42", b""),
                ("empty[input]?", b""),
                ("path(empty[input]),42", b""),
                ("(empty[input] |= .),42", b""),
                ('empty[input][input],error("later")', b""),
            ]
        ]
        cases += [("-ce", b"{}\n{", f"({path} + empty),42", b"", 2, 1)
                  for path in (".a[input]", ".a[first(inputs)]", ".[input]")]
        cases.append(("-nce", b"0\n{", "empty[input|.x][input],42", b"", 2, 1))
        cases.append(("-nce", None, "7,empty[input],42", b"7\n", None, None))
        for mode, data, query, prefix, line, byte in cases:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                src, dst = root / "in.json", root / "old.json"
                if data is None:
                    src.mkdir()
                    message = "Is a directory (os error 21)"
                    report = dict(status=2, category="io")
                else:
                    src.write_bytes(data)
                    src.chmod(0o640)
                    message = f"input starting at line {line}: expected JSON value at byte {byte}"
                    report = dict(status=5, category="input", code="invalid_input", line=line, byte=byte)
                dst.write_bytes(b"keep\n")
                dst.chmod(0o604)
                report.update(kind="diagnostic", file=str(src), message=message)

                def snapshot():
                    return {p.name: (p.stat().st_ino, p.stat().st_mode, None if p.is_dir() else p.read_bytes())
                            for p in root.iterdir()}

                before = snapshot()
                for edit in ([], ["-i"], ["-o", dst], ["-o", root / "new.json"]):
                    for flags in ([], ["--json-errors"]):
                        with self.subTest(query=query, data=data, edit=edit, flags=flags):
                            p = subprocess.run([self.program, mode, *flags, *edit, query, src],
                                               input=b"", capture_output=True, timeout=10)
                            self.assertEqual(snapshot(), before)
                            self.assertEqual((p.returncode, p.stdout), (report["status"], b"" if edit else prefix))
                            if flags:
                                self.assertEqual(json.loads(p.stderr), report)
                            else:
                                self.assertEqual(p.stderr, f"Error: {src}: {message}\n".encode())

    def test_replacement_branches_read_input_depth_first(self):
        data = b'"1" "2" "3" "4" "5" "6"'
        for rhs in ["(input,input)", "(input,input) | .", "limit(2;inputs)", "def f: input,input; f"]:
            self.check(["-nc", f'"aa" | [first(gsub("a"; {rhs})), [inputs]]'],
                       data, b'["12",["3","4","5","6"]]\n')
        self.check(["-nc", '"aa" | [gsub("a";(input,input))]'], data,
                   b'["12","13","45","46"]\n')
        for expr in ["input,input", "(input,input)|.", "def pair: input,input; pair"]:
            self.check(["-nc", f'"ab" | [sub(({expr});input),[inputs]]'],
                       b'"a" "X" "b" "Y"', b'["XbaY",[]]\n')
            self.check(["-nc", f'"ab" | [sub("a";input;({expr})),[inputs]]'],
                       b'"i" "X" "g" "Y"', b'["XbYb",[]]\n')

    def test_conditional_updates_share_the_input_cursor(self):
        for query, expected in [
            ("first(until(true;.) |= (1,input))", b"[1,[2,3,4,5]]\n"),
            ("first(select(input,input) |= (input,error(9)))", b"[5,[]]\n"),
            ("first(select(limit(2;inputs)|.%2==0) |= (1,error(2)))", b"[1,[4,5]]\n"),
            ("(select(inputs|.>0) |= empty)", b"[[3,4,5]]\n"),
        ]:
            self.check(["-nc", f"0 | [{query},[inputs]]"], b"2 3 4 5", expected)

    def test_input_returns_complete_object_on_open_pipe(self):
        # Keep the writer open. A self-delimiting value needs neither a
        # trailing newline nor EOF, and input should not wait for another.
        reader, writer = os.pipe()
        try:
            os.write(writer, b'{"log":"done"}')
            proc = subprocess.run([self.program, "-nc", "input"], stdin=reader,
                                  capture_output=True, timeout=10)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout, b'{"log":"done"}\n')
            self.assertEqual(proc.stderr, b"")
        finally:
            os.close(writer)
            os.close(reader)

    def test_halt_rolls_back_output(self):
        with tempfile.TemporaryDirectory() as directory:
            src = Path(directory, "input")
            dest = Path(directory, "output")
            src.write_bytes(b"1")
            dest.write_bytes(b"42")
            for args in (["-i"], ["-o", dest]):
                for expr, status in (("2,halt", 0), ("2,halt(7)", 7),
                                     ("try halt(7) catch .", 7), ("2,halt_error", 5)):
                    self.check([*args, expr, src], status=status)
                    self.assertEqual(src.read_bytes(), b"1")
                    self.assertEqual(dest.read_bytes(), b"42")
                    self.assertEqual(set(Path(directory).iterdir()), {src, dest})

    def test_toml_empty_key(self):
        for source, toml in [
            (b'{"":1}', b'"" = 1\n'),
            (b'{"":{"":1}}', b'[""]\n"" = 1\n'),
            (b'{"":[{"":1},{"":2}]}', b'[[""]]\n"" = 1\n\n[[""]]\n"" = 2\n'),
            (b'{"a":[{"":1},2]}', b'a = [{"" = 1}, 2]\n'),
        ]:
            with self.subTest(source=source):
                self.check(["--to", "toml"], source, toml)
                self.check(["--from", "toml", "-c"], toml, source + b"\n")
                self.check(["-c", "totoml | fromtoml"], source, source + b"\n")
        self.check(["--from", "toml"], b" = 1\n", status=5)

    def test_toml_numeric_range(self):
        valid = b'{"min":-9223372036854775808,"max":9223372036854775807,"f":1e308}'
        text = b'min = -9223372036854775808\nmax = 9223372036854775807\nf = 1e308\n'
        self.check(["--to", "toml", "."], valid, text)
        self.check(["-c", "totoml | fromtoml"], valid, valid + b"\n")
        special = b'x = inf\ny = -inf\nz = nan\n'
        self.check(["--from", "toml", "--to", "toml", "."], special, special)
        self.check(["--from", "toml", "-j", "totoml"], special, special)

        for number, kind in [(b"9223372036854775808", "integer"),
                             (b"-9223372036854775809", "integer"), (b"1e999", "float")]:
            obj = b'{"n":' + number + b'}'
            message = f"TOML {kind} out of range".encode()
            for data in (obj, b'{"nested":' + obj + b'}', b'{"tables":[' + obj + b']}',
                         b'{"array":[[1,' + number + b']]}', b'{"inline":[0,' + obj + b']}'):
                with self.subTest(data=data):
                    p = subprocess.run([self.program, "--to", "toml", "."], input=data, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (2, b"", b"Error: " + message + b"\n"))
                    self.check(["-c", "totoml | try fromtoml catch -1"], data, b"-1\n")
            self.check(["-j", "totoml"], obj, b"n = " + number + b"\n")
            self.check(["-c", "."], obj, obj + b"\n")
            self.check(["-c", "toyaml | fromyaml"], obj, obj + b"\n")
            with self.subTest(number=number), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "data.toml"
                path.write_bytes(b"original\n")
                self.check(["--to", "toml", "-o", str(path), "."], valid + b"\n" + obj, status=2)
                self.assertEqual(path.read_bytes(), b"original\n")
                self.assertEqual(list(Path(tmp).iterdir()), [path])
                original = valid + b"\n" + obj
                path.write_bytes(original)
                self.check(["-i", "--from", "json", "--to", "toml", ".", str(path)], status=2)
                self.assertEqual(path.read_bytes(), original)
                self.assertEqual(list(Path(tmp).iterdir()), [path])

    def test_totoml_preserves_read_errors(self):
        for number in ("nth(1024; 1 | recurse(.*2))", "9223372036854775808"):
            self.check(["-nc", "{a: " + number + "} | totoml | try fromtoml catch -1"], b"", b"-1\n")

    def test_toml_padded_decimals(self):
        data = b'{"x":[00.5,+001.30,-000.2,001e-01,00e2],"y":-000.00}'
        toml = b'x = [0.5, +1.30, -0.2, 1e-01, 0e2]\ny = -0.00\n'
        expected = b'{"x":[0.5,1.3,-0.2,0.1,0.0],"y":-0.0}\n'
        self.check(["-c", "."], data, data + b"\n")
        self.check(["--to", "toml"], data, toml)
        self.check(["--from", "toml", "-c"], toml, expected)
        self.check(["-c", "totoml | fromtoml"], data, expected)

    def test_toml_closing_quotes(self):
        for quote in ('"', "'"):
            opening = "k=" + quote * 3 + "v"
            for args in (["--from", "toml", "-c", "."], ["-Rsc", "fromtoml"]):
                for run, ending in enumerate((quote + "x", quote * 2 + "x", "", quote, quote * 2), 1):
                    suffix = "x" + quote * 3 if run < 3 else ""
                    data = (opening + quote * run + suffix + "\n").encode()
                    expected = json.dumps({"k": "v" + ending}, separators=(",", ":"))
                    self.check(args, data, (expected + "\n").encode())
                self.check(args, ("k=" + quote + "v" + quote + "\n").encode(), b'{"k":"v"}\n')
                for run in range(2, 8):
                    self.check(args, ("k=" + quote + "v" + quote * run + "\n").encode(), status=5)

    def test_toml_excess_quotes_preserve_input(self):
        for quote in (b'"', b"'"):
            for run in (6, 7):
                source = b"k=" + quote * 3 + b"v" + quote * run + b"\n"
                for args, category in ((["--from", "toml", "."], "input"), (["-Rs", "fromtoml"], "evaluation")):
                    with self.subTest(source=source, args=args), tempfile.TemporaryDirectory() as tmp:
                        path = Path(tmp, "config.toml")
                        path.write_bytes(source)
                        path.chmod(0o640)
                        before = path.stat()
                        edit = ["-i", "--to", "toml", *args, path]
                        for command, data, file in [(args, source, "<stdin>"), (edit, b"", str(path))]:
                            p = subprocess.run([self.program, "--json-errors", *command],
                                               input=data, capture_output=True, timeout=5)
                            self.assertEqual((p.returncode, p.stdout), (5, b""))
                            expected = dict(kind="diagnostic", status=5, file=file, category=category,
                                            message="too many quotes closing a TOML string")
                            if category == "input":
                                expected["code"] = "invalid_input"
                            self.assertEqual(json.loads(p.stderr), expected)
                        self.assertEqual(path.read_bytes(), source)
                        self.assertEqual(path.stat().st_mode, before.st_mode)
                        self.assertEqual(path.stat().st_ino, before.st_ino)
                        self.assertEqual(list(Path(tmp).iterdir()), [path])

    def test_signed_json_tokens(self):
        self.check(["-c"], b"-012 -00 012 +012 -0.12 -0e1", b"-12\n0\n12\n12\n-0.12\n-0e1\n")
        self.check(["-cs", "."], b"-042", b"[-42]\n")
        self.check(["-c"], b'{"x":-01}', b'{"x":-1}\n')
        self.check(["-c"], b"[-01]", b"[-1]\n")
        self.check(["-nc", "[-01]"], expected=b"[-1]\n")
        self.check(["-nc", '"-042" | [fromjson, tonumber]'], expected=b"[-42,-42]\n")

    def test_padded_integers_across_i64_limits(self):
        for value in (-(2**63) - 1, -(2**63), 2**63 - 1, 2**63):
            for sign in (["-"] if value < 0 else ["", "+"]):
                data = f"{sign}00{abs(value)}".encode()
                with self.subTest(data=data):
                    self.check(["-c", "[., . == (. + 0)]"], data, f"[{value},true]\n".encode())
                    self.check(["-nc", "--argjson", "x", data, "$x"], expected=f"{value}\n".encode())

    def test_big_integer_and_infinity_keys(self):
        huge = str(10**309).encode()
        code = '. as $n | {($n):"big",(infinite):"inf"} | [length,.[$n],.[infinite]]'
        self.check(["-c", code], huge, b'[2,"big","inf"]\n')

    def test_nan_order(self):
        self.check(["-c", "sort"], b"[NaN,1,-Infinity,0,Infinity]",
                   b"[NaN,-Infinity,0,1,Infinity]\n")

    def test_nested_inputs(self):
        for n in (128, 129, 256, 511, 512):
            for opening, closing in [(b"[", b"]"), (b'{"a":', b"}")]:
                data = opening * n + b"1" + closing * n
                self.check(["-c", "."], data, data + b"\n")
                self.check(["-c", "length"], data, b"1\n")
            self.check(["-c", " | ".join(["."] * n)], b"42", b"42\n")
            self.check(["-nc", "+".join(["1"] * n)], expected=f"{n}\n".encode())
        self.check(["-c"], b"[" * 513 + b"1" + b"]" * 513, status=5)
        self.check(["-nc", "(" * 512 + "." + ")" * 512], status=3)

    def test_negative_epoch_fractions(self):
        self.check(["-c", "gmtime | mktime"], b"-1.25 -0.5 0 0.5", b"-1.25\n-0.5\n0\n0.5\n")
        self.check(["-c", "mktime"], b"[1969,11,31,23,59,59.9]", b"-0.1\n")

    def test_fractional_seconds_in_date_arrays(self):
        dates = b"[1970,0,1,0,0,1.2] [1970,0,1,0,0,2.97733] [1970,0,1,0,0,1.999999999]"
        self.check(["-c", '[mktime,strftime("%T%.f")]'], dates,
                   b'[1.2,"00:00:01.2"]\n[2.97733,"00:00:02.97733"]\n[1.999999,"00:00:01.999999999"]\n')

    def test_local_date_arrays_across_offset_changes(self):
        fmt = 'strflocaltime("%s %z %Z")'
        query = f'{fmt}, (localtime | {fmt}), (localtime[:6] | {fmt}), (gmtime | strftime("%s %z %Z"))'
        for zone, stamp, expected in [
            ("America/New_York", 1710057600, "-0400 EDT"),
            ("America/New_York", 1730619000, "-0500 EST"),
            ("Europe/Berlin", 1711845000, "+0100 CET"),
            ("Europe/Berlin", 1729985400, "+0200 CEST"),
            ("Australia/Lord_Howe", 1712412900, "+1100 +11"),
            ("Australia/Lord_Howe", 1728140400, "+1030 +1030"),
            ("America/New_York", 2530771200, "-0400 EDT"),  # recurring rules in 2050
            ("America/New_York", 2551332600, "-0500 EST"),
            ("Asia/Kolkata", 1710023400, "+0530 IST"),
        ]:
            with self.subTest(zone=zone, stamp=stamp):
                self.check(["-r", query], str(stamp).encode(),
                           (f"{stamp} {expected}\n" * 3 + f"{stamp} +0000 UTC\n").encode(), TZ=zone)

        # Keep the existing lookup for a missing hour and a repeated hour.
        self.check(["-r", fmt], b"[2024,2,10,2,30,0] [2024,10,3,1,30,0]",
                   b"1710055800 -0500 EST\n1730611800 -0400 EDT\n", TZ="America/New_York")

    def test_epoch_microseconds(self):
        # Keep exact microseconds while truncating finer timestamps toward zero.
        for sign, stamp in [(b"", b"1970-01-01T00:00:01.000001Z"),
                            (b"-", b"1969-12-31T23:59:58.999999Z")]:
            for seconds in (b"1.000001", b"1.0000019"):
                self.check(["-r", "todate"], sign + seconds, stamp + b"\n")

    def test_yaml_padded_decimals(self):
        data = b'{"x":[00.5,+001.30,-000.2,001e-01,00e2,-000.00]}'
        yaml = b"---\n{x: [0.5, +1.30, -0.2, 1e-01, 0e2, -0.00]}\n...\n"
        expected = b'{"x":[0.5,1.30,-0.2,1e-01,0e2,-0.00]}\n'
        self.check(["-c", "."], data, data + b"\n")
        self.check(["--to", "yaml", "-c"], data, yaml)
        self.check(["--from", "yaml", "-c"], yaml, expected)
        self.check(["-c", "toyaml | fromyaml"], data, expected)

    def test_yaml_empty_tags(self):
        self.check(["--from", "yaml", "-c"], b"[!!binary, !!str, !!binary YQ==]", b'[b"","",b"a"]\n')
        self.check(["-c", "map(tobytes) | toyaml | fromyaml"], b'[[],[0]]', b'[b"",b"\\x00"]\n')
        self.check(["--from", "yaml"], b"!!int", status=5)

    def test_yaml_string_tag_properties(self):
        readers = (["-c", "--from", "yaml", "."], ["-Rsc", "fromyaml"])
        valid = [
            (b'!<tag:yaml.org,2002:str> "!!int false"\n', b'"!!int false"\n'),
            (b'[!<tag:yaml.org,2002:str> "!!int false", 2]\n', b'["!!int false",2]\n'),
            (b'{a: !<tag:yaml.org,2002:str>\tfalse}\n', b'{"a":"false"}\n'),
            (b'!!str\t&r false\n', b'"false"\n'),
            (b'!\t&r text\n', b'"text"\n'),
            (b'! a\n\nb\n', b'"a\\nb"\n'),
            (b'!<tag:yaml.org,2002:int>\t&r 7\n', b'7\n'),
            (b'&r !!str\tfalse\n', b'"false"\n'),
            (b'!!str\n\na\n  |\n', b'"a |"\n'),
            (b'!<tag:yaml.org,2002:str>\t|-\n  s\n', b'"s"\n'),
            (b'a: !<tag:yaml.org,2002:str>\t&r "false"\nb: *r\n', b'{"a":"false","b":"false"}\n'),
            (b'[!!str &r false, *r]\n', b'["false","false"]\n'),
            (b'a: !!str &r a\n  |\nb: *r\n', b'{"a":"a |","b":"a |"}\n'),
            (b'- &r !!str a\n  b:c\n- *r\n', b'["a b:c","a b:c"]\n'),
            (b'a: !!str\t"@x"\n', b'{"a":"@x"}\n'),
            (b'- !!str\tx@y\n', b'["x@y"]\n'),
            (b'[!!str\t"@x", !!str\tx!y]\n', b'["@x","x!y"]\n'),
        ]
        invalid = [
            b"!<tag:yaml.org,2002:str> !!int false\n",
            b"[!<tag:yaml.org,2002:str> !!int false]\n",
            b"{a: !<tag:yaml.org,2002:str>\t@x}\n",
            b"[!<tag:yaml.org,2002:str false]\n",
            b"!!str\t!<tag:yaml.org,2002:str> false\n",
            b"!!str\t&r !!int false\n",
            b"!!str\t&r @x\n",
            b"!!str\t&r [1]\n",
            b"!!str\t&r &s false\n",
            b"&r !!str &s false\n",
            b"!!str\n\n a: c\nb\n",
            b"a: !!str &r a\n  b: c\n",
            b"- &r !!str a # end\n  b\n",
            b"a: !!str\t@x\n",
            b"- !!str\t@x\n",
            b"[!!str\t@x]\n",
            b"{a: !!str\t@x}\n",
        ]
        for tag in (b"!!str", b"!<tag:yaml.org,2002:str>"):
            valid.extend([
                (b" &r\n" + tag + b" x: 1\n", b'{"x":1}\n'),
                (b"a:\n " + tag + b"\nb: z\n", b'{"a":"","b":"z"}\n'),
                (b"- &r\n " + tag + b"\n- z\n", b'["","z"]\n'),
                (b"- &r\n " + tag + b"\n x\n- *r\n", b'["x","x"]\n'),
                (b"a: &r\n # gap\n " + tag + b"\n\nb: *r\n", b'{"a":"","b":""}\n'),
                (b"a: &r\n " + tag + b"\nb: z\n", b'{"a":"","b":"z"}\n'),
                (b"a: &r\n" + tag + b" b: z\n", b'{"a":null,"b":"z"}\n'),
                (b"a:\n b: &r\n " + tag + b' "c": z\n', b'{"a":{"b":null,"c":"z"}}\n'),
                (b"a:\n -\n  &r\n  " + tag + b"\n - *r\n", b'{"a":["",""]}\n'),
                (b"a:\n -\n  " + tag + b"\n  x\n - z\n", b'{"a":["x","z"]}\n'),
                (b"a:\n -\n  # note\n  " + tag + b"\t&r\n  x\n  y\n - *r\n", b'{"a":["x y","x y"]}\n'),
                (b"a:\n  b:\n   &r\t" + tag + b"\n   x\n  c: *r\n", b'{"a":{"b":"x","c":"x"}}\n'),
            ])
            invalid.extend([
                b"a:\n " + tag + b"\nx\n",
                b"- &r\n " + tag + b"\nx\n",
                b"a: &r\n" + tag + b"\nb: z\n",
                b"a:\n &r\n # gap\n" + tag + b" # note\n b: z\n",
                b"a:\n b: &r\n " + tag + b"\n c: z\n",
                b"a: &r " + tag + b"\n" + tag + b"\nb: z\n",
                b"a:\n - &r\n  " + tag + b"\n # gap\n x\n",
                b"a: " + tag + b" &r\n\tx\nb: *r\n",
                b"a:\n -\n  " + tag + b"\n \tx\n - z\n",
                b"a: &r\t" + tag + b"\n x\n\ty\nb: *r\n",
            ])
        invalid.extend([b"a: ! &r x # end\n y\nb: *r\n", b"a: &r\t! x # end\n y\nb: *r\n"])
        for props in (b"!!str &r", b"&r !!str", b"!<tag:yaml.org,2002:str>\t&r",
                      b"&r\t!<tag:yaml.org,2002:str>", b"!!str\n &r", b"&r\n !!str"):
            valid.extend([
                (props + b"\n\n  |-\n  foo\n", b'"foo"\n'),
                (b"a: " + props + b"\n a\n |\nb: *r\n", b'{"a":"a |","b":"a |"}\n'),
                (b"- " + props + b"\n\n  a\n  b:c\n- *r\n", b'["a b:c","a b:c"]\n'),
            ])
            invalid.extend([b"a: " + props + b"\n a # end\n c\nb: *r\n",
                            b"a: " + props + b"\n - item\nb: *r\n",
                            b"- " + props + b"\n  a\n  # end\n  c\n- *r\n"])
        for props in (b"!!str\t&r", b"&r\t!!str", b"!!str\n\n&r", b"&r\n!!str"):
            valid.extend([(props + b" a\n  |\n", b'"a |"\n'),
                          (props + b" a\n  b:c\n", b'"a b:c"\n')])
            invalid.extend([props + b" a\n  b: c\n", props + b" a # end\n  b\n"])
        with tempfile.TemporaryDirectory() as tmp:
            source, existing, new = (Path(tmp, name + ".yaml") for name in ("in", "out", "new"))
            for data, expected in valid:
                with self.subTest(data=data):
                    for args in readers:
                        self.check(args, data, expected)
                    source.write_bytes(data)
                    existing.write_bytes(b"keep\n")
                    for output in (existing, new):
                        self.check(["-o", output, "--to", "yaml", ".", source])
                        self.assertEqual(source.read_bytes(), data)
                        self.check(readers[0], output.read_bytes(), expected)
                    new.unlink()
                    self.check(["-i", "--to", "yaml", ".", source])
                    self.check(readers[0], source.read_bytes(), expected)
            for data in invalid:
                for args in readers:
                    with self.subTest(data=data, args=args):
                        self.check(args, data, status=5)
                for flags in (["-i"], ["-o", existing], ["-o", new]):
                    with self.subTest(data=data, flags=flags):
                        source.write_bytes(data)
                        existing.write_bytes(b"keep\n")
                        self.check([*flags, "--to", "yaml", ".", source], status=5)
                        self.assertEqual(source.read_bytes(), data)
                        self.assertEqual(existing.read_bytes(), b"keep\n")
                        self.assertEqual(set(Path(tmp).iterdir()), {source, existing})

    def test_yaml_numeric_prefixes_with_attached_hash(self):
        plain = b'+1#x: a\n+1#y: b\n'
        quoted = b'"+1#x": a\n"+1#y": b\n'
        expected = b'{"+1#x":"a","+1#y":"b"}\n'
        read = ["--from", "yaml", "-c", "."]
        for source in (plain, quoted, b'{+1#x: a, +1#y: b}'):
            with self.subTest(source=source):
                self.check(read, source, expected)
        self.check(["-c", "toyaml | fromyaml"], expected, expected)
        self.check(["-Rsc", "fromyaml"], plain, expected)
        for flags in ([], ["-c"]):
            with self.subTest(flags=flags):
                p = subprocess.run([self.program, "--from", "yaml", "--to", "yaml", *flags, "."],
                                   input=quoted, capture_output=True, timeout=10)
                self.assertEqual((p.returncode, p.stderr), (0, b""))
                self.check(read, p.stdout, expected)
        self.check(read, b'v: 12#ref\nw: 12 # note\n', b'{"v":"12#ref","w":12}\n')
        self.check(read, b'[12#ref, +1#x, -2.5#part, 3e2#ref, 1.e2#tag, "+1", +1, -2, 3e2]',
                   b'["12#ref","+1#x","-2.5#part","3e2#ref","1.e2#tag","+1",1,-2,3e2]\n')
        self.check(["-c", "."], b'12#ref', b'12\n')
        self.check(["--from", "toml", "-c", "."], b'n = 12#ref', b'{"n":12}\n')
        for source in (plain, quoted):
            with self.subTest(source=source), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "keys.yaml"
                path.write_bytes(source)
                self.check(["--from", "yaml", "--to", "yaml", "-i", ".", str(path)])
                self.check(read, path.read_bytes(), expected)
                self.assertEqual(list(Path(tmp).iterdir()), [path])

    def test_yaml_sign_after_radix_prefix(self):
        source = b"0x-1: first\n0o-1: second\n"
        expected = b'{"0x-1":"first","0o-1":"second"}\n'
        read = ["--from", "yaml", "-c", "."]
        self.check(read, source, expected)
        self.check(["-Rsc", "fromyaml"], source, expected)
        self.check(read, b"[0x+1, 0o+7, 0b-1, 0b+1, -0x-1, -0xA, +0o7, 0b11]",
                   b'["0x+1","0o+7","0b-1","0b+1","-0x-1",-10,7,3]\n')
        self.check(read, b"[+0xA, -0o7, +0b1, -0b1, +1, -1]", b"[10,-7,1,-1,1,-1]\n")
        self.check(read, b"[0x, 0xG, 0o8, 0b2, 0x8000000000000000]",
                   b'["0x","0xG","0o8","0b2","0x8000000000000000"]\n')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "keys.yaml"
            path.write_bytes(source)
            self.check(["--from", "yaml", "--to", "yaml", "-i", ".", str(path)])
            self.check(read, path.read_bytes(), expected)

    def test_toml_sign_after_radix_prefix(self):
        read = ["--from", "toml", "-c", "."]
        invalid = [b"0x", b"0xG", b"0o8", b"0b2", b"0x8000000000000000"]
        for prefix in (b"0x", b"0o", b"0b"):
            for sign in (b"+", b"-"):
                invalid.extend((prefix + sign + b"1", sign + prefix + b"1"))
        self.check(read, b"id = [0xA_B, 0o17, 0b11, +1, -1]", b'{"id":[171,15,3,1,-1]}\n')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            for token in invalid:
                with self.subTest(token=token):
                    source = b"id = " + token + b"\n"
                    self.check(read, source, status=5)
                    self.check(["-Rsc", "fromtoml"], source, status=5)
                    path.write_bytes(source)
                    self.check(["--from", "toml", "--to", "toml", "-i", ".", str(path)], status=5)
                    self.assertEqual(path.read_bytes(), source)

    def test_yaml_exponent_after_point(self):
        self.check(["--from", "yaml", "-c", "map(. + 0)"], b"[1.e2, -2.E+3, !!float +3.e-1]",
                   b"[100.0,-2000.0,0.3]\n")
        self.check(["--from", "yaml", "-c"], b'[1.e, .e2, 01.e2, 1.e+, 1.e2#x, "1.e2"]',
                   b'["1.e",".e2","01.e2","1.e+","1.e2#x","1.e2"]\n')
        self.check(["--from", "toml"], b"x = 1.e2", status=5)

    def test_strptime_modified_percent(self):
        for pattern in ("%0F", "%_F", "%1F", "%F %0"):
            self.check(["-c", f'strptime("{pattern}")'], b'"2024-02-29"', status=5)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "date.json")
            original = b'"2024-02-29 %Y-12-31"\n'
            path.write_bytes(original)
            self.check(["-ic", 'strptime("%F %0%F") | strftime("%F")', path], status=5)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(list(Path(tmp).iterdir()), [path])

    def test_strptime_escaped_composite_rejects_mismatched_suffix(self):
        self.check(["-c", 'strptime("%F %%F")'], b'"2024-02-29 %Y-12-31"', status=5)

    def test_yaml_string_types(self):
        for source, yaml in [
            (b'["+1",".5","-.5","+.5"]', b'["+1", ".5", "-.5", "+.5"]'),
            (b'["+2e-3","+.INF","+0x10"]', b'["+2e-3", "+.INF", "+0x10"]'),
            (b'{"+1":"a",".5":"b"}', b'{"+1": a, ".5": b}'),
            (b'{"a ":1,"a":2}', b'{"a ": 1, a: 2}'),
            (br'["amy ","amy\t","-.inf"]', br'["amy ", "amy\t", "-.inf"]'),
            (b'[".config","+tag","-path","+1h",".5s"]', b'[.config, +tag, -path, +1h, .5s]'),
        ]:
            with self.subTest(source=source):
                self.check(["--to", "yaml", "-c"], source, b"---\n" + yaml + b"\n...\n")
                self.check(["-c", "toyaml | fromyaml"], source, source + b"\n")
        self.check(["--to", "yaml"], b'{"x":"+1","y":".5"}', b'---\nx: "+1"\ny: ".5"\n...\n')
        source = br'{"a ":1,"a":2,"a\t":3,"+1":"amy ",".5":"+.5"}'
        yaml = b'---\n"a ": 1\na: 2\n"a\\t": 3\n"+1": "amy "\n".5": "+.5"\n...\n'
        self.check(["--to", "yaml"], source, yaml)
        self.check(["--from", "yaml", "-c"], yaml, source + b"\n")

    def test_yaml_tabs_in_strings(self):
        data = b'{"a\\tb":"x\\ty","a b":"space","nested":["m\\tn"]}'
        block = b'---\n"a\\tb": "x\\ty"\na b: space\nnested:\n  - "m\\tn"\n...\n'
        compact = b'{"a\\tb": "x\\ty", a b: space, nested: ["m\\tn"]}'
        flow = b"---\n" + compact + b"\n...\n"

        self.check(["-c", "."], data, data + b"\n")
        self.check(["--to", "yaml", "."], data, block)
        self.check(["-c", "--to", "yaml", "."], data, flow)
        self.check(["-j", "toyaml"], data, compact)
        self.check(["-c", "toyaml | fromyaml"], data, data + b"\n")
        for doc in (block, flow):
            self.assertNotIn(b"\t", doc)
            self.check(["-c", "--from", "yaml", "."], doc, data + b"\n")

        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp, "source.json")
            output = Path(tmp, "output.yaml")
            source.write_bytes(data + b"\n")
            self.check(["--from", "json", "--to", "yaml", "-o", output, ".", source])
            self.assertEqual(output.read_bytes(), block)
            self.check(["--from", "json", "--to", "yaml", "-i", ".", source])
            self.assertEqual(source.read_bytes(), block)
            self.assertEqual(sorted(Path(tmp).iterdir()), [output, source])

    def test_yaml_quotes_legacy_merge_and_value_scalars(self):
        data = b'{"<<":{"n":1},"=":"=","merge":"<<x","equal":"a=b"}'
        block = b'---\n"<<":\n  n: 1\n"=": "="\nmerge: <<x\nequal: a=b\n...\n'
        self.check(["--to", "yaml", "."], data, block)
        self.check(["-c", "--to", "yaml", "."], data,
                   b'---\n{"<<": {n: 1}, "=": "=", merge: <<x, equal: a=b}\n...\n')
        self.check(["-c", "toyaml | fromyaml"], data, data + b"\n")
        self.check(["-j", "toyaml"], b'["<<","=","<<x","a=b"]',
                   b'["<<", "=", <<x, a=b]')

    def test_yaml_root_punctuation(self):
        # A root string stays outside flow collections even with -c or toyaml.
        for text in (b"Sure?", b"?x", b":x", b"a?b"):
            data = b'"' + text + b'"'
            doc = b"---\n" + text + b"\n...\n"
            with self.subTest(text=text):
                self.check(["-j", "--to", "yaml", "."], data, text + b"\n")
                self.check(["-c", "--to", "yaml", "."], data, doc)
                self.check(["-j", "toyaml"], data, text)
                self.check(["-c", "--from", "yaml", "."], doc, data + b"\n")

    def test_yaml_flow_colons(self):
        data = b'{"a:b":"https://example.test/a","v":["x:y"]}'
        block = b"---\na:b: https://example.test/a\nv:\n  - x:y\n...\n"
        compact = b'{"a:b": "https://example.test/a", v: ["x:y"]}'
        flow = b"---\n" + compact + b"\n...\n"
        self.check(["--to", "yaml", "."], data, block)
        for opts in (["-c"], ["--indent", "0"]):
            self.check(["--to", "yaml", *opts, "."], data, flow)
        self.check(["-j", "toyaml"], data, compact)
        for doc in (block, flow):
            self.check(["-c", "--from", "yaml", "."], doc, data + b"\n")

    def test_yaml_colons_in_mixed_keys(self):
        data = b"1: one\na:b: a:b\n? [q:r, s:t]\n: x:y\n"
        block = b'---\n1: one\na:b: a:b\n["q:r", "s:t"]: x:y\n...\n'
        flow = b'---\n{1: one, "a:b": "a:b", ["q:r", "s:t"]: "x:y"}\n...\n'
        args = ["--from", "yaml", "--to", "yaml", "."]
        self.check(args, data, block)
        self.check(["-c", *args], data, flow)
        self.check(args, flow, block)

    def test_yaml_question_marks_in_strings(self):
        data = (b'{"?x":1,"x":2,"reverse":{"x":2,"?x":1},"a?b":"middle",'
                b'"leading":":x","internal":"a:b",'
                b'"url":"https://example.test/path?q=1","nested":["a?","a ? b"]}')
        block = (b'---\n"?x": 1\nx: 2\nreverse:\n  x: 2\n  "?x": 1\n'
                 b'"a?b": middle\nleading: ":x"\ninternal: a:b\n'
                 b'url: "https://example.test/path?q=1"\nnested:\n'
                 b'  - "a?"\n  - "a ? b"\n...\n')
        compact = (b'{"?x": 1, x: 2, reverse: {x: 2, "?x": 1}, "a?b": middle, '
                   b'leading: ":x", internal: "a:b", '
                   b'url: "https://example.test/path?q=1", nested: ["a?", "a ? b"]}')
        flow = b"---\n" + compact + b"\n...\n"

        self.check(["-c", "."], data, data + b"\n")
        self.check(["--to", "yaml", "."], data, block)
        self.check(["-c", "--to", "yaml", "."], data, flow)
        self.check(["-j", "toyaml"], data, compact)
        self.check(["-c", "toyaml | fromyaml"], data, data + b"\n")
        for doc in (block, flow):
            self.check(["-c", "--from", "yaml", "."], doc, data + b"\n")

        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp, "source.json")
            output = Path(tmp, "output.yaml")
            source.write_bytes(data + b"\n")
            self.check(["--from", "json", "--to", "yaml", "-o", output, ".", source])
            self.assertEqual(output.read_bytes(), block)
            self.check(["--from", "json", "--to", "yaml", "-i", ".", source])
            self.assertEqual(source.read_bytes(), block)
            self.assertEqual(sorted(Path(tmp).iterdir()), [output, source])

    def test_yaml_stream_reads_only_to_the_document_boundary(self):
        bom = b"\xef\xbb\xbf"
        ends = (b"...\n", b"... # end\r", b"---\n", b"--- ", bom + b"---\t")
        cases = [(b"---\nid: 7\n" + end, b'{"id":7}\n') for end in ends]
        for prefix in (b"", bom):
            head = b"7\n" + prefix + b"---"
            self.check(["--from", "yaml-stream", "--json-errors", "-ce", "."],
                       head, b"7\nnull\n", 1, quiet=True)
            cases.extend((head + sep, b"7\n") for sep in (b" ", b"\t", b"\r", b"\n"))
            cases.append((head + b"x\n--- ", b'"7 ' + prefix + b'---x"\n'))
        for data, first in cases:
            for args in (["--unbuffered", "-c", "."], ["-nc", "first(inputs)"]):
                with self.subTest(data=data, args=args), subprocess.Popen(
                    [self.program, "--from", "yaml-stream", *args],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                ) as p:
                    try:
                        p.stdin.write(data)
                        p.stdin.flush()
                        if "--unbuffered" in args:
                            self.assertTrue(select.select([p.stdout], [], [], 5)[0])
                            self.assertEqual(os.read(p.stdout.fileno(), 4096), first)
                            self.assertIsNone(p.poll())
                            out, err = p.communicate(b"8\n...\n", timeout=5)
                            self.assertEqual((p.returncode, out, err), (0, b"8\n", b""))
                        else:
                            self.assertEqual(p.wait(timeout=5), 0)
                            self.assertEqual((p.stdout.read(), p.stderr.read()), (first, b""))
                    finally:
                        if p.poll() is None:
                            p.kill()

    def test_yaml_stream_uses_the_yaml_grammar_and_per_file_slurp(self):
        for eol in (b"\n", b"\r\n", b"\r"):
            src = eol.join([b"\xef\xbb\xbf%YAML 1.2", b"# header", b"---", b"x: |-",
                            b"  ---", b"  ...", b"... # end", b"---", b"--- 3"])
            for fmt in ("yaml", "yaml-stream"):
                self.check(["--from", fmt, "-c", "."], src, b'{"x":"---\\n..."}\nnull\n3\n')
                self.check(["--from", fmt, "-c", "."], b"---x\n...x\n", b'"---x ...x"\n')
                self.check(["--from", fmt, "-c", "."], b"7\n... extra\n", status=5)
        with tempfile.TemporaryDirectory() as tmp:
            one, two = Path(tmp, "one.yaml"), Path(tmp, "two.yml")
            one.write_bytes(b"--- 1\n--- 2")
            two.write_bytes(b"--- 3\n...\n")
            self.check(["--from", "yaml-stream", "-cs", ".", one, two], expected=b"[1,2]\n[3]\n")
            self.check(["--from", "yaml-stream", "-nc", "first(inputs)", one, two], expected=b"1\n3\n")
            self.check(["--from", "yaml-stream", "--to", "yaml", "-i", ". + 1", one])
            self.assertEqual(one.read_bytes(), b"---\n2\n...\n---\n3\n...\n")

    def test_base64_padding_and_error_order(self):
        self.check(["-c", 'format("base64d")'], b'"QQ==" "QUI=" "QUJD"', b'"A"\n"AB"\n"ABC"\n')
        for encoded, error in [
            ("QQ==A", "length"), ("QQ==!!!!", "padding"), ("!A=A", "padding"),
            ("Q!==", "character"), ("QR==", "padding"), ("QUJDQUJ=", "padding"),
        ]:
            self.check(["-c", 'try format("base64d") catch .'], json.dumps(encoded).encode(),
                       f'"invalid base64 {error}"\n'.encode())

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "saved"
            dest.write_bytes(b"previous\n")
            for decode in ("@base64d", "decode_base64", 'format("base64d")', "fromyaml"):
                data = b'"!!binary QUJDQR=="' if decode == "fromyaml" else b'"QUJDQR=="'
                self.check(["-c", "-o", dest, decode], data, status=5)
                self.assertEqual(dest.read_bytes(), b"previous\n")

    def test_yaml_stream_late_failure_keeps_stdout_and_preserves_the_file(self):
        for tail, status in [(b"*old", 5), (b"[", 5), (b"\xff", 2)]:
            data = b"--- &old 7\n--- " + tail
            args = ["--from", "yaml-stream"]
            self.check([*args, "-nc", "first(inputs)"], data, b"7\n")
            self.check([*args, "-c", "."], data, b"7\n", status)
            self.check([*args, "-cs", "."], data, status=status)
            run = subprocess.run([self.program, *args, "--json-errors", "-nc", "inputs"],
                                 input=data, capture_output=True, timeout=5)
            self.assertEqual((run.returncode, run.stdout), (status, b"7\n"))
            error = json.loads(run.stderr)
            self.assertEqual((error["file"], error["status"], error["category"]),
                             ("<stdin>", status, "io" if status == 2 else "input"))
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp, "records.yaml")
                path.write_bytes(data)
                saved = path.stat()
                self.check([*args, "-i", "--to", "yaml", ". + 1", path], status=status)
                self.assertEqual(path.read_bytes(), data)
                self.assertEqual(path.stat().st_ino, saved.st_ino)
                self.assertEqual(list(path.parent.iterdir()), [path])
                if status == 2:
                    self.check(["-c", ".", path], status=2)
                    self.check(["--from", "yaml", "-nc", "first(inputs)"], data, status=2)
                dest = Path(tmp, "out.yaml")
                dest.write_bytes(b"keep\n")
                before = dest.stat()
                self.check([*args, "--to", "yaml", "-o", dest, ". + 1", path], status=status)
                self.assertEqual(dest.read_bytes(), b"keep\n")
                self.assertEqual(dest.stat().st_ino, before.st_ino)
                self.assertEqual(set(path.parent.iterdir()), {path, dest})

    def test_yaml_stream_preflight_and_input_only_format(self):
        for mode in ("--check", "--explain"):
            with subprocess.Popen([self.program, "--from", "yaml-stream", mode, "."],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
                try:
                    self.assertEqual(p.wait(timeout=5), 0)
                    self.assertEqual(p.stderr.read(), b"")
                    if mode == "--check":
                        self.assertEqual(p.stdout.read(), b"")
                    else:
                        plan = json.load(p.stdout)
                        self.assertEqual((plan["format"], plan["plan"]), ("yaml-stream", "records"))
                        self.assertIs(plan["streaming"], True)
                        self.assertNotIn("max_row_bytes", plan)
                finally:
                    if p.poll() is None:
                        p.kill()
        for invalid in (["--to", "yaml-stream"], ["--from", "yaml-stream", "--seq"],
                        ["--from", "yaml-stream", "--stream"]):
            self.check([*invalid, "--check", "."], status=2)

    def test_yaml_document_errors_follow_completed_documents(self):
        for bad in (b"*previous", b"[", b'"unterminated'):
            stream = b"--- &previous 1\n--- " + bad
            self.check(["-nc", "--from", "yaml", "first(inputs)"], stream, b"1\n")
            self.check(["-c", "--from", "yaml"], stream, b"1\n", status=5)
            self.check(["-sc", "--from", "yaml"], stream, status=5)

    def test_yaml_explicit_keys_count_serialized_characters(self):
        for key, quoted, explicit in [
            ("中" * 1024, False, False), ("中" * 1025, False, True),
            ("!" * 1022, True, False), ("!" * 1023, True, True),
        ]:
            encoded = ('"' + key + '"') if quoted else key
            field = "? " + encoded + "\n  : 7" if explicit else encoded + ": 7"
            doc = ("---\nmeta:\n  " + field + "\n...\n").encode()
            data = ('{"meta":{"' + key + '":7}}\n').encode()
            self.check(["--to", "yaml"], data, doc)
            self.check(["-c", "--from", "yaml"], doc, data)
            self.check(["-c", "toyaml | fromyaml"], data, data)

    def test_yaml_bom_is_data_in_strings(self):
        read = ["-cs", "--from", "yaml", "."]
        self.check(read, b"\xef\xbb\xbf---\nx: 1\n", b'[{"x":1}]\n')
        for text in ("\ufeff", "\ufeffstart", "\ufeff\ufeffstart", "in\ufeffside",
                     "\ufeff--- x", "\ufeff... x"):
            scalar = json.dumps(text, ensure_ascii=False).encode()
            quoted = json.dumps(text).encode()
            mapping = b'{' + scalar + b':' + scalar + b',"x":2}'
            with self.subTest(text=text):
                for data in (scalar, mapping):
                    self.check(["-c", "toyaml | fromyaml"], data, data + b"\n")
                    for flags in ([], ["-c"]):
                        p = subprocess.run([self.program, *flags, "--to", "yaml", "."],
                                           input=data, capture_output=True, timeout=10)
                        self.assertEqual((p.returncode, p.stderr), (0, b""))
                        self.check(read, p.stdout, b"[" + data + b"]\n")

                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp, "keys.yaml")
                    path.write_bytes(quoted + b": " + quoted + b"\nx: 2\n")
                    self.check(["-i", "--to", "yaml", ".", path])
                    self.check(read, path.read_bytes(), b"[" + mapping + b"]\n")
                    self.assertEqual(list(Path(tmp).iterdir()), [path])

    def test_yaml_nonprintable_scalars(self):
        codes = [*range(0x80, 0x85), *range(0x86, 0xa0), 0xfffe, 0xffff]
        excluded = "".join(map(chr, codes))
        plain = "茶" + excluded + "x"
        quoted = '# "quoted" \\ ' + excluded + "\n"
        value = {plain: [{quoted: plain}, quoted], "control": ["a\u0085b", "中文🙂", "\ufeffx"]}
        data = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()

        def check_document(doc):
            for code in codes:
                self.assertNotIn(chr(code).encode(), doc)
                self.assertEqual(doc.count(f"\\u{code:04x}".encode()), 4)
            self.assertIn(br'"a\u0085b"', doc)
            for text in ("中文🙂", "茶"):
                self.assertIn(text.encode(), doc)
            self.check(["-c", "--from", "yaml", "."], doc, data + b"\n")

        self.check(["-c", "."], data, data + b"\n")
        self.check(["-c", "toyaml | fromyaml"], data, data + b"\n")
        for args in (["--to", "yaml", "."], ["-c", "--to", "yaml", "."], ["-j", "toyaml"]):
            with self.subTest(args=args):
                p = subprocess.run([self.program, *args], input=data, capture_output=True, timeout=10)
                self.assertEqual((p.returncode, p.stderr), (0, b""))
                check_document(p.stdout)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "values.yaml"
            escaped = "".join(f"\\u{code:04x}" for code in codes).encode()
            path.write_bytes(data.replace(excluded.encode(), escaped) + b"\n")
            self.check(["-i", "--from", "yaml", "--to", "yaml", ".", path])
            check_document(path.read_bytes())
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_yaml_reader_breaks(self):
        for ch in "\u0085\u2028\u2029":
            text = "a" + ch + "b"
            quoted = '# "' + ch + "\\"
            scalar, key = json.dumps(text), json.dumps(quoted)
            value = {"meta": {text: 1, "a b": 2, quoted: text}}
            fields = [scalar + ": 1", "a b: 2", key + ": " + scalar]
            block = "meta:\n  " + "\n  ".join(fields)
            flow = "{meta: {" + ", ".join(fields) + "}}"
            for item, expanded, compact in ((text, scalar, scalar), (value, block, flow)):
                data = json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode()
                self.check(["-c", "."], data, data + b"\n")
                self.check(["-c", "toyaml | fromyaml"], data, data + b"\n")
                self.check(["-j", "toyaml"], data, compact.encode())
                for flags, body in (([], expanded), (["-c"], compact)):
                    with self.subTest(code=ord(ch), flags=flags, scalar=item == text):
                        doc = ("---\n" + body + "\n...\n").encode()
                        self.check([*flags, "--to", "yaml", "."], data, doc)
                        self.check(["-c", "--from", "yaml", "."], doc, data + b"\n")
                        with tempfile.TemporaryDirectory() as tmp:
                            path = Path(tmp, "breaks.yaml")
                            path.write_text(json.dumps(item) + "\n")
                            self.check([*flags, "-i", "--to", "yaml", ".", path])
                            self.assertEqual(path.read_bytes(), doc)
                            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_yaml_escaped_key_length(self):
        # Two quotes and a six-character escape count toward the 1024 limit.
        # Some block readers count the supplementary character as two units.
        for prefix, block_explicit, flow_explicit in [
            ("中" * 1016, False, False), ("中" * 1017, True, True),
            ("x" * 1014 + "🙂", False, False), ("x" * 1015 + "🙂", True, False),
            ("x" * 1016 + "🙂", True, True), ("🙂" * 509, True, False),
        ]:
            key = prefix + "\u2028"
            encoded = '"' + prefix + r'\u2028"'
            for nested in (False, True):
                item = {"meta": {key: 7}} if nested else {key: 7}
                data = json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode()
                block = "? " + encoded + "\n: 7" if block_explicit else encoded + ": 7"
                flow = "{" + ("? " if flow_explicit else "") + encoded + ": 7}"
                if nested:
                    block = "meta:\n  " + block.replace("\n", "\n  ")
                    flow = "{meta: " + flow + "}"
                self.check(["-j", "toyaml"], data, flow.encode())
                for flags, body in (([], block), (["-c"], flow)):
                    doc = ("---\n" + body + "\n...\n").encode()
                    self.check([*flags, "--to", "yaml", "."], data, doc)
                    self.check(["-c", "--from", "yaml", "."], doc, data + b"\n")

    def test_yaml_marker_prefixes(self):
        for marker in (b"---", b"..."):
            for space in (b" ", br"\t"):
                source = b'"' + marker + space + b'x"'
                yaml = b"---\n" + source + b"\n...\n"
                self.check(["--to", "yaml"], source, yaml)
                self.check(["--from", "yaml", "-c"], yaml, source + b"\n")
            self.check(["-r", "toyaml"], b'"' + marker + b'x"', marker + b"x\n")

    def test_yaml_colons_in_plain_keys(self):
        source = b'{"a:b":1,"a:c":2}'
        for data in (b'a:b: 1\na:c: 2\n', b'{a:b: 1, a:c: 2}', b'{"a:b":1,"a:c":2}'):
            self.check(["--from", "yaml", "-c"], data, source + b"\n")
        self.check(["--from", "yaml", "-c"], b"{a:b, c:d}", b'{"a:b":null,"c:d":null}\n')
        self.check(["--from", "yaml", "-c"], b'http://host:80: up\n', b'{"http://host:80":"up"}\n')
        self.check(["--from", "yaml", "-c"], b'{a:[1,2],b:{k: 3}}', b'{"a":[1,2],"b":{"k":3}}\n')

    def test_yaml_nested_flow_pair(self):
        # A comma in the braced value belongs to that value, even when
        # the surrounding sequence entry omits its own braces.
        data = b"[a: &v {x: 1, y: 2}, b: *v]"
        expected = b'[{"a":{"x":1,"y":2}},{"b":{"x":1,"y":2}}]\n'
        self.check(["--from", "yaml", "-c"], data, expected)
        self.check(["-Rsc", "fromyaml"], data, expected)

    def test_yaml_plain_root_continuations(self):
        readers = (["-c", "--from", "yaml", "."], ["-Rsc", "fromyaml"])
        valid = [
            (b"a\n  |\n", b'"a |"\n'),
            (b"a\n  [x\n", b'"a [x"\n'),
            (b"a\n  {x", b'"a {x"\n'),
            (b'a\n  "open # end\n', b'"a \\"open"\n'),
            (b"a\n  'open", b'"a \'open"\n'),
            (b"  a\n>-\n  b\n", b'"a >- b"\n'),
            (b"a\n  b#c\n  b:c # end\n", b'"a b#c b:c"\n'),
            (b"a\r\n  \r\n  b\r\n\r\n\r\n  c", b'"a\\nb\\n\\nc"\n'),
            (b"  ...\nfoo\n", b'"... foo"\n'),
            (b"  ---\n  |\n", b'"--- |"\n'),
            (b"a\n  [x\t# end\n", b'"a [x"\n'),
            (b"--- a\n  ...\n  --- more # end\n...\n", b'"a ... --- more"\n'),
            (b"# lead\n  a\n  -   b\n  ? c\n", b'"a -   b ? c"\n'),
            (b"!!str a\n  |2-\n", b'"a |2-"\n'),
            (b"!!str\na\n  |\n", b'"a |"\n'),
            (b"--- !!str # tag\n# before\na\n  [x", b'"a [x"\n'),
            (b"---\r\n!!str\r\n\r\n  true\r\n  >\r\n", b'"true >"\n'),
            (b"!!str\n# before\n  123\n\n  'next # end\n", b'"123\\n\'next"\n'),
            (b"!!str\n\n  false\n", b'"false"\n'),
            (b'%YAML 1.2\n--- !!str\n"@x"\n', b'"@x"\n'),
            (b'!!str\n\n# before\n"@x"\n', b'"@x"\n'),
            (b'  !\r\n\r\n"%x"\r\n', b'"%x"\n'),
            (b"!<tag:yaml.org,2002:str>\n\n  ',x'\n", b'",x"\n'),
            (b"!!str\n?x\n  @x\n  %x\n", b'"?x @x %x"\n'),
            (b"!!str\n-x\n  ,x\n  ]x\n  }x\n", b'"-x ,x ]x }x"\n'),
            (b"!!str\n:x\n  `x\n", b'":x `x"\n'),
            (b"!!str\nx@,]}`%\n", b'"x@,]}`%"\n'),
            (b'%YAML 1.2\n---\n"@x"\n', b'"@x"\n'),
            (b"?x\n  @x\n  %x\n", b'"?x @x %x"\n'),
            (b"-x\n  ,x\n  ]x\n  }x\n", b'"-x ,x ]x }x"\n'),
            (b":x\n  `x\n", b'":x `x"\n'),
            (b"---\n# lead\na\n  >\n", b'"a >"\n'),
            (b" a\nb\n...\n", b'"a b"\n'),
            (b"a\n  [x\n... # x\n", b'"a [x"\n'),
            (b"a\n...x\n", b'"a ...x"\n'),
            (b"  !<tag:yaml.org,2002:str>\nfalse\n", b'"false"\n'),
            (b"  !!str\nfalse\n", b'"false"\n'),
            (b'  !<tag:yaml.org,2002:str>\n"false"\n', b'"false"\n'),
            (b"!<tag:yaml.org,2002:str> 42\n", b'"42"\n'),
        ]
        invalid = [
            (b"a\n  b: c\n", b"unexpected YAML mapping"),
            (b"a\n  [b:\tc\n", b"unexpected YAML mapping"),
            (b"a\r\n  'b:  \r\n", b"unexpected YAML mapping"),
            (b"a\n  b:", b"unexpected YAML mapping"),
            (b"a\n  b # c\nd\n", b"unexpected YAML content after comment"),
            (b"--- a # end\n\n  [x", b"unexpected YAML content after comment"),
            (b"a\n  # end\n  d\n", b"unexpected YAML content after comment"),
            (b"!!str\na\n  b: c\n", b"unexpected YAML mapping"),
            (b"!!str\na\n  b # c\nd\n", b"unexpected YAML content after comment"),
            (b"--- !!str\n# before\na\n  b:\tc", b"unexpected YAML mapping"),
            (b"---\n!!str # tag\n# before\na # end\n  [x\n", b"unexpected YAML content after comment"),
            (b"  !!int\n%YAML 1.2\n3\n", b"invalid YAML plain scalar start"),
            (b"--- !!str # tag\r\n# before\r\n%YAML 1.2\r\nx", b"invalid YAML plain scalar start"),
            (b"!!str @x\n  y\n", b"invalid YAML plain scalar start"),
            (b"!!str @x", b"invalid YAML plain scalar start"),
            (b"---\n%x\na", b"invalid YAML plain scalar start"),
            (b"%YAML 1.2\na\nb", b"expected YAML document marker after directive"),
            (b" a\nb\n... x\n", b"unexpected content after YAML document end"),
            (b"a\n  [x\n... x\n", b"unexpected content after YAML document end"),
            (b"one\r\n...\t bad # comment\r\n", b"unexpected content after YAML document end"),
            (b"[1]\n...  x", b"unexpected content after YAML document end"),
        ]
        for start in (b"@", b"`", b",", b"]", b"}", b"%"):
            for prefix, end in [(b"  ", b"\n"), (b"# lead\r\n  ", b"\r\n"), (b"--- ", b"\n")]:
                invalid.append((prefix + start + b"x" + end + b"a", b"invalid YAML plain scalar start"))
        for tag in (b"!!str", b"!", b"!<tag:yaml.org,2002:str>"):
            for start in (b"@", b"`", b",", b"]", b"}", b"  %"):
                invalid.append((tag + b"\n\n" + start + b"x\n", b"invalid YAML plain scalar start"))
        for args in readers:
            for data, expected in valid + [
                (b'"a\n  b"\n', b'"a b"\n'),
                (b"[a,\n  {b: c}]\n", b'["a",{"b":"c"}]\n'),
                (b"|\n  a\n  b\n", b'"a\\nb\\n"\n'),
                (b">-\n  a\n  b\n", b'"a b"\n'),
                (b"key:\n  - a\n  - b\n", b'{"key":["a","b"]}\n'),
                (b"&root\n[1, 2]\n", b"[1,2]\n"),
                (b"---\r\n &r # name\r\n\r\n   --- # end\r\n", b'"---"\n'),
                (b"\r\n# lead\r\nkey:\r\n  - a\r\n", b'{"key":["a"]}\n'),
                (b"---\r\n|-\r\n  a\r\n  b\r\n", b'"a\\nb"\n'),
                (b"!!seq\n  [a, b]\n", b'["a","b"]\n'),
                (b"!!map\n  {a: 1}\n", b'{"a":1}\n'),
                (b'!!str\n  "a # b"\n', b'"a # b"\n'),
                (b"!!str\n  |-\n    a\n    b\n", b'"a\\nb"\n'),
                (b"!!str\n  >-\n    a\n    b\n", b'"a b"\n'),
                (b"!!str\n...\n", b'""\n'),
                (b"a\n  b # end\n---\nc\n  d\n...\n", b'"a b"\n"c d"\n'),
            ]:
                with self.subTest(data=data, args=args):
                    self.check(args, data, expected)
            for data, error in invalid:
                with self.subTest(data=data, args=args):
                    p = subprocess.run([self.program, *args], input=data, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (5, b"", b"Error: " + error + b"\n"))

        with tempfile.TemporaryDirectory() as tmp:
            source, output, new = (Path(tmp, name + ".yaml") for name in ("in", "out", "new"))
            for data, expected in valid:
                for flags, target in [(["-i"], source), (["-o", output], output)]:
                    with self.subTest(data=data, flags=flags):
                        source.write_bytes(data)
                        output.write_bytes(b"keep\n")
                        self.check([*flags, "--to", "yaml", ".", source])
                        self.check(readers[0], target.read_bytes(), expected)
                        if target == output:
                            self.assertEqual(source.read_bytes(), data)
                        self.assertEqual(set(Path(tmp).iterdir()), {source, output})
            for data, _ in invalid:
                for flags in (["-i"], ["-o", output], ["-o", new]):
                    with self.subTest(data=data, flags=flags):
                        source.write_bytes(data)
                        output.write_bytes(b"keep\n")
                        self.check([*flags, "--to", "yaml", ".", source], status=5)
                        self.assertEqual(source.read_bytes(), data)
                        self.assertEqual(output.read_bytes(), b"keep\n")
                        self.assertEqual(set(Path(tmp).iterdir()), {source, output})

    def test_yaml_quotes_in_plain_strings(self):
        for data, expected in [
            (b"[a 'b, 1]", b"""["a 'b",1]"""),
            (b'[=", 1]', br'["=\"",1]'),
            (b"['it''s, ok', 1]", b"""["it's, ok",1]"""),
            (b'[&a "x,y", *a]', b'["x,y","x,y"]'),
            (b'[!!str "a,b", 1]', b'["a,b",1]'),
            (b"[&a 'a # b', *a]", b'["a # b","a # b"]'),
        ]:
            with self.subTest(data=data):
                self.check(["--from", "yaml", "-c"], data, expected + b"\n")

    def test_xml_output_names(self):
        for name in ("_key1", "p:x", "雪\u0301·7", "a-._9", "\u00c0\u00d6", "\u037d\u037f",
                     "\u200c\u200d", "\u3001\ud7ff", "\U00010000\U000effff"):
            with self.subTest(name=name):
                node = {"t": name, "a": {name: "v"}}
                data = json.dumps(node).encode()
                expected = f'<{name} {name}="v"/>\n'.encode()
                self.check(["--to", "xml", "."], data, expected)
                self.check(["-r", "toxml"], data, expected)
                self.check(["-c", "--from", "xml", "."], expected,
                           (json.dumps(node, ensure_ascii=False, separators=(",", ":")) + "\n").encode())

        for name in ("", "7day", ".a", "-a", "\u0301x", "order id", "a\tb", "x\n", "x>", "x/", "x=",
                     "x<", 'a"', "a\u00d7", "a\u037e", "a\u200b", "a\ufdd0", "a\ufffe", "a\U000f0000"):
            for kind, node in [
                ("element", {"t": name}),
                ("attribute", {"t": "r", "a": {name: "v"}}),
                ("processing instruction", {"pi": {"target": name}}),
                ("DOCTYPE", {"doctype": {"name": name}}),
            ]:
                with self.subTest(name=name, kind=kind):
                    data = json.dumps(node).encode()
                    message = f"invalid XML {kind} name"
                    self.check(["-r", "try toxml catch ."], data, (message + "\n").encode())
                    for args, status, category in [(["--to", "xml", "."], 2, "io"), (["toxml"], 5, "evaluation")]:
                        self.check(args, data, status=status)
                        p = subprocess.run([self.program, "--json-errors", *args], input=data,
                                           capture_output=True, timeout=10)
                        self.assertEqual((p.returncode, p.stdout), (status, b""))
                        event = json.loads(p.stderr)
                        self.assertEqual((event["status"], event["category"], event["message"]),
                                         (status, category, message))

    def test_nested_xml_name_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, old, new = (Path(tmp, name + ".xml") for name in ("in", "out", "new"))
            original = b"<r><s/></r>\n"
            pi = b"<r><s/><?ping ok?></r>\n"
            doctype = b"<!DOCTYPE r><r/>\n"
            for data, query in [
                (original, '.c[0].t = "7day"'),
                (original, '.c[0].a = {"order id":"42"}'),
                (pi, '.c[1].pi.target = "sync now"'),
                (pi, '.c[1].pi.target = "7day"'),
                (pi, '.c[1].pi.target = "xMl"'),
                (doctype, 'if .doctype then .doctype.name = "7day" else . end'),
                (doctype, 'if .doctype then .doctype.name = "r []" else . end'),
            ]:
                for flags in (["-i"], ["-o", old], ["-o", new]):
                    with self.subTest(query=query, flags=flags):
                        source.write_bytes(data)
                        old.write_bytes(b"keep\n")
                        new.unlink(missing_ok=True)
                        self.check([*flags, "--to", "xml", query, source], status=2)
                        self.assertEqual(source.read_bytes(), data)
                        self.assertEqual(old.read_bytes(), b"keep\n")
                        self.assertEqual(set(Path(tmp).iterdir()), {source, old})

            query = '.c[0].t = "_d7" | .c[0].a = {"p:k1":"42"}'
            source.write_bytes(original)
            new.unlink(missing_ok=True)
            for flags, target in [(["-o", new], new), (["-o", old], old), (["-i"], source)]:
                self.check([*flags, "--to", "xml", query, source])
                if target != source:
                    self.assertEqual(source.read_bytes(), original)
                self.assertEqual(target.read_bytes(), b'<r><_d7 p:k1="42"/></r>\n')
                self.check(["-c", ".c[0]", target], expected=b'{"t":"_d7","a":{"p:k1":"42"}}\n')

    def test_xml_declaration_matches_utf8_output(self):
        import xml.etree.ElementTree as ET

        edit = 'if .t then .c = ["café"] else . end'
        fix = 'if .xmldecl then .xmldecl.encoding = "UTF-8" else . end | ' + edit
        root = b'<r encoding="latin">ok</r>\n'
        changed = root.replace(b"ok", "café".encode())
        with tempfile.TemporaryDirectory() as tmp:
            source, old, new = (Path(tmp, name + ".xml") for name in ("in", "out", "new"))
            for encoding in ("ISO-8859-1", "US-ASCII", "UTF-16"):
                decl = f'<?xml version="1.0" encoding="{encoding}"?>\n'.encode()
                for args in (["--to", "xml"], ["--to", "xml", "-i"], ["-o", old], ["-o", new]):
                    with self.subTest(encoding=encoding, args=args):
                        source.write_bytes(decl + root)
                        old.write_bytes(b"keep\n")
                        new.unlink(missing_ok=True)
                        self.check([*args, edit, source], status=2)
                        self.assertEqual(source.read_bytes(), decl + root)
                        self.assertEqual(old.read_bytes(), b"keep\n")
                        self.assertEqual(set(Path(tmp).iterdir()), {source, old})
                self.check(["--to", "xml", "-i", fix, source])
                data = source.read_bytes()
                self.assertEqual(data, b'<?xml version="1.0" encoding="UTF-8"?>\n' + changed)
                node = ET.fromstring(data)
                self.assertEqual((node.text, node.attrib), ("café", {"encoding": "latin"}))

        for attr in ("", ' encoding="UTF-8"', ' encoding="utf-8"'):
            decl = f'<?xml version="1.0"{attr}?>\n'.encode()
            self.check(["--from", "xml", "--to", "xml", edit], decl + root, decl + changed)

    def test_xml_declaration_grammar_fails_before_file_replacement(self):
        invalid = b'{"xmldecl":{"version":"1.0","foo":"bar"}}\n{"t":"r"}\n'
        self.check(["--to", "xml"], invalid, status=2)
        self.check(["-nc", invalid.splitlines()[0].decode() + " | toxml"], status=5)

        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp, "source.json")
            old = Path(tmp, "old.xml")
            new = Path(tmp, "new.xml")
            for args in [
                ["--to", "xml", "-o", old],
                ["--to", "xml", "-o", new],
                ["--to", "xml", "-i"],
            ]:
                with self.subTest(args=args):
                    source.write_bytes(invalid)
                    old.write_bytes(b"keep\n")
                    new.unlink(missing_ok=True)
                    self.check([*args, ".", source], status=2)
                    self.assertEqual(source.read_bytes(), invalid)
                    self.assertEqual(old.read_bytes(), b"keep\n")
                    self.assertFalse(new.exists())

    def test_xml_declaration_and_special_nodes(self):
        for separator in (b" ", b"\t", b"\r", b"\n", b"\r\n"):
            self.check(["--from", "xml", "-c"], b"<?xml" + separator + b'version="1.0"?><r/>',
                       b'{"xmldecl":{"version":"1.0"}}\n{"t":"r"}\n')
        for node in (b'{"pi":{"target":"t","name":"a"}}',
                     b'{"doctype":{"name":"n","target":"a"}}'):
            self.check(["--to", "xml"], node, status=2)
        for target in ("xml", "xmL", "xMl", "xML", "Xml", "XmL", "XMl", "XML"):
            with self.subTest(target=target):
                data = json.dumps({"pi": {"target": target}}).encode()
                self.check(["--to", "xml"], data, status=2)
                self.check(["-r", "try toxml catch ."], data,
                           b"reserved XML processing instruction target\n")

        document = ('<?xml version="1.0"?>\n<!DOCTYPE xml>\n'
                    '<xml><?xml-stylesheet href="x.css"?><?π ok?></xml>\n').encode()
        self.check(["--from", "xml", "--to", "xml", "."], document, document)

    def test_xml_file_rejects_misplaced_doctypes(self):
        doctype = '{doctype:{name:"r"}}'
        queries = [
            f'., {doctype}',
            f'[{doctype}, [[{doctype}]], .]',
            f'{{t:"r", c:[{doctype}]}}',
            f'{doctype}, {doctype}, .',
        ]
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp, "in.xml")
            existing = Path(tmp, "out.xml")
            original = b"<r/>\n"
            for query in queries:
                for args, destination in [
                    (["-i"], source),
                    (["-o", existing], existing),
                    (["-o", Path(tmp, "new.xml")], Path(tmp, "new.xml")),
                ]:
                    with self.subTest(query=query, args=args, destination=destination.name):
                        source.write_bytes(original)
                        existing.write_bytes(b"keep\n")
                        new = Path(tmp, "new.xml")
                        new.unlink(missing_ok=True)
                        self.check(["--to", "xml", *args, query, source], status=2)
                        self.assertEqual(source.read_bytes(), original)
                        self.assertEqual(existing.read_bytes(), b"keep\n")
                        self.assertFalse(new.exists())
                        self.assertEqual(set(Path(tmp).iterdir()), {source, existing})

            # One leading DOCTYPE is valid for each independent destination.
            other = Path(tmp, "other.xml")
            other.write_bytes(original)
            self.check(["--to", "xml", "-i", f'[{doctype}, .]', source, other])
            for path in (source, other):
                self.assertEqual(path.read_bytes(), b"<!DOCTYPE r><r/>\n")

    def test_xml_special_node_boundaries(self):
        import xml.parsers.expat

        invalid = [
            ({"comment": "bad--dash"}, "invalid XML comment content"),
            ({"comment": "bad-"}, "invalid XML comment content"),
            ({"cdata": "bad]]>text"}, "invalid XML CDATA content"),
            ({"pi": {"target": "ping", "content": "bad?>text"}},
             "invalid XML processing instruction content"),
        ]
        for node, message in invalid:
            source = json.dumps(node, ensure_ascii=False).encode()
            with self.subTest(node=node):
                plain = subprocess.run([self.program, "--to", "xml"], input=source,
                                       capture_output=True, timeout=10)
                structured = subprocess.run([self.program, "--json-errors", "--to", "xml"],
                                            input=source, capture_output=True, timeout=10)
                self.assertEqual((plain.returncode, plain.stdout, plain.stderr),
                                 (2, b"", f"Error: {message}\n".encode()))
                self.assertEqual((structured.returncode, structured.stdout), (2, b""))
                event = json.loads(structured.stderr)
                self.assertEqual(event, {"kind": "diagnostic", "file": "<stdin>",
                                         "category": "io", "message": message, "status": 2})
                self.check(["-nc", f"try ({source.decode()} | toxml) catch ."],
                           expected=json.dumps(message).encode() + b"\n")

        node = {"t": "r", "a": {"k": "v"}, "c": [
            {"comment": "a-b 雪 &amp;"},
            {"cdata": "a]] text ]> 雪"},
            {"pi": {"target": "ping", "content": "a? > b 雪 &amp;"}},
        ]}
        source = json.dumps(node, ensure_ascii=False, separators=(",", ":")).encode()
        document = (b'<r k="v"><!--a-b \xe9\x9b\xaa &amp;--><![CDATA[a]] text ]> '
                    b'\xe9\x9b\xaa]]><?ping a? > b \xe9\x9b\xaa &amp;?></r>\n')
        self.check(["--to", "xml"], source, document)
        parser = xml.parsers.expat.ParserCreate()
        parser.Parse(document, True)
        self.check(["--from", "xml", "-c"], document, source + b"\n")

        original = b"<r><!--ok--><![CDATA[ok]]><?ping ok?></r>\n"
        edits = [
            ('.c[0].comment="a-->visible<!--b"', "invalid XML comment content"),
            ('.c[1].cdata="a]]>text<![CDATA[b"', "invalid XML CDATA content"),
            ('.c[2].pi.content="a?>text<?ping b"',
             "invalid XML processing instruction content"),
            ('.c=[{"comment":"valid"},{"comment":"bad--dash"}]',
             "invalid XML comment content"),
            (r'.a={title:"a\u0001b"}', "invalid XML character"),
            (r'.c=["valid", "a\ufffeb"]', "invalid XML character"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "source.xml"
            output = root / "output.xml"
            for query, message in edits:
                with self.subTest(query=query):
                    path.write_bytes(original)
                    self.check(["--from", "xml", "--to", "xml", "-i", query, path], status=2)
                    self.assertEqual(path.read_bytes(), original)
                    self.assertEqual(set(root.iterdir()), {path})

                    output.write_bytes(b"old\n")
                    result = subprocess.run(
                        [self.program, "--json-errors", "--from", "xml", "--to", "xml",
                         "-o", output, query, path], capture_output=True, timeout=10,
                    )
                    self.assertEqual((result.returncode, result.stdout), (2, b""))
                    self.assertEqual(json.loads(result.stderr), {
                        "kind": "diagnostic", "file": str(path), "category": "io",
                        "message": message, "status": 2,
                    })
                    self.assertEqual((path.read_bytes(), output.read_bytes()), (original, b"old\n"))
                    self.assertEqual(set(root.iterdir()), {path, output})

                    output.unlink()
                    self.check(["--from", "xml", "--to", "xml", "-o", output,
                                query, path], status=2)
                    self.assertFalse(output.exists())
                    self.assertEqual(path.read_bytes(), original)
                    self.assertEqual(set(root.iterdir()), {path})

    def test_xml_output_characters(self):
        import xml.parsers.expat

        for ch in "\x00\x01\x08\x0b\x0c\x1f\ufffe\uffff":
            text = f"a{ch}b"
            for node in [
                {"t": "r", "a": {"title": text}},
                {"t": "r", "c": [text]},
                {"comment": text},
                {"cdata": text},
                {"pi": {"target": "ping", "content": text}},
                {"doctype": {"name": "r", "external": f'SYSTEM "{text}"'}},
                {"doctype": {"name": "r", "internal": f'<!ENTITY x "{text}">'}},
            ]:
                with self.subTest(node=node):
                    data = json.dumps(node).encode()
                    self.check(["--to", "xml"], data, status=2)
                    self.check(["-r", "try toxml catch ."], data, b"invalid XML character\n")

        text = "a\t\n\rb \ud7ff\ue000\ufffd\U00010000\U0010ffff &#x41; &amp;"
        data = json.dumps({"t": "r", "c": [text]}).encode()
        result = subprocess.run([self.program, "--to", "xml"], input=data, capture_output=True, timeout=10)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertEqual(result.stdout, f"<r>{text}</r>\n".encode())
        xml.parsers.expat.ParserCreate().Parse(result.stdout, True)

    def test_xml_doctype_internal_subset(self):
        read = ["--from", "xml", "-c", "."]
        first = ["--from", "xml", "-nc", "input"]
        edit = ["-i", "--from", "xml", "--to", "xml"]
        declarations = [f"<!{kind} {quote}]{quote}>" for kind in ("ATTLIST r k CDATA", "ENTITY x")
                        for quote in ("'", '"')]
        for body in ("<!ELEMENT r EMPTY>", "<!-- ] -->", "<!-- ]> -->", "<?note ]> ?>",
                     *declarations,
                     """<!ENTITY x 'a ]> " b'>""", """<!ENTITY y "a ] ' b">""",
                     "\n<!-- ]> -->\n<?note ] ?>\n<!ENTITY x 'a ]> b'>\n"):
            with self.subTest(body=body):
                data = f"<!DOCTYPE r [{body}]>\n<r/>\n".encode()
                node = {"doctype": {"name": "r", "internal": body}}
                head = json.dumps(node, separators=(",", ":")).encode() + b"\n"
                expected = head + b'{"t":"r"}\n'
                self.check(first, data, head)
                self.check(read, data, expected)
                self.check(["-c", "fromxml"], json.dumps(data.decode()).encode(), expected)
                self.check(["--to", "xml", "."], expected, data)
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "subset.xml"
                    path.write_bytes(b"<!DOCTYPE r []>\n<r/>\n")
                    self.check([*edit, "--arg", "body", body,
                                "if .doctype then .doctype.internal = $body else . end", path])
                    self.assertEqual(path.read_bytes(), data)
                    self.check(read, path.read_bytes(), expected)

        missing_end = [(body[:-1] + "]><r/>").encode() for body in declarations]
        for tail in (*missing_end, b"<!-- ]><r/>", b"<?note ]><r/>", b"<!ENTITY x 'a ]><r/>",
                     b'<!ENTITY x "a ]><r/>', b"<!-- ]> -->", b"<!ELEMENT r EMPTY>]", b"] junk>"):
            with self.subTest(tail=tail), tempfile.TemporaryDirectory() as tmp:
                data = b"<!DOCTYPE r [" + tail
                self.check(first, data, status=5)
                self.check(read, data, status=5)
                path = Path(tmp) / "bad.xml"
                path.write_bytes(data)
                self.check([*edit, ".", path], status=5)
                self.assertEqual(path.read_bytes(), data)
                self.assertEqual(list(path.parent.iterdir()), [path])

    def test_xml_doctype_identifiers(self):
        read = ["--from", "xml", "-c", "."]
        write = ["--from", "xml", "--to", "xml"]
        for external, internal in [
            ("", ""),
            ('SYSTEM "example.dtd"', ""),
            ("""SYSTEM 'a "quoted" file.dtd'""", ""),
            ('PUBLIC "One two" "three.dtd"', ""),
            ('PUBLIC "One" "two three.dtd"', ""),
            ("PUBLIC 'One two' \"three.dtd\"", '<!ENTITY msg "hello">'),
        ]:
            with self.subTest(external=external):
                declaration = {"name": "x"}
                if external:
                    declaration["external"] = external
                if internal:
                    declaration["internal"] = internal
                subset = f" [{internal}]" if internal else ""
                header = f"<!DOCTYPE x{(' ' + external) if external else ''}{subset}>\n"
                content = "&msg;" if internal else "text"
                data = (header + f"<!--ok-->\n<x>{content}</x>\n").encode()
                nodes = [{"doctype": declaration}, {"comment": "ok"}, {"t": "x", "c": [content]}]
                expected = b"".join(json.dumps(node, separators=(",", ":")).encode() + b"\n"
                                    for node in nodes)
                self.check(read, data, expected)
                self.check(["--to", "xml", "."], expected, data)
                p = subprocess.run([self.program, *write, "."], input=data, capture_output=True, timeout=10)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, data, b""))
                self.check(read, p.stdout, expected)
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "document.xml"
                    path.write_bytes(data)
                    self.check([*write, "-i", ".", str(path)])
                    self.check(read, path.read_bytes(), expected)
                    self.assertEqual(list(Path(tmp).iterdir()), [path])

        for bad in ("SYSTEM bare.dtd", "PUBLIC One two three.dtd", 'PUBLIC "missing"',
                    'SYSTEM "unclosed', 'SYSTEM "x" junk', 'PUBLIC "a""b"'):
            with self.subTest(bad=bad):
                self.check(read, f"<!DOCTYPE x {bad}><x/>".encode(), status=5)
                node = {"doctype": {"name": "x", "external": bad}}
                self.check(["--to", "xml", "."], json.dumps(node).encode(), status=2)

    def test_xml_attribute_names_are_unique_per_element(self):
        valid = [
            (b'<r id="a" ID="b"><s id="c"/><s id="d"/></r>\n',
             {"t": "r", "a": {"id": "a", "ID": "b"},
              "c": [{"t": "s", "a": {"id": "c"}}, {"t": "s", "a": {"id": "d"}}]}),
        ]
        invalid = [
            b'<r id="one" id="two"/>\n',
            b"""<r id="one" id='one'></r>\n""",
            b"""<r><s id='one' id="two"/></r>\n""",
        ]
        for count in (31, 32, 33, 256):
            attrs = {f"k{i}": str(i) for i in range(count)}
            fields = "".join(f' {k}="{v}"' for k, v in attrs.items())
            valid.append((f"<r{fields}/>\n".encode(), {"t": "r", "a": attrs}))
            invalid.append(f"<r{fields} k0='again'/>\n".encode())

        with tempfile.TemporaryDirectory() as tmp:
            source, old, new = (Path(tmp, name + ".xml") for name in ("in", "out", "new"))

            def read(data, expected=b"", status=0):
                source.write_bytes(data)
                self.check(["-c", ".", source], expected=expected, status=status)
                self.check(["-c", "--from", "xml", "."], data, expected, status)
                self.check(["-Rsc", "fromxml"], data, expected, status)

            for data, node in valid:
                with self.subTest(size=len(data)):
                    expected = (json.dumps(node, separators=(",", ":")) + "\n").encode()
                    read(data, expected)
                    self.check(["-i", "--to", "xml", ".", source])
                    self.assertEqual(source.read_bytes(), data)
                    self.check(["-c", ".", source], expected=expected)
            for data in invalid:
                with self.subTest(size=len(data)):
                    read(data, status=5)
                    old.write_bytes(b"keep\n")
                    for flags in (["-i"], ["-o", old], ["-o", new]):
                        self.check([*flags, "--to", "xml", ".", source], status=5)
                        self.assertEqual(source.read_bytes(), data)
                        self.assertEqual(old.read_bytes(), b"keep\n")
                        self.assertEqual(set(Path(tmp).iterdir()), {source, old})

        for args, category in [(["--from", "xml", "."], "input"),
                               (["-n", json.dumps(invalid[0].decode()) + " | fromxml"], "evaluation")]:
            p = subprocess.run([self.program, "--json-errors", *args], input=invalid[0],
                               capture_output=True, timeout=10)
            self.assertEqual((p.returncode, p.stdout), (5, b""))
            error = json.loads(p.stderr)
            self.assertEqual((error["category"], error["message"]), (category, "duplicate XML attribute: id"))
            self.assertEqual(error.get("code"), "invalid_input" if category == "input" else None)
        self.check(["-c", "."], b'{"id":1,"id":2}', b'{"id":2}\n')

    def test_xml_attribute_quotes(self):
        for document in [
            b"""<p title='say "hi"'/>\n""",
            b"""<p title="it's mine"/>\n""",
            b"""<p title='A &amp; "B"' id="1"/>\n""",
        ]:
            with self.subTest(document=document):
                self.check(["--from", "xml", "--to", "xml"], document, document)
                self.check(["-r", "--from", "xml", "toxml"], document, document)
        document = b"""<p title='say "hi" &amp; go' who="O'Reilly" ref="&quot;"/>\n"""
        source = br"""{"t":"p","a":{"title":"say \"hi\" &amp; go","who":"O'Reilly","ref":"&quot;"}}"""
        self.check(["--to", "xml"], source, document)
        self.check(["--from", "xml", "-c"], document, source + b"\n")
        source = br"""{"t":"p","a":{"title":"it's \"A &amp; B\""}}"""
        self.check(["--to", "xml"], source, b"""<p title="it's &quot;A &amp; B&quot;"/>\n""")

    def test_xml_attribute_less_than(self):
        for value, encoded, quote in [
            ("a < b", "a &lt; b", '"'),
            ("it's < b", "it's &lt; b", '"'),
            ('say "a < b"', 'say "a &lt; b"', "'"),
            ('it\'s "a << b"', "it's &quot;a &lt;&lt; b&quot;", '"'),
            ("&lt; < &amp; <", "&lt; &lt; &amp; &lt;", '"'),
            ("a &lt; b", "a &lt; b", '"'),
        ]:
            with self.subTest(value=value):
                source = json.dumps({"t": "p", "a": {"title": value}}).encode()
                document = f"<p title={quote}{encoded}{quote}/>\n".encode()
                self.check(["--to", "xml", "."], source, document)
                self.check(["-r", "toxml | fromxml | .a.title"], source, (encoded + "\n").encode())
                self.check(["--from", "xml", "--to", "xml", "."], document, document)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "title.xml")
            path.write_bytes(b'<p title="a"/>\n')
            self.check(["-i", "--to", "xml", '.a.title = "a < b"', path])
            self.assertEqual(path.read_bytes(), b'<p title="a &lt; b"/>\n')
            self.check(["-r", ".a.title", path], expected=b"a &lt; b\n")
            self.assertEqual(list(Path(tmp).iterdir()), [path])

        p = subprocess.run([self.program, "--from", "xml", "."], input=b'<p title="a < b"/>',
                           capture_output=True, timeout=10)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (5, b"", b"Error: invalid XML attribute\n"))

    def test_xml_text_less_than(self):
        import xml.parsers.expat

        for value, encoded in [
            ("a < b", "a &lt; b"),
            ("&lt; < &amp; <", "&lt; &lt; &amp; &lt;"),
            ("雪 << 🙂", "雪 &lt;&lt; 🙂"),
        ]:
            with self.subTest(value=value):
                source = json.dumps({"t": "p", "c": [value]}).encode()
                document = f"<p>{encoded}</p>\n".encode()
                self.check(["--to", "xml", "."], source, document)
                self.check(["-r", "toxml | fromxml | .c[0]"], source, (encoded + "\n").encode())
                self.check(["--from", "xml", "--to", "xml", "."], document, document)
                xml.parsers.expat.ParserCreate().Parse(document, True)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "text.xml")
            path.write_bytes(b"<p>before</p>\n")
            self.check(["-i", "--to", "xml", '.c = ["a < b"]', path])
            self.assertEqual(path.read_bytes(), b"<p>a &lt; b</p>\n")
            xml.parsers.expat.ParserCreate().Parse(path.read_bytes(), True)
            self.check(["-r", ".c[0]", path], expected=b"a &lt; b\n")
            self.assertEqual(list(Path(tmp).iterdir()), [path])

    def test_xml_text_less_than_in_raw_and_byte_strings(self):
        import xml.parsers.expat

        # Keep the quotes, byte prefix and existing entity in the rendered text.
        source = b'{"t":"r","c":["<\xff",b"<i/>&lt;"]}'
        expected = '<r>"&lt;\ufffd"b"&lt;i/>&lt;"</r>\n'.encode()
        self.check(["--to", "xml", "."], source, expected)
        self.check(["-r", "toxml"], source, expected)
        self.check(["--from", "xml", "--to", "xml", "."], expected, expected)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "text.xml")
            path.write_bytes(b"<r>ok</r>\n")
            self.check(["-i", "--to", "xml", '.c = [("PP8=" | @base64d)]', path])
            self.assertEqual(path.read_bytes(), '<r>"&lt;\ufffd"</r>\n'.encode())
            xml.parsers.expat.ParserCreate().Parse(path.read_bytes(), True)
            self.assertEqual(list(Path(tmp).iterdir()), [path])

    def test_xml_ampersands(self):
        import xml.parsers.expat

        valid = ["&amp;", "&lt;", "&#38;", "&#x26;"]
        invalid = ["&", "&amp", "&;", "&1;", "&#;", "&#x;", "&#+38;", "&#-1;",
                   "&#x+26;", "&#X26;", "&#xg;", "&#0;", "&#xD800;",
                   "&#x110000;", "&#999999999999999999999999;", "&bad name;"]
        value = " | ".join(valid + invalid)
        encoded = " | ".join(valid + ["&amp;" + item[1:] for item in invalid])
        source = json.dumps({"t": "r", "a": {"k": value}, "c": [value]}).encode()
        document = f'<r k="{encoded}">{encoded}</r>\n'.encode()
        self.check(["--to", "xml", "."], source, document)
        self.check(["-r", "toxml"], source, document)
        self.check(["--from", "xml", "--to", "xml", "."], document, document)
        xml.parsers.expat.ParserCreate().Parse(document, True)

        # References can span adjacent text values and nested arrays, but an
        # intervening element ends ordinary character data.
        source = br'{"t":"r","c":["&a","",["mp;"],{"t":"b"},"&a",["mp;"]]}'
        document = b"<r>&amp;<b/>&amp;</r>\n"
        self.check(["--to", "xml", "."], source, document)
        xml.parsers.expat.ParserCreate().Parse(document, True)

        # Never join the two halves of a reference across an element.
        source = br'{"t":"r","c":["&a",{"t":"b"},"mp;"]}'
        document = b"<r>&amp;a<b/>mp;</r>\n"
        self.check(["--to", "xml", "."], source, document)
        xml.parsers.expat.ParserCreate().Parse(document, True)

        # Preserve a declared named reference without opening or expanding it.
        source = b'''[{"doctype":{"name":"r","internal":"<!ENTITY ref 'ok'>"}},{"t":"r","c":["&ref;"]}]'''
        document = b"<!DOCTYPE r [<!ENTITY ref 'ok'>]><r>&ref;</r>\n"
        self.check(["--to", "xml", "."], source, document)
        xml.parsers.expat.ParserCreate().Parse(document, True)

        # Raw and byte strings use the same escaping after their XJON spelling.
        source = b'{"t":"r","c":["&\xff",b"&amp;&"]}'
        document = '<r>"&amp;\ufffd"b"&amp;&amp;"</r>\n'.encode()
        self.check(["--to", "xml", "."], source, document)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "text.xml")
            path.write_bytes(b"<r>before</r>\n")
            self.check(["-i", "--to", "xml", '.a={k:"x & y"} | .c=["a & b"]', path])
            self.assertEqual(path.read_bytes(), b'<r k="x &amp; y">a &amp; b</r>\n')
            xml.parsers.expat.ParserCreate().Parse(path.read_bytes(), True)
            self.check(["--from", "xml", "--to", "xml", "-o", Path(tmp, "copy.xml"), ".", path])
            self.assertEqual(Path(tmp, "copy.xml").read_bytes(), path.read_bytes())

            before = path.read_bytes()
            self.check(["-i", "--to", "xml", '.c=["a & b\\u0000"]', path], status=2)
            self.assertEqual(path.read_bytes(), before)

    def test_xml_adjacent_ampersands(self):
        # Exercise both a missing semicolon and a valid reference after
        # a long run. The reference crosses the boundary between values.
        import xml.parsers.expat

        bare = "&" * (512 * 1024)
        escaped = "&amp;" * len(bare)
        source = json.dumps({"t": "r", "a": {"k": bare}, "c": [bare + "&#", "38;"]}).encode()
        document = f'<r k="{escaped}">{escaped}&#38;</r>\n'.encode()
        self.check(["--to", "xml", "."], source, document)
        xml.parsers.expat.ParserCreate().Parse(document, True)

    def test_xml_cdata_terminators_in_text(self):
        import xml.parsers.expat

        source = json.dumps({
            "t": "r",
            "a": {"literal": "]]>>"},
            "c": ["a]]>b ]]>", "]", "", ["]", ">"], {"t": "i"}, "]]", ">"],
        }).encode()
        document = b'<r literal="]]>>">a]]&gt;b ]]&gt;]]&gt;<i/>]]&gt;</r>\n'
        self.check(["--to", "xml", "."], source, document)
        self.check(["-r", "toxml"], source, document)
        self.check(["--from", "xml", "--to", "xml", "."], document, document)
        xml.parsers.expat.ParserCreate().Parse(document, True)

        # Raw and byte strings use the same ordinary-text escaping.
        source = b'{"t":"r","c":["\xff]]>",b"]]>"]}'
        document = '<r>"\ufffd]]&gt;"b"]]&gt;"</r>\n'.encode()
        self.check(["--to", "xml", "."], source, document)
        xml.parsers.expat.ParserCreate().Parse(document, True)

        with tempfile.TemporaryDirectory() as tmp:
            source_path = Path(tmp, "source.xml")
            copy_path = Path(tmp, "copy.xml")
            source_path.write_bytes(b"<r>before</r>\n")
            self.check(["-i", "--to", "xml", '.c=["]]",">"]', source_path])
            self.assertEqual(source_path.read_bytes(), b"<r>]]&gt;</r>\n")
            xml.parsers.expat.ParserCreate().Parse(source_path.read_bytes(), True)
            self.check(["--from", "xml", "--to", "xml", "-o", copy_path, ".", source_path])
            self.assertEqual(copy_path.read_bytes(), source_path.read_bytes())

            before = source_path.read_bytes()
            self.check(["-i", "--to", "xml", '.c=[{cdata:"]] >" | gsub(" ";"")}]',
                        source_path], status=2)
            self.assertEqual(source_path.read_bytes(), before)

    def test_layout(self):
        self.check([], b'[1,{"a":true}]', b'[\n  1,\n  {\n    "a": true\n  }\n]\n')
        self.check(["--tab"], b'{"a":[1]}', b'{\n\t"a": [\n\t\t1\n\t]\n}\n')
        self.check(["--indent", "0"], b'{"a":[1]}', b'{\n"a": [\n1\n]\n}\n')
        self.check([".", "-Sc"], b'{"z":0,"a":{"z":1,"a":2}}', b'{"a":{"a":2,"z":1},"z":0}\n')
        self.check(["-C"], b'null', b'\033[36mnull\033[0m\n', JQ_COLORS="36")
        self.check(["-CM"], b'null', b'null\n')
        self.check(["-j"], b'[] "ab" "cd" 0 {}', b'[]abcd0{}')
        self.check(["-r"], b'"ab" [1]', b'ab\n[\n  1\n]\n')

    def test_tsv_and_logfmt_escape_bytes(self):
        for fmt, key, data, expected in [
            ("tsv", ".[0]", b'left\\"\\qright\n', b'left\\"\\qright\0'),
            ("logfmt", ".a", b'a="left\\"\\qright"\n', b'left"\\qright\0'),
            ("logfmt", ".a", b'a="left\\0right"\n', b'left\\0right\0'),
        ]:
            self.check(["--raw-output0", "--from", fmt, key], data, expected)
            self.check(["--raw-output0", "-Rs", f"from{fmt} | {key}"], data, expected)

        error = dict(kind="diagnostic", file="<stdin>", category="io",
                     message="NUL in --raw-output0 string", status=2)
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp, "out")
            output.write_bytes(b"old\n")
            for args in [["--from", "tsv", ".[0]"], ["-Rs", "fromtsv | .[0]"]]:
                with self.subTest(args=args):
                    cmd = [self.program, "--json-errors", "--raw-output0", "-o", output, *args]
                    p = subprocess.run(cmd, input=b"left\\0right\n", capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout), (2, b""))
                    self.assertEqual(json.loads(p.stderr), error)
                    self.assertEqual(output.read_bytes(), b"old\n")
                    self.assertEqual(list(Path(tmp).iterdir()), [output])

    def test_logfmt_line_and_quote_boundaries(self):
        data = (b"k=hello\tword other=aa\rzz\r\n"
                b'k=prefix\\"xx"suffix ok=1\n'
                b"before=1 empty= orphan after=true\n"
                b"key=val\r")
        self.check(["-c", "--from", "logfmt", "."], data,
                   (b'{"k":"hello\\tword","other":"aa\\rzz"}\n'
                    b'{"k":"prefix\\\\xxsuffix","ok":1}\n'
                    b'{"before":1,"after":true}\n'
                    b'{"key":"val\\r"}\n'))
        self.check(["-c", "--to", "logfmt", "."], b'{"\xff x":1,"s":"text"}',
                   b'"\xff x"=1 s=text\n')
        self.check(["-nr", '{("%FF"|@urid):"abc"} | tologfmt'], expected=b'\xff=abc\n')
        for key in ["1", "null", '"a"|tobytes']:
            self.check(["-nr", "{(" + key + "):1}|tologfmt"], status=5)

    def test_delimited_projection_at_buffer_boundaries(self):
        # Move the quote pair or escaped tab across two different refills.
        for pos in [8191, 8192, 8193, 16383, 16384, 16385]:
            padded = "x" * (pos - 3)
            for fmt, raw, text in [
                ("csv", b'7,"' + padded.encode() + b'""a,\r\nb",8\r\n',
                 padded + '"a,\r\nb'),
                ("tsv", b'7\t/' + padded.encode() + b'\\ta\\nb\t8\r\n',
                 "/" + padded + "\ta\nb"),
            ]:
                with self.subTest(pos=pos, fmt=fmt):
                    self.check(["--from", fmt, "-c", "length"], raw, b"3\n")
                    self.check(["--from", fmt, "-c", ".[1]"], raw, json.dumps(text).encode() + b"\n")
                    self.check(["--from", fmt, "-c", ".[2]"], raw, b"8\n")


    def test_projected_delimited_fields(self):
        for fmt, raw, values in [
            ("csv", b',7,"true","a""b\r\nc",\r\nfalse,"",+3,,x\r\n4,-5,"end',
             [[None, 7, "true", 'a"b\r\nc', None], [False, "", 3, None, "x"], [4, -5, "end"]]),
            ("tsv", b'\t7\ttrue\ta\\tb\t\r\nfalse\t\\n\t+3\t\tx\r\n4\t-5\tend\\',
             [[None, 7, True, "a\tb", None], [False, "\n", 3, None, "x"], [4, -5, "end\\"]]),
        ]:
            flags = ["--from", fmt, "-ce"]
            self.check([*flags, "length"], raw, b"5\n5\n3\n")
            self.check([*flags, "length"], b"", b"", 4, quiet=True)
            for index in [0, 1, 2, 3, 4, 5, 2**63 - 1, 2**64]:
                column = [row[index] if index < len(row) else None for row in values]
                expected = b"".join(json.dumps(x).encode() + b"\n" for x in column)
                self.check([*flags, f".[{index}]"], raw, expected, int(column[-1] is None), quiet=True)
            self.check([*flags, "def length: 17; length"], raw, b"17\n" * 3)
            self.check([*flags, ".[0+1]"], raw, b'7\n""\n-5\n' if fmt == "csv" else b'7\n"\\n"\n-5\n')
            self.check([*flags, "-s", "length"], raw, b"3\n")
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory, "data." + fmt)
                path.write_bytes(raw)
                self.check(["-c", ".[0]", path], expected=b"null\nfalse\n4\n")
                self.check(["-c", "length", path], expected=b"5\n5\n3\n")

    def test_delimited_projection_waits_for_a_complete_record(self):
        for fmt, partial, rest in [("csv", b'7,"a\nb', b'"\r\n'), ("tsv", b'7\tx\r', b'\n')]:
            for query, expected in [(".[0]", b"7\n"), ("length", b"2\n")]:
                with self.subTest(fmt=fmt, query=query), subprocess.Popen(
                    [self.program, "-c", "--from", fmt, query],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                ) as p:
                    try:
                        p.stdin.write(partial)
                        p.stdin.flush()
                        self.assertFalse(select.select([p.stdout], [], [], 0.1)[0])
                        p.stdin.write(rest)
                        p.stdin.flush()
                        self.assertTrue(select.select([p.stdout], [], [], 5)[0])
                        self.assertEqual(os.read(p.stdout.fileno(), 64), expected)
                        self.assertIsNone(p.poll())
                        self.assertEqual(p.communicate(timeout=5), (b"", b""))
                        self.assertEqual(p.returncode, 0)
                    finally:
                        if p.poll() is None:
                            p.kill()

    def test_delimited_types_and_escape_boundaries(self):
        self.check(["--from", "csv", "-c"], b'-042,"-042",+007,12e2,true,"true",,12#3\r\n',
                   b'[-42,"-042",7,12e2,true,"true",null,"12#3"]\n')
        self.check(["--from", "tsv", "-c"], b'-042\t-042\\t\t+007\t-007.0\t1 2\t1#3\t12\r',
                   b'[-42,"-042\\t",7,-007.0,"1 2","1#3","12\\r"]\n')
        for width in (31, 32, 33, 8191, 8192, 8193):
            pad = b"p" * width
            data = b'["' + pad + b'\\u0000\\\\0\\r\\n\\"\\tend",null]'
            self.check(["-r", "@tsv"], data, pad + b'\\0\\\\0\\r\\n"\\tend\t\n')
            self.check(["-r", "@csv"], data, b'"' + pad + b'\0\\0\r\n""\tend",\n')
            self.check(["--from", "csv", "-c"], b'"' + pad + b'""\r\nend",1',
                       b'["' + pad + b'\\"\\r\\nend",1]\n')

    def test_tsv_final_backslash(self):
        read = ["-c", "--from", "tsv", "."]
        cases = [
            (b"\\", ["\\"]),
            (b"false\\", ["false\\"]),
            (b"\t\\\t", [None, "\\", None]),
            (b"x\\n\tx\\q", ["x\n", "x\\q"]),
        ]
        for count in range(1, 5):
            cases.append((b"x" + b"\\" * count, ["x" + "\\" * ((count + 1) // 2)]))
        for width in (8191, 8192, 8193):
            cases.append((b"p" * width + b"\\", ["p" * width + "\\"]))

        for data, value in cases:
            expected = json.dumps(value, separators=(",", ":")).encode() + b"\n"
            for ending in (b"", b"\n", b"\r\n"):
                source = data + ending
                with self.subTest(source=source):
                    self.check(read, source, expected)
                    self.check(["-sc", "--from", "tsv", "."], source,
                               b"[" + expected.rstrip() + b"]\n")
                    self.check(["-Rsc", "fromtsv"], source, expected)

        # CSV has no backslash escape state and remains unchanged.
        self.check(["-c", "--from", "csv", "."], b"id,\\", b'["id","\\\\"]\n')

        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp, "source.tsv")
            output = Path(tmp, "output.tsv")
            original = b"id\tfalse\\"
            encoded = b"id\tfalse\\\\\n"
            expected = b'["id","false\\\\"]\n'

            source.write_bytes(original)
            self.check(["-i", "--from", "tsv", "--to", "tsv", ".", source])
            self.assertEqual(source.read_bytes(), encoded)
            self.check(read, source.read_bytes(), expected)

            for existing in (False, True):
                source.write_bytes(original)
                if existing:
                    output.write_bytes(b"old\n")
                elif output.exists():
                    output.unlink()
                self.check(["-o", output, "--from", "tsv", "--to", "tsv", ".", source])
                self.assertEqual(source.read_bytes(), original)
                self.assertEqual(output.read_bytes(), encoded)
                self.check(read, output.read_bytes(), expected)

    def test_key_color_preserves_format_sorting_and_bytes(self):
        colors = ":::::::35"
        self.check(["-nCS", "{({z:1,a:2}):1}"],
                   expected=b'{\n  \x1b[35m{\n    "a": 2,\n    "z": 1\n  }\x1b[0m: 1\n}\n',
                   JQ_COLORS=colors)
        self.check(["-nCc", '{("%FF"|@urid):1}'],
                   expected=b'{\x1b[35m"\xff"\x1b[0m:1}\n', JQ_COLORS=colors)
        self.check(["-nC", "--to", "yaml", '{a:("hi"|tobytes), ("hi"|tobytes):1}'],
                   expected=(b"---\n\x1b[35ma\x1b[0m: \x1b[31m!!binary aGk=\x1b[0m\n"
                             b"\x1b[35m!!binary aGk=\x1b[0m: 1\n...\n"), JQ_COLORS=colors)
        self.check(["-nCc", "{a:1,([1]):2}"],
                   expected=b'{\x1b[32m"a"\x1b[0m:1,[1]:2}\n', JQ_COLORS="::::32:::")

    def test_text_diagnostics_preserve_byte_string_type(self):
        replacement = "\ufffd".encode()
        for expr, code, stdout, stderr in [
            ("[65,255]|tobytes|stderr", 0, b'b"A\\xff"\n', b'b"A\\xff"'),
            ("[65,255]|tobytes|halt_error(4)", 4, b"", b'b"A\\xff"'),
            ('"%FF"|@urid|stderr', 0, b'"\xff"\n', replacement),
            ('"%FF"|@urid|debug', 0, b'"\xff"\n', b'["DEBUG:", "' + replacement + b'"]\n'),
            ('{"x":("%FF"|@urid)}|error', 5, b"", b'Error: {"x":"' + replacement + b'"}\n'),
        ]:
            with self.subTest(expr=expr):
                proc = subprocess.run([self.program, "-nMc", expr], capture_output=True, timeout=10)
                self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (code, stdout, stderr))

    def test_paths_flush_at_input_and_error_boundaries(self):
        # Each result group must be visible before we send another input.
        for expr, data, expected in [
            (".events[].id", b'{"events":[{"id":1},{"id":2}]}', b"1\n2\n"),
            ("input,input", b"3\n", b"3\n"),
            (".[] | fromjson | tojson", b'["1 2","true"]', b'"1"\n"2"\n"true"\n'),
            (".[] | trim | ascii_downcase", b'[" A", "B "]', b'"a"\n"b"\n'),
            ('.[] | ltrimstr("id:") | length', b'["id:a","id:bc"]', b"1\n2\n"),
            ('.[] | join(" ")', b'[["a","b"],[]]', b'"a b"\n""\n'),
            (".[] | add", b'[[1,2],[]]', b"3\nnull\n"),
            (".[] | strings", b'[1,"x",false,"y"]', b'"x"\n"y"\n'),
            (".[] // 9", b"[false,null,0,2]", b"0\n2\n"),
            (".[] // 9", b"[false,null]", b"9\n"),
            ("fromjson | .[]", b'"[1,2]"', b"1\n2\n"),
        ]:
            flags = "-nc" if expr.startswith("input") else "-c"
            with self.subTest(expr=expr), subprocess.Popen(
                [self.program, flags, expr], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
            ) as proc:
                try:
                    proc.stdin.write(data)
                    actual = b""
                    while len(actual) < len(expected):
                        self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
                        chunk = os.read(proc.stdout.fileno(), 4096)
                        self.assertTrue(chunk)
                        actual += chunk
                    self.assertEqual(actual, expected)
                finally:
                    proc.stdin.close()
                    proc.wait(timeout=5)
        self.check(["-c", ".[].id"], b'[{"id":1},true]', b"1\n", status=5)

        self.check(["-c", ".[] | fromjson | @json"], b'["1 2","["]', b'"1"\n"2"\n', status=5)

    def test_projection_scans_the_entire_record(self):
        # One oversized field, then an array of logs. Only the last usage wins.
        text = b'abc\\n\\t\\uD83D\\uDE00' * 65536
        data = (b'{"usage":4,"messages":[{"content":"' + text +
                b'"},{"role":"tool","content":[1,{},false]}],'
                b'"us\\u0061ge":{"total_tokens":4152}}')
        self.check(["-c", ".usage.total_tokens"], data, b"4152\n")
        self.check(["-c", '.["messages"][1].role'], data, b'"tool"\n')
        self.check(["-c", ".messages[1].content | length"], data, b"3\n")
        self.check(["-c", ".messages[1]"], data, b'{"role":"tool","content":[1,{},false]}\n')
        self.check(["-c", ".messages[999999999]"], data, b"null\n")
        self.check(["-c", ".usage.total_tokens"], data + b'\n{"usage":null}\n{}',
                   b"4152\nnull\nnull\n")
        for tail in [b'"bad\\q"', b'"\\ud800"', b'{"k":}', b'[1,]', b'1e+', b'[[']:
            self.check(["-c", ".x"], b'{"x":1}\n{"x":2,"unused":' + tail + b'}',
                       b"1\n", status=5)
        self.check(["-c", ".x"], b'{"x":1,"unused":' + b'[' * 512 + b']' * 512 + b'}',
                   status=5)

    def test_projection_preserves_filter_semantics(self):
        self.check(["-c", ".x.y?"], b'{"x":[1]} {"x":{"y":true}}', b"true\n")
        self.check(["-c", ".x.y"], b'{"x":[1]}', status=5)
        self.check(["-c", ".x[0]"], b'{"x":{"0":4}} {b"x":{0.0:5}}', b"null\n5\n")
        self.check(["-c", ".x"], b'{"x":1,b"x":2} # comment\n{1:2,"x":3}', b"2\n3\n")
        self.check(["-sc", ".[1].x"], b'{"x":1}\n{"x":2}', b"2\n")
        self.check(["-c", ".x | input"], b'{"x":1} {"y":2}', b'{"y":2}\n')
        self.check(["-c", ".x | .y // .z"], b'{"x":{"z":3},"z":1}', b"3\n")
        self.check(["-c", ".x[.i]"], b'{"i":1,"x":[2,3]}', b"3\n")
        self.check(["-c", ".x[-1]"], b'{"x":[1,2]}', b"2\n")
        self.check(["-c", ".x[1:]"], b'{"x":[1,2,3]}', b"[2,3]\n")
        self.check(["-c", ".x |= .+1"], b'{"x":2,"y":4}', b'{"x":3,"y":4}\n')

    def test_trace_selection_uses_the_final_values_and_checks_skipped_data(self):
        trace = (b'{"status":"error","call_id":9,"status":"ok"}\n'
                 b'{"call_id":0,"result":"' + b'x' * 16377 +
                 b'","meta":{"attempt":3},"status":"ok","st\\u0061tus":"error","call_id":2}\n'
                 b'{"status":"ok",b"status":"error","call_id":4}\n'
                 b'{"status":"error"}\n')
        query = 'select(.status == "error") | .call_id'
        self.check(["-c", query], trace, b"2\n4\nnull\n")
        self.check(["-c", "--arg", "s", "error",
                    'select(.status == $s and .meta.attempt > 1) | {call_id, n: .meta.attempt}'],
                   trace, b'{"call_id":2,"n":3}\n')
        self.check(["-c", "select(.status == .expected) | .id // 0"],
                   b'{} {"status":1} {"expected":2,"status":2,"id":7}', b"0\n7\n")
        for invalid in [b'"\\q"', b'"\\ud800"', b'[1,]', b'1e+', b'{"key":}']:
            for status in [b"ok", b"error"]:
                bad = b'{"status":"' + status + b'","call_id":3,"ignored":' + invalid + b'}'
                self.check(["-c", query], b'{"status":"error","call_id":1}\n' + bad, b"1\n", status=5)

    def test_trace_selection_keeps_full_inputs_for_dynamic_filters(self):
        row = b'{"status":"error","id":2,"key":"id","body":42}'
        self.check(["-c", "select(.status) | ."], row, row + b"\n")
        self.check(["-c", "select(.status) | .[.key]"], row, b"2\n")
        self.check(["-c", "select(.status) | input"], row + b' {"other":1}', b'{"other":1}\n')
        self.check(["-c", "def select(f): {id: .body}; select(.status) | .id"], row, b"42\n")
        self.check(["-c", "select(.status?) | .id"], b'[42] 12 ' + row, b"2\n")
        self.check(["-c", "select(.status) | .id"], b'[42]', status=5)

    def test_conditional_streaming_folds(self):
        rows = (b'{"k":"ok","n":"skip"}\n{"k":"ok","\\u006b":"fail","n":3}\n'
                b'{"k":"fail","n":9}\n{"k":"fail","n":null}')
        for tail, expected in [
            ('map(select(.k == $key)) | length', b"3\n"),
            ('map(select(.k == $key and .n > 4) | .n) | add', b"9\n"),
            ('map(select(.k == $key) | .n) | sum', b"12\n"),
            ('[.[] | select(.k == "missing") | .n] | add', b"null\n"),
            ('sum(.[] | select(.k == "missing") | .n)', b"0\n"),
        ]:
            self.check(["-sc", "--arg", "key", "fail", tail], rows, expected)
        # A selected value must be valid, even for length. A skipped
        # mapper must never run, and a skipped subtree must still parse.
        query = 'map(select(.ok) | .n.x) | length'
        self.check(["-c", query], b'[{"ok":false,"n":1}]', b'0\n')
        self.check(["-c", query], b'[{"ok":true,"n":1}]', status=5)
        self.check(["-c", query], b'[{"ok":false,"n":"\\q"}]', status=5)

    def test_streaming_summary_duplicate_ancestors_and_slurp(self):
        query = '{count:(.m|length),total:(.m|map(.n)|add),last:.m[1].n,model:.meta.name}'
        data = (b'{"m":[1],"m":[{"n":2},{"n":4}],"meta":{"name":"a","log":"'
                + b'x' * 16390 + b'"}}\n{"m":[]}\n')
        want = (b'{"count":2,"total":6,"last":4,"model":"a"}\n'
                b'{"count":0,"total":null,"last":null,"model":null}\n')
        self.check(["-c", query], data, want)
        self.check(["-c", query], data + b'{"m":[],"unused":[0,]}', want, status=5)
        self.check(["-c", '{a:(.x.a|length),b:(.x.b|length)}'],
                   b'{"x":{"a":[1],"b":[2]},"x":{"a":[3,4]}}', b'{"a":2,"b":0}\n')
        self.check(["-sc", '{n:length,total:(map(.ms)|add),first:.[0].ms}'],
                   b'{"ms":4}\n{"ms":8}', b'{"n":2,"total":12,"first":4}\n')

    def test_grouping_unordered_numeric_keys(self):
        # Different group cardinalities used to change the relative order
        # of NaN keys when the sorter changed algorithms.
        positions = {1, 2, 5, 12, 45, 62, 63, 64, 65}
        for key in [b'NaN', b'{"x":NaN}']:
            rows = [b'{"key":' + (key if i in positions else b'0') + b',"id":%d}' % i
                    for i in range(66)]
            data = b'[' + b','.join(rows) + b']'
            order = sorted(positions, reverse=True)
            expected = order + [0] if key == b'NaN' else [0] + order
            for prefix in ["", "def original: .; original | "]:
                self.check(["-c", prefix + "group_by(.key) | map(.[0].id)"], data,
                           ("[" + ",".join(map(str, expected)) + "]\n").encode())

    def test_streaming_context_aggregates(self):
        content = b'run \\u96ea\\n' * 128
        row = b'{"tokens":7,"usage":{"n":9},"content":"' + content + b'"}'
        data = b'{"messages":[' + b','.join([row] * 1024) + b']}'
        for query, expected in [
            (".messages | length", b"1024\n"),
            (".messages | map(.tokens) | add", b"7168\n"),
            ("[.messages[].tokens] | sum", b"7168\n"),
            ("sum(.messages[].usage.n)", b"9216\n"),
            ("add(.messages[].tokens)", b"7168\n"),
            (".messages | map(.content | length) | add", b"786432\n"),
            ("reduce .messages[] as $m (1; . + $m.tokens)", b"7169\n"),
            (".messages | reduce .[] as $m (0; . += $m.usage.n)", b"9216\n"),
            ("reduce .messages[] as $m (0; . + 1)", b"1024\n"),
        ]:
            self.check(["-c", query], data, expected)

    def test_streaming_aggregates_defer_results_and_errors(self):
        # Earlier values and their evaluation errors can be superseded by
        # a duplicate field. Syntax errors in skipped data still win.
        self.check(["-c", ".a.rows | sum"],
                   b'{"a":{"rows":[1,"bad"]},"a":{"rows":[4,8]}}', b'12\n')
        self.check(["-c", ".a.rows | length"],
                   b'{"a":{"rows":[1,2]},"a":{}} {"a":{"rows":[],"rows":"hi"}}', b"0\n2\n")
        self.check(["-c", ".a[1].rows | length"],
                   b'{"a":[1,{"rows":[1,2,3]}]} {"a":[]}', b"3\n0\n")
        self.check(["-c", ".rows | length"],
                   b'{"rows":[1,2],"unused":"bad\\q"}', status=5)
        self.check(["-c", "sum"], b'[1,2]\n[3,4,]', b"3\n", status=5)
        self.check(["-c", "map(.x) | add"], b'[{"x":1},{"x":"a"},true]', status=5)
        self.check(["-c", "sum"], b'[1,"bad"]', status=5)
        self.check(["-c", "sum"], b'[] [null] [1,null,2] {"a":4,"b":6,"a":2}', b"0\n0\n3\n8\n")
        self.check(["-c", "add"], b'[] ["a","b"] [{"a":0},{"a":1}]', b'null\n"ab"\n{"a":1}\n')
        self.check(["-c", "length"], b'{"foo":1,b"foo":2,1:4,1.0:5} true', b'2\n', status=5)
        self.check(["-ce", "add"], b'[]', b'null\n', status=1, quiet=True)

    def test_streaming_slurp_and_fallbacks(self):
        data = b'{"usage":{"tokens":2}}\n{"usage":null}\n{"usage":{"tokens":6}}\n'
        self.check(["-cs", "length"], data, b'3\n')
        self.check(["-cs", "map(.usage.tokens // 0) | sum"], data, b'8\n')
        self.check(["-cs", "reduce .[] as $v (10; . + ($v.usage.tokens // 0))"], data, b'18\n')
        self.check(["-cs", "length"], data + b'[1,]', status=5)
        self.check(["-cs", "sum"], b'', b'0\n')
        self.check(["-cs", "length"], b'', b'0\n')
        self.check(["-cs", ".[1].rows | length"], b'0 {"rows":[1,2]}', b'2\n')
        self.check(["-nc", "sum(inputs | .usage.tokens)"], data, b'8\n')
        self.check(["-c", "def sum: 42; .rows | sum"], b'{"rows":[1,2]}', b'42\n')
        self.check(["-c", "map(.n?) | add"], b'[{"n":1},true,{"n":2}]', b'3\n')
        self.check(["-c", "reduce .[] as $x (0; . + $x, . - $x)"], b'[2]', b'2\n-2\n')
        self.check(["-c", "reduce .values[] as $x (.seed; . + $x)"],
                   b'{"seed":8,"values":[1,2]}', b'11\n')
        self.check(["-c", "map(input) | add"], b'[1,2]\n3\n4\n', b'7\n')
        self.check(["-c", "--stream", "length"], b'[0,1]', b'2\n2\n1\n')

    def test_streaming_string_length(self):
        # Split multi-byte scalars, raw invalid bytes and escaped surrogate
        # pairs at the reader and the decoder's independent chunk boundaries.
        for n in range(8186, 8197):
            for suffix in ["雪😀".encode(), b"\xf0\x90\x80\xff", b"\xe4\xb8"]:
                text = b"x" * n + suffix + b"\\uD83D\\uDE00\\n"
                want = n + len(suffix.decode("utf-8", errors="replace")) + 2
                self.check(["-c", "length"], b'"' + text + b'"', f"{want}\n".encode())
        self.check(["-c", ".prompt | length"], b'{"prompt":"' + b"a" * 16384 + b'\\q"}', status=5)

    def test_projected_events_validate_skipped_strings(self):
        prefix = b'{"skip":"' + b'x' * 65537
        good = prefix + b'","usage":{"total":5}}\n'
        bad = prefix + b'\\q","usage":{"total":8}}\n'
        query = 'select(length == 2 and .[0] == $path) | .[1]'
        flags = ["-c", "--argjson", "path", '["usage","total"]', query]
        self.check(["--stream", *flags], good + bad, b'5\n', status=5)
        self.check(["--stream-errors", *flags], bad + good, b'5\n')
        self.check(["--stream-errors", "-c", 'select(.[0] | type == "string") | .[1]'],
                   good + bad + good + bad, b'["skip"]\n["skip"]\n')
        self.check(["-ce", "--stream", 'select(length == 2 and .[0][-1] == "total") | .[1]'],
                   good + good, b'5\n5\n')
        self.check(["-ce", "--stream", 'select(.[0] == ["absent"]) | .[1]'], good, status=4, quiet=True)

    def test_projected_event_lengths_and_close_events(self):
        text = b'x' * 8186 + '雪'.encode() + b'\\n\\uD83D\\uDE00'
        data = b'{"s":"' + text + b'","s":"other","a":[{}]}'
        self.check(["-c", "--stream", '.[1] | length'], data, b'8189\n5\n0\n0\n0\n')
        self.check(["-c", "--stream", '.[0] | length'], data, b'1\n1\n2\n2\n1\n')
        self.check(["-c", "--stream", 'select(.[0] == ["s"]) | .[1]'], data,
                   b'"' + b'x' * 8186 + '雪\\n😀'.encode() + b'"\n"other"\n')
        self.check(["-c", "--stream-errors", '.[1] | length'], b'"abc" true\n123', b'3\n', status=5)
        self.check(["-c", "--stream", 'select(length == 1) | .[1]'], data, b'null\nnull\n')

    def test_max_groups_after_growth_and_equivalent_keys(self):
        items = [str(i) for i in range(32)] + [str(i) for i in range(200, 31, -1)]
        items += [f"{i}.0" for i in range(201)]
        data = ("\n".join(items) + "\n").encode()
        for q, answer in [("unique_by(.) | length", 201), ("group_by(.) | length", 201),
                          ("group_by(.) | map(length) | add", 402),
                          ("group_by(.) | map(max_by(.)) | length", 201)]:
            flags = ["-cs", "--max-groups", "201", q]
            self.check(flags, data, f"{answer}\n".encode())
            self.check(flags, data + b"201\n", status=5)

    def test_max_groups_limit_and_index_transition(self):
        data = b'{"k":1,"seq":1}\n{"k":2,"seq":2}\n{"k":1,"seq":3}\n{"k":2,"seq":2}\n'
        flags = ["-cs", "--max-groups", "2"]
        for query, expected in [
            ("group_by(.k) | map(max_by(.seq) | .seq)", b"[3,2]\n"),
            ("group_by(.k) | map(length) | add", b"4\n"),
            ("group_by(.k) | length", b"2\n"),
            ("unique_by(.k) | length", b"2\n"),
        ]:
            self.check([*flags, query], data, expected)
            self.check([*flags, query], data + b'{"k":3}', status=5)
            self.check([*flags, query], b'{"k":1} {"k":2} {"k":3}', status=5)
        count = "group_by(.k) | length"
        self.check(["-cs", "--max-groups", "0", count], b"", b"0\n")
        self.check(["-cs", "--max-groups", "0", count], data, status=5)
        self.check(["-cs", "--max-groups", "-1", count], data, status=2)
        self.check([*flags, "group_by(.k)"], data, status=2)
        self.check(["--max-groups", "2", count], b"[]", status=2)

    def test_json_stream_events(self):
        data = b'{"a":1,"a":[true,{},[[]],null],"b":"ok"}\n[] {} 42'
        events = (b'[["a"],1]\n[["a",0],true]\n[["a",1],{}]\n[["a",2,0],[]]\n'
                  b'[["a",2,0]]\n[["a",3],null]\n[["a",3]]\n[["b"],"ok"]\n'
                  b'[["b"]]\n[[],[]]\n[[],{}]\n[[],42]\n')
        for flags in [["--stream"], ["--stream-errors"], ["--stream-errors", "--stream"]]:
            self.check(["-c", *flags, "."], data, events)
        self.check(["-nc", "--stream", "input, inputs"], data, events)
        self.check(["--stream", "-cs", "."], data,
                   b"[" + b",".join(events.splitlines()) + b"]\n")
        self.check(["--stream", "-c", "select(.[0] == [\"b\"] and length == 2) | .[1]"],
                   data, b'"ok"\n')
        self.check(["--stream", "-c"], b" \r\n")
        self.check(["--stream", "-cR"], b"[1]\n", b'"[1]"\n')
        self.check(["--stream", "--from", "yaml", "."], b"a: 1", status=2)
        self.check(["--stream", "-c", "first(.)"], b'[' * 513 + b']' * 513, status=5)

    def test_json_stream_long_escaped_strings_at_different_offsets(self):
        values = [b'head\\n' + b'v' * n + b'\\uD83D\\uDE00' for n in
                  (1023, 4096, 8182, 8191, 8192, 8193, 16384, 65537)]
        data = b"".join(b'{"text":"' + v + b'"}\n' for v in values)
        want = b"".join(b'"' + v.replace(b'\\uD83D\\uDE00', "😀".encode()) + b'"\n' for v in values)
        query = 'select(length == 2 and .[0] == ["text"]) | .[1]'
        self.check(["--stream", "-c", query], data, want)
        bad = b'{"text":"' + b'z' * 16385 + b'\\q"}\n'
        self.check(["--stream", "-c", query], data + bad, want, status=5)
        self.check(["--stream-errors", "-c", query], bad + data, want)

    def test_json_stream_error_paths_and_recovery(self):
        for data, expected in [
            (b'[1,2', b'[[0],1]\n["Unfinished JSON term at EOF at line 1, column 4",[1]]\n'),
            (b'{"a":1,}', b'[["a"],1]\n["Expected another key:value pair at line 1, column 8",[null]]\n'),
            (b'{"k": }', b'["Missing value in key:value pair at line 1, column 7",["k"]]\n'),
            (b'["a",n]', b'[[0],"a"]\n["Invalid numeric literal at line 1, column 7",[1]]\n'),
            (b'{"x":[1,]}', b'[["x",0],1]\n["Expected another array element at line 1, column 9",["x",1]]\n'),
            (b'{"x":bad}\n3\n[4,]\n[]', b'["Invalid numeric literal at line 1, column 9",["x"]]\n'
             b'[[],3]\n[[0],4]\n["Expected another array element at line 3, column 4",[1]]\n[[],[]]\n'),
        ]:
            self.check(["--stream-errors", "-c", "."], data, expected)
        self.check(["--stream", "-c", "."], b'[1,]\n2', b"[[0],1]\n", status=5)
        self.check(["--stream-errors", "-nc", "inputs | select(.[0] | type == \"string\")"],
                   b'{"a":1}\n[1e]\n2', b'["Invalid numeric literal at line 2, column 4",[0]]\n')

    def test_static_scope_before_input(self):
        self.check(["-c", "1 as $x | label $x | $x, break $x, 3"], b"null", b"1\n")
        self.check(["-c", "def f(g): g; def f: 42; f(f)"], b"null", b"42\n")
        self.check(["-c", "--argjson", "x", "4", "$x as $x | $x, $ARGS.named.x"], b"null", b"4\n4\n")
        for query, diagnostic in [
            ("label $x | $x", b"undefined variable: $x"),
            ("1 as $x | break $x", b"undefined label: $x"),
            ("$x as $x | $x", b"undefined variable: $x"),
            ("(1 as $x | $x),$x", b"undefined variable: $x"),
            ("def f: .; f(1)", b"undefined filter: f/1"),
            ("def f(g): g; g", b"undefined filter: g/0"),
            ("def f($x): $x; $x", b"undefined variable: $x"),
        ]:
            # Wait with the writer open. A read of even one byte would block.
            with self.subTest(query=query), subprocess.Popen(
                [self.program, "-c", query], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            ) as proc:
                try:
                    self.assertEqual(proc.wait(timeout=5), 3)
                    self.assertEqual(proc.stdout.read(), b"")
                    self.assertIn(diagnostic, proc.stderr.read())
                finally:
                    if proc.poll() is None:
                        proc.kill()

    def test_json_stream_can_stop_with_stdin_open(self):
        for flag, data, expected in [
            ("--stream", b'{"messages":[{"role":"user",', b'[["messages",0,"role"],"user"]\n'),
            ("--stream-errors", b'[oops,', b'["Invalid numeric literal at line 1, column 6",[0]]\n'),
        ]:
            with self.subTest(flag=flag), subprocess.Popen(
                [self.program, flag, "-nc", "first(inputs)"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            ) as proc:
                try:
                    proc.stdin.write(data)
                    proc.stdin.flush()
                    self.assertEqual(proc.wait(timeout=5), 0)
                    self.assertEqual(proc.stdout.read(), expected)
                    self.assertEqual(proc.stderr.read(), b"")
                finally:
                    if proc.poll() is None:
                        proc.kill()

    def test_fromjson_reports_offsets_within_each_input_string(self):
        records = '{"ok":"雪"}\n# 注意\n"雪\\q"\n'.encode()
        q = '[try fromjson catch (split(" as JSON: ")[-1])]'
        self.check(["-Rsc", q], records,
                   '[{"ok":"雪"},"byte offset 28: invalid escape character q"]\n'.encode())
        self.check(["-Rc", q], records,
                   '[{"ok":"雪"}]\n[]\n["byte offset 6: invalid escape character q"]\n'.encode())
        regular = subprocess.run([self.program, "-c", "."], input=records,
                                 capture_output=True, timeout=10)
        self.assertEqual(regular.returncode, 5)
        self.assertEqual(regular.stdout, '{"ok":"雪"}\n'.encode())
        self.assertIn(b"line 3: invalid string escape at byte 5", regular.stderr)

    def test_empty_raw0_file_and_empty_records_are_distinct(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "events")
            for data, expected in [(b"", b"[]\n"), (b"\0", b'[""]\n'),
                                   (b"\0\0", b'["",""]\n'), (b"x\0", b'["x"]\n')]:
                path.write_bytes(data)
                self.check(["--raw-input0", "-cs", ".", path], expected=expected)
                self.check(["--raw-input0", "-cs", "."], data, expected)

    def test_raw_unicode_transform_boundaries(self):
        raw = b"\xffA" + "雪".encode() + b"z\xf0\x9f"
        for count in [1, 21, 22, 43, 65, 4097]:
            pad = "\u3000".encode() * count
            self.check(["-Rsr", "trim | ascii_upcase"], pad + raw + pad, raw.upper() + b"\n")
            self.check(["-Rsr", "explode | implode"], raw + pad, raw + pad + b"\n")
        self.check(["-c", ".[] | implode"], b'[[65],[55296],[66]]', b'"A"\n', status=5)

    def test_raw_concatenation_recovers_utf8(self):
        self.check(["-Rsc", r'split("|") | add as $p | "é" | test($p)'],
                   b"\xc3|\xa9", b"true\n")
        self.check(["-Rsc", r'split("|") | add(.[]) | explode'],
                   b"\xf0|\x9f\xa4|\x96|\xff", b"[129302,-255]\n")
        self.check(["-c", '.[] | join("")'], b'[[1,2],false,["c"]]', b'"12"\n', status=5)

    def test_numeric_input_buffer_and_document_boundaries(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "numbers.json")
            for size in (4096, 8192, 16384):
                path.write_bytes(b"42".rjust(size))
                self.check(["-nc", "--slurpfile", "a", path, "$a"], expected=b"[42]\n")
                for token in (b"-9223372036854775808", b"9223372036854775808", b"1.25e+09"):
                    for cut in (1, len(token) - 1, len(token)):
                        path.write_bytes(b" " * (size - cut) + token + b" 5")
                        self.check(["-c", ".", path], expected=token + b"\n5\n")
            for pad in (0, 8189, 16384):
                data = b" " * pad + b"[\n5] [1e+]"
                proc = subprocess.run([self.program, "-c", "."], input=data,
                                      capture_output=True, timeout=10)
                self.assertEqual(proc.returncode, 5)
                self.assertEqual(proc.stdout, b"[5]\n")
                self.assertEqual(proc.stderr, b"Error: input starting at line 2: expected digit at byte 7\n")

    def test_conversion_error_consumes_only_the_failed_input(self):
        self.check(["-nc", "[[try (inputs|toboolean) catch input],[inputs]]"],
                   b'"false" "x" 1 2', b"[[false,1],[2]]\n")

    def test_raw_record_boundaries(self):
        for size in (8191, 8192, 8193):
            payload = b"x" * size
            data = b'["ok","' + payload + b'","",123,"end"]'
            for flag, sep in [("-r", b"\n"), ("-j", b""), ("--raw-output0", b"\0")]:
                self.check([flag, ".[]"], data, sep.join([b"ok", payload, b"", b"123", b"end", b""]))
            self.check(["--raw-output0", ".[]"], b'["ok","' + payload + b'\\u0000"]',
                       b"ok\0", status=2)

    def test_sorted_output_with_index_updates(self):
        for size in (31, 32, 33, 128):
            pairs = [f'"k{i:03}":{i}' for i in range(size)]
            pairs[1] = '"k001":-1'
            data = ("{" + ",".join(reversed(pairs)) + ',"k001":1}').encode()
            pairs[1] = '"k001":1'
            self.check(["-cS", "."], data, ("{" + ",".join(pairs) + "}\n").encode())
            self.check(["-c", "."], data, ("{" + ",".join(reversed(pairs)) + "}\n").encode())
            self.check(["-cS", "del(.k000) | .k001 = 1"], data,
                       ("{" + ",".join(pairs[1:]) + "}\n").encode())
        self.check(["-nS", "--to", "yaml", "{z:1,a:2}"], expected=b"---\na: 2\nz: 1\n...\n")

    def test_raw_inputs(self):
        self.check(["-R"], b'a\r\n\n\xff', b'"a"\n""\n"\xff"\n')
        self.check(["-Rs"], b'a\r\n\nb\n', b'"a\\r\\n\\nb\\n"\n')
        self.check(["-Rs"], b'', b'""\n')
        self.check(["--raw-input0", "--raw-output0"], b'a\nb\0\0c', b'a\nb\0\0c\0')
        self.check(["--from", "raw0", "-cs"], b'a\0b\0', b'["a","b"]\n')
        self.check(["--raw-output0"], b'"a\\u0000b"', status=2)

    def test_string_interpolation(self):
        self.check(["-Rr", r'"a\(.)b"'], b'\xff', b'a\xffb\n')
        self.check(["-Rr", r'@html "<p>\(.)</p>"'], b'\xff&', b'<p>\xff&amp;</p>\n')
        self.check(["-nc", r'def tostring: "X"; [tostring, "\(1)", "\(true)"]'],
                   expected=b'["X","1","true"]\n')
        self.check(["-nc", r'def @f: .; [@f "\(1)", @f "\(1)\(2)", @f "a\(null)b"]'],
                   expected=b'[1,3,"ab"]\n')
        self.check(["-n", r'def @f: .; @f "a\(1)"'], status=5)

    def test_formatter_scope_and_generator_prefixes(self):
        self.check(["-nc", r'def @html: .; [@html "\(1)\(2)", @html "\([1])\([2])"]'],
                   expected=b'[3,[1,2]]\n')
        self.check(["-c", r'[@html "<\(.[])-\(1,2)>"]'], b'["&","<"]',
                   b'["<&amp;-1>","<&amp;-2>","<&lt;-1>","<&lt;-2>"]\n')
        self.check(["-n", r'@missing "\(1)"'], status=3)

    def test_fold_stops_reading_when_the_consumer_finishes(self):
        for step in ('.[$k] = ', '.[$k] //= ', '. + '):
            start = '0' if step == '. + ' else '{}'
            expected = b'[1]' if start == '0' else b'[{"a":1}]'
            for rhs in ('def opt: input,input,error(input); opt',
                        'range(0;3) | input', 'limit(3;inputs)'):
                expr = f'[[try first(reduce "a" as $k ({start}; {step}({rhs}))) catch .],[inputs]]'
                with self.subTest(expr=expr):
                    self.check(["-nc", expr], b'1 2 3 4', b'[' + expected + b',[2,3,4]]\n')
        data = " ".join(map(str, range(1, 91))).encode()
        self.check(["-nc", '[first(reduce range(40) as $k (0; . + (def opt: input,input; opt))), input]'],
                   data, b'[820,41]\n')
        self.check(["-nc", '[first(reduce [1] as [$k] (0; . + (range(2)|input))), input]'],
                   data, b'[1,2]\n')
        self.check(["-nc", 'def key: "a"; [0] | [limit(2; reduce (.[0:1][]) as $k '
                   '({}; .[key] = (def key: input; def opt: key,key; opt))), input]'],
                   data, b'[{"a":1},{"a":2},3]\n')

    def test_default_input_order(self):
        self.check(["-nc", '[[({} | .[input,input] //= 9)],[inputs]]'],
                   b'"a" "b" "c" "d"', b'[[{"a":9,"b":9}],["c","d"]]\n')
        self.check(["-nc", '[[try (input | (.a,.b) //= (input,error(input),input)) catch .],[inputs]]'],
                   b'{"a":0,"b":false} 1 "bad" 3', b'[[{"a":0,"b":1},"bad"],[3]]\n')
        self.check(["-nc", '[first((input,input,input) // error("late")),input,((false,null) // (input,false)),input]'],
                   b'false true 42 43 44', b'[true,42,43,false,44]\n')

    def test_input_cursor(self):
        self.check(["-c", "[.,input]"], b'0 1\n2 3', b'[0,1]\n[2,3]\n')
        self.check(["-nc", "[.,inputs]"], b'0 1\n2 3', b'[null,0,1,2,3]\n')
        self.check(["-nc", "input"], b'1\n{broken', b'1\n')
        self.check(["-cs"], b'false 2 {"a":1}', b'[false,2,{"a":1}]\n')
        self.check(["-cs"], b'', b'[]\n')
        self.check(["-e"], status=4, quiet=True)
        self.check(["-e"], b'true false', b'true\nfalse\n', 1, quiet=True)

    def test_quiet_exit_status_rejects_stderr(self):
        for status, output in [(1, b"false\n"), (4, b"")]:
            result = subprocess.CompletedProcess(["-e"], status, output, b"Error: unwanted diagnostic\n")
            with self.subTest(status=status), patch.object(subprocess, "run", return_value=result):
                # Use a separate case so check's subTest propagates the expected failure.
                with self.assertRaises(AssertionError):
                    Flags().check(["-e"], expected=output, status=status, quiet=True)

    def test_null_input_and_slurp_per_file(self):
        reduce = "reduce inputs as $n (0; . + $n)"
        with tempfile.TemporaryDirectory() as directory:
            first, second = Path(directory, "first.json"), Path(directory, "second.json")
            first.write_bytes(b"11")
            second.write_bytes(b"22")
            self.check(["-nc", reduce, first, second], expected=b"11\n22\n")
            self.check(["-c", ".", first, second], expected=b"11\n22\n")
            self.check(["-nc", reduce], b"11\n22\n", b"33\n")

            first, second = first.with_suffix(".toml"), second.with_suffix(".toml")
            first.write_bytes(b"a = 1\n")
            second.write_bytes(b"a = 2\n")
            self.check(["-cs", ".", first, second], expected=b'{"a":1}\n{"a":2}\n')
        self.check(["-cs", "--from", "toml", "."], b"a = 1\n", b'{"a":1}\n')
        self.check(["-cs", "--from", "toml", "[.]"], b"a = 1\n", b'[{"a":1}]\n')
        self.check(["-cs", "--from", "yaml", "."], b"a: 1\n", b'[{"a":1}]\n')

    def test_exit_status_across_files(self):
        with tempfile.TemporaryDirectory() as directory:
            a, b = Path(directory, "a.json"), Path(directory, "b.json")
            args = ["-ec", 'select(type == "boolean")', a, b]
            a.write_bytes(b'true')
            b.write_bytes(b'')
            self.check(args, expected=b'true\n')
            a.write_bytes(b'false')
            b.write_bytes(b'1')
            self.check(args, expected=b'false\n', status=1, quiet=True)
            b.write_bytes(b'true')
            self.check(args, expected=b'false\ntrue\n')
            a.write_bytes(b'')
            b.write_bytes(b'1')
            self.check(args, status=4, quiet=True)

    def test_exit_status_counts_zero_byte_strings_across_files(self):
        # A raw empty string and a filtered input both write zero bytes.
        values = {0: (b'""\n', b""), 1: (b"false\n", b"false"), 4: (b"0\n", b"")}
        for first, row in [(0, (0, 1, 0)), (1, (0, 1, 1)), (4, (0, 1, 4))]:
            for second, status in zip((0, 1, 4), row):
                with self.subTest(first=first, second=second), tempfile.TemporaryDirectory() as tmp:
                    a, b, out = (Path(tmp, name) for name in ("a.json", "b.json", "out.json"))
                    a.write_bytes(values[first][0])
                    b.write_bytes(values[second][0])
                    out.write_bytes(b"old")
                    args = ["select(. != 0)", a, b]
                    left, right = values[first][1], values[second][1]
                    self.check(["-rje", *args], expected=left + right, status=status, quiet=True)
                    self.check(["-rje", "-o", out, *args], status=status, quiet=True)
                    self.assertEqual(out.read_bytes(), left + right)
                    self.check(["-rje", "-i", *args], status=status, quiet=True)
                    self.assertEqual((a.read_bytes(), b.read_bytes()), (left, right))

    def test_exit_status_distinguishes_empty_files_from_failures(self):
        query = "if . == 1 then halt(4) else . end"
        for data, status in [(b"", 1), (b"1\n", 4), (b"[\n", 5)]:
            with self.subTest(data=data), tempfile.TemporaryDirectory() as tmp:
                a, b = Path(tmp, "a.json"), Path(tmp, "b.json")
                a.write_bytes(b"false\n")
                b.write_bytes(data)
                self.check(["-rje", "-i", query, a, b], status=status, quiet=status != 5)
                self.assertEqual((a.read_bytes(), b.read_bytes()), (b"false", data))

    def test_update_target_break_skips_the_updater(self):
        query = "(label $o | 1, ((break $o) |= input), 2), input"
        self.check(["-nce", query], b"4\n5\n", b"1\n4\n")
        query = "(label $o | 1, ((break $o) = input), 2), input"
        self.check(["-nce", query], b"4\n5\n", b"1\n5\n")
        query = "if .skip then . else (.v |= . + 1) end"
        self.check(["-ce", query], b'{"skip":true,"v":0}\n{"v":1}\n',
                   b'{"skip":true,"v":0}\n{"v":2}\n')

    def test_update_target_break_and_file_replacement(self):
        for flags, target in [(["-ice"], "in.json"), (["-ce", "-o", "out.json"], "out.json")]:
            for expr, status, stderr in [
                ("break $out", 4, b""),
                ('error("stop")', 5, b'Error: in.json: "stop"\n'),
            ]:
                with self.subTest(flags=flags, expr=expr), tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    files = {"in.json": b"0\n", "out.json": b"9\n"}
                    for name, data in files.items():
                        (root / name).write_bytes(data)
                    query = f"label $out | (({expr}) |= 3)"
                    p = subprocess.run([self.program, *flags, query, "in.json"], cwd=root,
                                       input=b"", capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (status, b"", stderr))
                    if status == 4:
                        files[target] = b""
                    self.assertEqual({f.name: f.read_bytes() for f in root.iterdir()}, files)

    def test_exit_status_with_file_replacement(self):
        def check(args, status, expected):
            p = subprocess.run([self.program, *args], input=b"", capture_output=True, timeout=10)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (status, b"", b""))
            self.assertEqual({f.name: f.read_bytes() for f in root.iterdir()}, expected)

        for order in [("a.json", "b.json"), ("b.json", "a.json"), ("b.json",)]:
            with self.subTest(order=order), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                paths = [root / name for name in order]
                for path in paths:
                    path.write_bytes(b"2" if path.name == "a.json" else b"1")
                expected = {"b.json": b""}
                if "a.json" in order:
                    expected["a.json"] = b"2\n"
                check(["-cei", "select(.>1)", *paths], 0 if len(paths) == 2 else 4, expected)

        for query, status, result in [("true,false", 1, b"true\nfalse\n"),
                                      ("null", 1, b"null\n"), ("empty", 4, b"")]:
            with self.subTest(query=query), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                src, dst = root / "in.json", root / "out.json"
                src.write_bytes(b"1\n")
                dst.write_bytes(b"old\n")
                check(["-ceo", dst, query, src], status, {src.name: b"1\n", dst.name: result})

    def test_bindings(self):
        self.check(["-nc", "--args", "--arg", "x", "a", "$ARGS", "1", "--", "--arg"],
                   expected=b'{"positional":["1","--arg"],"named":{"x":"a"}}\n')
        self.check(["-nc", "--argjson", "x", "[3,4]", "[$ENV.RJ_TEST,$x[1]]"],
                   expected=b'["value",4]\n')
        self.check(["-n", "--argjson", "bad", "["], status=5)
        self.check(["-n", "--arg"], status=2)
        self.check(["--from", "wrong"], status=2)
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory) / "data"
            data.write_bytes(bytes(range(256)))
            self.check(["-nj", "--rawfile", "x", data, "$x"], expected=data.read_bytes())
            data.write_bytes(b'1\n"two"\n')
            self.check(["-nc", "--slurpfile", "x", data, "$x"], expected=b'[1,"two"]\n')
            self.check(["-cs", ".", data, data], expected=b'[1,"two"]\n' * 2)

    def test_filter_word_boundaries(self):
        self.check(["-n", "def def_x: 7; def_x"], expected=b"7\n")
        self.check(["-n", "def def7: 9; def7-2"], expected=b"7\n")
        self.check(["-n", "def foo::bar_x: 8; foo::bar_x"], expected=b"8\n")
        bad = subprocess.run([self.program, "--json-errors", "-n", "a::"],
                             input=b"", capture_output=True, timeout=10)
        self.assertEqual((bad.returncode, bad.stdout), (3, b""))
        error = json.loads(bad.stderr)
        self.assertEqual((error["code"], error["byte"], error["message"]),
                         ("invalid_filter", 3, "expected a qualified name at byte 3"))

    def test_module_declaration_order(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "lib.jq").write_text("def old: length; def length: 42;")
            self.check(["-c", "-L", root, 'import "lib" as m; [m::old,m::length]'],
                       b'[7]', b'[1,42]\n')

            (root / "base.jq").write_text("def value: 1; def adjust($x): $x + 1;")
            (root / "lib.jq").write_text(
                'include "base"; def old: [value, adjust(2)]; '
                'def value: 42; '
                'def adjust($x): if $x == 0 then 0 else 2 + adjust($x - 1) end; '
                'def both: [old, value, adjust(3)];'
            )
            self.check(["-nc", "-L", root, 'import "lib" as m; m::both'],
                       expected=b'[[1,3],42,6]\n')

            (root / "lib.jq").write_text("def early: later; def later: 1;")
            self.check(["-n", "-L", root, 'import "lib" as m; m::early'], status=3)

    def test_pattern_key_uses_import_before_shadowing(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "key.json").write_text('"old"')
            self.check(["-nc", "-L", directory, 'import "key" as $k; '
                        '{a:["new"],old:0,new:1} as {a:$k,($k[0]):$v} | [$k,$v]'],
                       expected=b'[["new"],0]\n')

    def test_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "lib").mkdir()
            (root / "lib/numbers.json").write_text("1\n2\n")
            (root / "lib/inner.jq").write_text('import "numbers" as $n {search:"."}; def nums: $n;')
            (root / "outer.jq").write_text('import "inner" as i {search:"lib"}; def nums: i::nums;')
            script = root / "example.jq"
            script.write_text('include "outer"; import "outer" as o; [nums,o::nums]')
            self.check(["-ncf", "-L", root, script], expected=b'[[1,2],[1,2]]\n')
            self.check(["-n", "-L", root, 'include "missing"; .'], status=3)
            (root / "outer.jq").write_text('include "outer";')
            self.check(["-n", "-L", root, 'include "outer"; .'], status=3)

    def test_file_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            src = Path(directory) / "data.json"
            dst = Path(directory) / "out.json"
            src.write_bytes(b'1\n2\n')
            src.chmod(0o640)
            self.check(["-i", ".+1", src])
            self.assertEqual(src.read_bytes(), b'2\n3\n')
            self.assertEqual(src.stat().st_mode & 0o777, 0o640)
            self.check(["-i", '.,error("stop")', src], status=5)
            self.assertEqual(src.read_bytes(), b'2\n3\n')
            self.check(["-co", dst, ".", src])
            self.assertEqual(dst.read_bytes(), src.read_bytes())
            self.assertEqual(set(src.parent.iterdir()), {src, dst})

    def test_invalid_signed_regex_escape_does_not_replace_files(self):
        query = r'gsub("\\x{+41}";"X")'
        self.check(["-c", query], b'"ID-A-42"\n', status=5)
        self.check(["-c", r'gsub("\\x{41}";"X")'], b'"ID-A-42"\n', b'"ID-X-42"\n')
        with tempfile.TemporaryDirectory() as directory:
            src = Path(directory) / "source.json"
            dst = Path(directory) / "dest.json"
            original = b'"ID-A-42"\n'
            src.write_bytes(original)
            dst.write_bytes(b"old\n")
            self.check(["-ci", query, src], status=5)
            self.assertEqual(src.read_bytes(), original)
            self.check(["-co", dst, query, src], status=5)
            self.assertEqual(src.read_bytes(), original)
            self.assertEqual(dst.read_bytes(), b"old\n")

            missing = Path(directory) / "missing.json"
            self.check(["-co", missing, query, src], status=5)
            self.assertFalse(missing.exists())
            self.assertEqual(set(src.parent.iterdir()), {src, dst})

    def test_record_boundaries(self):
        self.check(["--to", "raw0"], b'"hi" 0 null', b'hi\0000\0null\0')
        self.check(["-n", "--to", "raw0", "[0,255] | tobytes"], status=2)
        self.check(["-c", "input_filename"], b"1", b'"<stdin>"\n')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.json"
            path.write_bytes(b"1\n2\n")
            self.check(["-r", "input_filename", path], expected=(str(path) + "\n").encode() * 2)
            self.check(["-nr", "input_filename", path], expected=(str(path) + "\n").encode())

    def test_output_file(self):
        with tempfile.TemporaryDirectory() as directory:
            src = Path(directory) / "source.json"
            dst = Path(directory) / "dest.json"
            src.write_bytes(b'1\n')
            src.chmod(0o640)
            dst.write_bytes(b'old')
            dst.chmod(0o644)

            def check_source():
                self.assertEqual(src.read_bytes(), b'1\n')
                self.assertEqual(src.stat().st_mode & 0o7777, 0o640)
                self.assertEqual(set(src.parent.iterdir()), {src, dst})

            self.check(["--output", dst, '.,error("stop")', src], status=5)
            check_source()
            self.assertEqual(dst.read_bytes(), b'old')
            self.assertEqual(dst.stat().st_mode & 0o777, 0o644)
            self.check(["-o", dst, ".+1", src])
            check_source()
            self.assertEqual(dst.read_bytes(), b'2\n')
            self.assertEqual(dst.stat().st_mode & 0o777, 0o600)
            self.check(["-io", dst, ".+2", src])
            self.assertEqual(src.read_bytes(), b'3\n')
            self.assertEqual(src.stat().st_mode & 0o777, 0o640)
            self.assertEqual(dst.read_bytes(), b'')
            self.check(["-io", dst, "."], b'4\n')
            self.assertEqual(dst.read_bytes(), b'4\n')
            self.assertEqual(set(src.parent.iterdir()), {src, dst})

    def test_cbor_widths(self):
        values = b"[0,23,24,255,256,65535,65536,4294967295,4294967296]"
        encoded = bytes.fromhex("890017181818ff19010019ffff1a000100001affffffff1b0000000100000000")
        self.check(["--to", "cbor"], values, encoded)
        self.check(["--from", "cbor", "-c"], encoded, values + b"\n")
        self.check(["--to", "cbor"], b"[1.5,0.0,-0.0]", bytes.fromhex("83f93e00f90000f98000"))
        self.check(["--from", "cbor", "-c"], bytes.fromhex("9f01029f03ffff7f627374647265616dff"),
                   b'[1,2,[3]]\n"stream"\n')
        for damaged in ["1c", "1d", "1e", "ff", "19ff", "81", "a101", "9bffffffffffffffff"]:
            self.check(["--from", "cbor"], bytes.fromhex(damaged), status=5)

    def test_cbor_map_equivalent_keys_across_batches(self):
        pairs = b"".join(bytes([0x18, i, 0x18, i]) for i in range(24, 168))
        # Half-precision 32.0 overwrites integer 32. Text and binary t share a key.
        pairs += bytes.fromhex("f95000 09 6174 01 4174 02")
        query = "[length,.[32],.[167],.t,keys_unsorted[8],keys_unsorted[-1]]"
        for data in (b"\xb8\x93" + pairs, b"\xbf" + pairs + b"\xff"):
            self.check(["--from", "cbor", "-c", query], data, b'[145,9,167,2,32,"t"]\n')

    def test_cbor_preserves_raw_map_keys(self):
        source = b'{"%FF":1,"%FE":2}'
        raw_keys = "with_entries(.key |= @urid)"
        byte_keys = "with_entries(.key |= (@urid | tobytes))"
        encoded = bytes.fromhex("a241ff0141fe02")
        readback = ("[length,(keys_unsorted|map(tobytes)),"
                    ".[([255]|tobytes)],.[([254]|tobytes)]]")

        self.check(["--to", "cbor", raw_keys], source, encoded)
        self.check(["--to", "cbor", byte_keys], source, encoded)
        self.check(["--from", "cbor", "-c", readback], encoded,
                   b'[2,[b"\\xff",b"\\xfe"],1,2]\n')

        compound = '{([("%FF"|@urid)]):1,([("%FE"|@urid)]):2}'
        self.check(["-nc", "--to", "cbor", compound],
                   expected=bytes.fromhex("a28141ff018141fe02"))
        nested = '{outer:{("%FF"|@urid):1,"�":2}}'
        self.check(["-nc", "--to", "cbor", nested],
                   expected=bytes.fromhex("a1656f75746572a241ff0163efbfbd02"))

        # Raw values outside map keys keep their existing lossy text encoding.
        self.check(["-nc", "--to", "cbor", '"%FF"|@urid'],
                   expected=bytes.fromhex("63efbfbd"))

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data.json"
            output = Path(directory) / "output.cbor"

            path.write_bytes(source)
            self.check(["-i", "--from", "json", "--to", "cbor", raw_keys, path])
            self.assertEqual(path.read_bytes(), encoded)
            self.check(["--from", "cbor", "-c", readback], path.read_bytes(),
                       b'[2,[b"\\xff",b"\\xfe"],1,2]\n')

            for existing in (False, True):
                path.write_bytes(source)
                if existing:
                    output.write_bytes(b"old\n")
                elif output.exists():
                    output.unlink()
                self.check(["-o", output, "--from", "json", "--to", "cbor",
                            byte_keys, path])
                self.assertEqual(path.read_bytes(), source)
                self.assertEqual(output.read_bytes(), encoded)

    def test_cbor_simple_values(self):
        args = ["--from", "cbor", "-c"]
        self.check(args, bytes.fromhex("83f4f5f6"), b"[false,true,null]\n")
        for encoded in ("f814", "f815", "f816", "81f814", "9ff815ff", "a16161f816"):
            with self.subTest(encoded=encoded):
                self.check(args, bytes.fromhex(encoded), status=5)

    def test_yaml_zero_indent(self):
        data = b'{"outer":{"x":1},"x":2}\n[{"box":[1,{"x":3}]}]\n'
        flow = b'---\n{outer: {x: 1}, x: 2}\n...\n---\n[{box: [1, {x: 3}]}]\n...\n'
        opts = ["--to", "yaml", "--indent", "0"]
        self.check([*opts, "."], data, flow)
        self.check(["-c", *opts, "."], data, flow)
        self.check(["--from", "yaml", "-c", "."], flow, data)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "records.yaml"
            self.check(["--indent", "0", "-o", str(path), "."], data)
            self.check(["--from", "yaml", "-c", "."], path.read_bytes(), data)

        first = data.splitlines()[0]
        self.check(["--to", "yaml", "--indent", "1", "."], first,
                   b"---\nouter:\n x: 1\nx: 2\n...\n")
        self.check(["--indent", "0", "."], first, b'{\n"outer": {\n"x": 1\n},\n"x": 2\n}\n')
        self.check(["--check", *opts, "."], data)
        self.check(["--explain", *opts, "."], data,
                   b'{"file":"<stdin>","format":"json","plan":"records","streaming":true,'
                   b'"group_limits":false,"max_groups":null,"max_group_bytes":null,"spill_allowed":false}\n')

    def test_yaml_tab_indent(self):
        data = b'{"outer":{"x":1}}\n[{"items":[2,"a,\\tb"]}]\n'
        flow = (b'---\n{outer: {x: 1}}\n...\n'
                b'---\n[{items: [2, "a,\\tb"]}]\n...\n')
        block = (b'---\nouter:\n  x: 1\n...\n'
                 b'---\n-\n  items:\n    - 2\n    - "a,\\tb"\n...\n')
        self.check(["--to", "yaml", "."], data, block)
        self.check(["--to", "yaml", "-c", "--tab", "."], data, flow)
        self.check(["--from", "yaml", "-c", "."], flow, data)

        with tempfile.TemporaryDirectory() as tmp:
            for opts in (["--tab"], ["--tab", "--indent", "0"], ["--indent", "0", "--tab"]):
                self.check(["--to", "yaml", *opts, "."], data, flow)
                for name in ("records.yaml", "records.yml"):
                    path = Path(tmp) / name
                    with self.subTest(opts=opts, output=name):
                        path.write_bytes(block)
                        self.check([*opts, "-o", str(path), "."], data)
                        self.assertEqual(path.read_bytes(), flow)
                    with self.subTest(opts=opts, in_place=name):
                        path.write_bytes(block)
                        self.check(["--to", "yaml", *opts, "-i", ".", str(path)])
                        self.assertEqual(path.read_bytes(), flow)

            # A literal tab inside a plain scalar belongs to the value.
            plain = b'{"items":[{"text":"a\\tb"}]}\n'
            path = Path(tmp) / "scalar.yaml"
            self.check(["--tab", "-o", str(path), "."], plain)
            self.check(["-c", ".", str(path)], expected=plain)

    def test_yaml_standalone_root_anchor(self):
        read = ["--from", "yaml", "-c", "."]
        for prefix in (b"&root\n", b"--- &root\n", b"---\n&root # collection\n"):
            for indent in (b"", b"  "):
                for lines, expected in [
                    ([b"x: 1", b"y: 2"], b'{"x":1,"y":2}\n'),
                    ([b"- a", b"- b"], b'["a","b"]\n'),
                    ([b"base: &v", b"  n: true", b"copy: *v"], b'{"base":{"n":true},"copy":{"n":true}}\n'),
                    ([b"- &v", b"  n: 1", b"- *v"], b'[{"n":1},{"n":1}]\n'),
                ]:
                    source = prefix + b"".join(indent + line + b"\n" for line in lines)
                    with self.subTest(source=source):
                        self.check(read, source, expected)
                        self.check(["-Rsc", "fromyaml"], source, expected)
                        with tempfile.TemporaryDirectory() as tmp:
                            path = Path(tmp, "root.yaml")
                            path.write_bytes(source)
                            self.check(["-i", "--to", "yaml", ".", path])
                            self.check(read, path.read_bytes(), expected)
                            self.assertEqual(list(Path(tmp).iterdir()), [path])

        self.check(read, b"&r\nfirst\n  second\n", b'"first second"\n')
        self.check(read, b"&r\n", b"null\n")
        self.check(read, b"&r {a: &v 1, b: *v}\n", b'{"a":1,"b":1}\n')
        self.check(read, b"&r\nx: *r\n", status=5)
        self.check(read, b"&r\nx: 1\n---\n*r\n", b'{"x":1}\n', status=5)
        for prefix in (b"", b"&r\n"):
            self.check(["-c", "--from", "yaml", "length"], prefix + b"- " * 127 + b"1\n", b"1\n")
            self.check(read, prefix + b"- " * 128 + b"1\n", status=5)

    def test_yaml_root_anchor_indentation(self):
        read = ["-c", "--from", "yaml", "."]
        convert = ["-Rsc", "fromyaml"]
        for prefix, indent in [(b" &r\n", b""), (b"---\n   &r # root\n\n", b" "),
                               (b" &r\n", b" "), (b" &r\n", b"  ")]:
            for lines, expected in [
                ([b"abc"], b'"abc"\n'),
                ([b"'true'"], b'"true"\n'),
                ([b"|", b"  one", b"  two"], b'"one\\ntwo\\n"\n'),
                ([b"first", b"  second"], b'"first second"\n'),
                ([b"{x: 1}"], b'{"x":1}\n'),
                ([b"[1]"], b'[1]\n'),
                ([b"[&p 1, *p]"], b'[1,1]\n'),
                ([b"x: 1"], b'{"x":1}\n'),
                ([b"- 1"], b'[1]\n'),
            ]:
                source = prefix + b"".join(indent + line + b"\n" for line in lines)
                with self.subTest(source=source):
                    self.check(read, source, expected)
                    self.check(convert, source, expected)

        for source, expected in [
            (b"   &r\n  |2-\n    x\n", b'"  x"\n'),
            (b"---\n   &r # root\n\n  >2-\n    x\n", b'"  x"\n'),
            (b"   &r\n  !!str >2-\n    x\n    y\n", b'"  x\\n  y"\n'),
            (b"   &r\n  !!str |2-\n    x\n    y\n", b'"  x\\n  y"\n'),
            (b"   &r\n  !!str\t>2-\n    x\n    y\n", b'"  x\\n  y"\n'),
            (b"   &r\n  !!str\n  |2-\n    x\n", b'"  x"\n'),
            (b" &r\n!!str true # end\n", b'"true"\n'),
            (b'  &a\n "%x"\n', b'"%x"\n'),
            (b'  &a\n ["%x", "|x", ">x"]\n', b'["%x","|x",">x"]\n'),
            (b"  &a\n |-\n  %x\n", b'"%x"\n'),
            (b"%YAML 1.2\n---\n  &a\n plain\n", b'"plain"\n'),
            (b"  &a\n first\n%literal\n", b'"first %literal"\n'),
            (b"  &a\nx\n... # note\n", b'"x"\n'),
            (b"  &a\n!<tag:yaml.org,2002:str> false\n", b'"false"\n'),
            (b"  &a\n!<tag:yaml.org,2002:str>\nfalse\n", b'"false"\n'),
            (b"&r\n!!str # tag\nhello\n", b'"hello"\n'),
            (b" &r\n!!str # tag\n\nhello\n", b'"hello"\n'),
            (b"&r\n[---, ...]\n", b'["---","..."]\n'),
            (b"&r\n  ...\n", b'"..."\n'),
            (b"  &r\n  ---\n", b'"---"\n'),
            (b"&r\n  !!str ...\n", b'"..."\n'),
            (b"&r\n!!str ---\n", b'"---"\n'),
            (b"   &r\n  ---\nfoo\n", b'"--- foo"\n'),
            (b"&r\n  --- |\n", b'"--- |"\n'),
            (b"&r\n  ... # end\n...\n", b'"..."\n'),
            (b"&r\n...\n", b"null\n"),
            (b"&r\n---\nnext\n", b'null\n"next"\n'),
            (b" &r\nabc\n  |2-\n    test\n", b'"abc |2- test"\n'),
            (b" &r\nabc\n  [line\n", b'"abc [line"\n'),
            (b" &r\nabc\n  ?   text\n%literal\n", b'"abc ?   text %literal"\n'),
            (b" &r\nabc\n  -   - text\n", b'"abc -   - text"\n'),
            (b" &r\n>\n  \n  x\n", b'"\\nx\\n"\n'),
            (b" &r\n>2-\n   \n  x\n", b'" \\nx"\n'),
            (b" &r\nalpha#part\nsecond # end\n", b'"alpha#part second"\n'),
            (b' &r\n!!seq [1, !!map {x: ["]", "}"]}]\n', b'[1,{"x":["]","}"]}]\n'),
            (b' &r\n[&p {a: "1] [2"}, *p]\n', b'[{"a":"1] [2"},{"a":"1] [2"}]\n'),
            (b"    &r\n   alpha\n  beta\n", b'"alpha beta"\n'),
            (b" &r\n[1, [2], \"]\"]\n", b'[1,[2],"]"]\n'),
            (b' &r\n{x: {y: "}"}}\n', b'{"x":{"y":"}"}}\n'),
        ]:
            with self.subTest(source=source):
                self.check(read, source, expected)
                self.check(convert, source, expected)

        for args in (read, convert):
            for prefix in (b"&r\nabc\n  ", b" &r\nabc\n  ", b" &r\n  abc\n  ", b" &r\n  abc\n   "):
                for marker in (b"---", b"..."):
                    with self.subTest(args=args, prefix=prefix, marker=marker):
                        self.check(args, prefix + marker + b"\n", b'"abc ' + marker + b'"\n')
                        self.check(args, prefix + marker + b" more # end\n", b'"abc ' + marker + b' more"\n')
            self.check(args, b"&r\nabc\n...\n", b'"abc"\n')
            self.check(args, b"&r\nabc\n---\nnext\n", b'"abc"\n"next"\n')

        invalid = [
            (b" &r\n[1]\n[2]\n", b"unexpected YAML indentation"),
            (b" &r\nabc\nx: 1\n", b"unexpected YAML mapping"),
            (b" &r\n[1] [2]\n", b"unexpected content after YAML collection"),
            (b" &r\n{x: 1} {y: 2}\n", b"unexpected content after YAML collection"),
            (b" &r\nabc # end\nsecond\n", b"unexpected YAML content after comment"),
            (b" &r\n>\n   \n  x\n", b"invalid YAML block scalar indentation"),
            (b" &r\n!!str |\n   \n\n  x\n", b"invalid YAML block scalar indentation"),
            (b" &r\nabc\n# end\nsecond\n", b"unexpected YAML content after comment"),
            (b" &r\n!!seq [1] [2]\n", b"unexpected content after YAML collection"),
            (b" &r\n{x: [1] [2]}\n", b"unexpected content after YAML collection"),
            (b" &r\n[&v [1] [2]]\n", b"unexpected content after YAML collection"),
            (b" &r\n!!map {x: !!seq [1] [2]}\n", b"unexpected content after YAML collection"),
            (b" &r\n&p 1\n", b"duplicate YAML anchor"),
            (b" &r\n[&p &q 1]\n", b"duplicate YAML anchor"),
            (b" &r\n!!str !!seq [1]\n", b"invalid YAML node properties"),
            (b" &r\n!!seq\t[1] [2]\n", b"unexpected content after YAML collection"),
            (b" &r\n{x: y: z}\n", b"invalid YAML plain scalar"),
            (b" &r\n]abc\n", b"invalid YAML plain scalar"),
            (b"  &a\n %x\n", b"invalid YAML plain scalar"),
            (b"  &a\n%YAML 1.2\na\n", b"invalid YAML plain scalar"),
            (b"  &a\nx\n... bad\n", b"unexpected content after YAML document end"),
            (b"  &a\n !!str %x\n", b"invalid YAML plain scalar"),
            (b"  &a\n !!str\n %x\n", b"invalid YAML plain scalar"),
            (b"%YAML 1.2\n  &a\n x\n", b"expected YAML document marker after directive"),
            (b"&r\n  --- # end\nsecond\n", b"unexpected YAML content after comment"),
            (b" &r\n[1}2]\n", b"unexpected content after YAML collection"),
            (b" &r\n{x: [1}2]}\n", b"unexpected content after YAML collection"),
            (b" &r\n[*missing]\n", b"unknown YAML alias: missing"),
            (b"key: &r\n[1]\n", b"expected YAML mapping"),
        ]
        for indicator in (b"%x", b"|x", b">x"):
            for node in (b"[" + indicator + b"]", b"{key: !!str " + indicator + b"}",
                         b"[{key: [&v " + indicator + b"]}]"):
                invalid.append((b"  &a\n " + node + b"\n", b"invalid YAML plain scalar"))
        # A quote or flow opener on a continuation cannot hide a separator.
        for start in ("[", "{", '"', "'", "|", "x"):
            prefix = b" &r\nabc\n  " + start.encode()
            for tail, kept in [(b"line # end: note", "line"), (b"line\t# end", "line"),
                               (b"line#part", "line#part"), (b"a:b", "a:b")]:
                source = prefix + tail + b"\n"
                expected = json.dumps("abc " + start + kept).encode() + b"\n"
                with self.subTest(source=source):
                    self.check(read, source, expected)
                    self.check(convert, source, expected)
            for tail in (b"line: v", b"line:", b"line:\tv"):
                invalid.append((prefix + tail + b"\n", b"unexpected YAML mapping"))
            invalid.append((prefix + b"line # end\nsecond\n", b"unexpected YAML content after comment"))
        for source, error in invalid:
            for args in (read, convert):
                with self.subTest(source=source, args=args):
                    p = subprocess.run([self.program, *args], input=source, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (5, b"", b"Error: " + error + b"\n"))

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "root.yaml")
            edit = ["-i", "--to", "yaml", ".", path]
            path.write_bytes(b" &r\n[&p 1, *p]\n")
            self.check(edit)
            self.check(read, path.read_bytes(), b"[1,1]\n")
            path.write_bytes(b"  &a\n!<tag:yaml.org,2002:str>\nfalse\n")
            self.check(edit)
            self.check(read, path.read_bytes(), b'"false"\n')
            output = Path(tmp, "keep.yaml")
            output.write_bytes(b"keep\n")
            for malformed, _ in invalid:
                for args in (edit, ["-o", output, "--to", "yaml", ".", path],
                             ["-o", Path(tmp, "new.yaml"), "--to", "yaml", ".", path]):
                    with self.subTest(malformed=malformed, args=args):
                        path.write_bytes(malformed)
                        self.check(args, status=5)
                        self.assertEqual(path.read_bytes(), malformed)
                        self.assertEqual(output.read_bytes(), b"keep\n")
                        self.assertEqual(set(Path(tmp).iterdir()), {path, output})

    def test_yaml(self):
        self.check(["--from", "yaml", "-c"],
                   b'---\npeople:\n  - name: ann\n    id: 1\n  - name: lou\n    id: 2\n...\n',
                   b'{"people":[{"name":"ann","id":1},{"name":"lou","id":2}]}\n')
        self.check(["--from", "yaml", "-c"], b'anchor: &base\n  count: 1\ncopy: *base\n',
                   b'{"anchor":{"count":1},"copy":{"count":1}}\n')
        self.check(["--from", "yaml", "-c"], b'[!!str true, !!int 3, !!binary SGkh]',
                   b'["true",3,b"Hi!"]\n')
        self.check(["--from", "yaml"], b'[*undefined]', status=5)
        self.check(["--to", "yaml"], b'{"name":"yes","nested":[true,1]}',
                   b'---\nname: "yes"\nnested:\n  - true\n  - 1\n...\n')
        self.check(["--to", "yaml", "-c"], b'{"a":"#","b":"abc","c":[1,2]}',
                   b'---\n{a: "#", b: abc, c: [1, 2]}\n...\n')

    def test_tabular(self):
        self.check(["--from", "csv", "-c"], b',1,true,"true","a""b","a\nb"\r\n',
                   b'[null,1,true,"true","a\\"b","a\\nb"]\n')
        self.check(["--from", "tsv", "-c"], b'1\tfalse\tx\\ty\t\n', b'[1,false,"x\\ty",null]\n')
        self.check(["--from", "logfmt", "-c"], b'ignore a=b=c q="hello world" value=3\n',
                   b'{"b":"c","q":"hello world","value":3}\n')
        self.check(["--to", "logfmt"], b'{"a":1,"b":"hello world"}', b'a=1 b="hello world"\n')
        self.check(["--to", "csv"], b'["a,b","c",1,null]', b'"a,b","c",1,\n')
        self.check(["--to", "tsv"], b'["a\\tb","c",1,null]', b'a\\tb\tc\t1\t\n')

    def test_tagged_documents(self):
        xml = b'<a x="a&amp;b"><b/>text<![CDATA[x]]><!-- z --></a>\n'
        self.check(["--from", "xml", "--to", "xml"], xml, xml)
        self.check(["--from", "xml"], b'<a></b>', status=5)
        self.check(["--from", "toml", "-c"], b'[[rows]]\nx=1\n[[rows]]\nx=2\n',
                   b'{"rows":[{"x":1},{"x":2}]}\n')
        self.check(["--from", "toml"], b'a=9223372036854775808', status=5)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "src.toml"
            out = Path(directory) / "dest.yml"
            path.write_bytes(b'x = 7\n')
            self.check(["-o", out, ".", path])
            self.assertEqual(out.read_bytes(), b'---\nx: 7\n...\n')

    def test_option_order(self):
        self.check([".", "-f"], b"1", b"1\n")
        self.check(["-nc", "[1,2]", "--from-file"], expected=b"[1,2]\n")
        self.check(["-"], b"1", b"1\n")
        self.check(["-", "-c", ". + 1"], b"1", b"2\n")
        self.check(["--", "-"], b"1", status=3)
        self.check(["-nc", "--args", "$ARGS.positional", "-"], expected=b"[]\n")
        self.check(["-nc", "--args", "$ARGS.positional", "--", "-"], expected=b'["-"]\n')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "in.json"
            path.write_bytes(b'3')
            self.check([".", "-", path], b"2", b"3\n")
            (Path(directory) / "-").write_bytes(b"4")
            result = subprocess.run([self.program, ".", "--", "-"], input=b"5",
                                    capture_output=True, cwd=directory, timeout=10)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"4\n", b""))

    def test_lazy_parse_errors(self):
        for flags, data in [
            ([], b"bad"), (["-s"], b"1 bad"), (["--from", "toml"], b"bad"),
            (["--from", "yaml"], b"[*unknown]"), (["--from", "xml"], b"<a></b>"),
            (["-s", "--from", "yaml"], b"1\n---\n[*unknown]"),
        ]:
            args = ["-nc", *flags]
            self.check([*args, "1"], data, b"1\n")
            self.check([*args, ".,input"], data, b"null\n", 5)
            self.check([*args, 'try input catch "caught"'], data, b'"caught"\n')
            self.check([*args, 'try inputs catch "caught"'], data, b'"caught"\n')
        self.check(["-nc", "--from", "xml", "input"], b"<a/><", b'{"t":"a"}\n')
        self.check(["-nc", "--from", "yaml", "input"], b"1\n---\n[*unknown]", b"1\n")
        self.check(["-nc", "try inputs catch 0"], b"1 2 bad", b"1\n2\n0\n")
        self.check(["-nc", '(try input catch "caught"), input'], b"bad", b'"caught"\n')
        self.check(["-nc", "--from", "yaml", "1"], b"\xff", status=2)

    def test_fromjson_bytes(self):
        self.check(["-Rc", "fromjson"], b'"\xff"', b'"\xff"\n')
        self.check(["-Rc", "fromjson | explode"], b'"\xff"', b"[-255]\n")
        self.check(["-nc", "[34,255,34] | tobytes | tostring | fromjson"], expected=b'"\xff"\n')
        self.check(["-nc", "[34,255,34] | tobytes | fromjson"], status=5)

    def test_json_byte_input(self):
        self.check(["-c"], b'{"\xff":"\xfe"}', b'{"\xff":"\xfe"}\n')
        self.check(["-c"], b'["\xff",b"\xff"]', b'["\xff",b"\\xff"]\n')
        self.check(["-c"], b'# \xff\n0', b'0\n')
        self.check(["-c"], b'1 "\xfe" \xff', b'1\n"\xfe"\n', 5)
        self.check(["-c"], b'"\\xff"', status=5)
        self.check(["-c", "explode"], b'"\\u0000\\u00e9\xff"', b"[0,233,-255]\n")
        self.check(["-c", "explode"], b'"\\ud801\\udc37\xff"', b"[66615,-255]\n")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data.json"
            path.write_bytes(b'"\xff" 2')
            self.check(["-c", ".", path], expected=b'"\xff"\n2\n')
            self.check(["-nc", "--slurpfile", "x", path, "$x"], expected=b'["\xff",2]\n')
            self.check(["-nc", "-L", directory, 'import "data" as $x; $x'],
                       expected=b'["\xff",2]\n')

    def test_final_diagnostic_after_output(self):
        for flags in ([], ["--json-errors"]):
            for query, status, reason in [
                ("halt(0)", 0, None),
                ("halt(5)", 5, None),
                ('error("note")', 5, '"note"'),
                ('error("")', 5, '""'),
            ]:
                with self.subTest(flags=flags, query=query):
                    p = subprocess.run([self.program, *flags, "-nce", "0," + query],
                                       input=b"", capture_output=True, timeout=10)
                    if reason is None:
                        expected = b""
                    elif flags:
                        event = dict(kind="diagnostic", file="<stdin>", category="evaluation",
                                     message=reason, status=5)
                        expected = json.dumps(event, separators=(",", ":")).encode() + b"\n"
                    else:
                        expected = f"Error: {reason}\n".encode()
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (status, b"0\n", expected))

    def test_closed_stdout_pipe_skips_final_diagnostic(self):
        for flags in ([], ["--json-errors"]):
            with self.subTest(flags=flags):
                reader, writer = os.pipe()
                os.close(reader)
                with os.fdopen(writer, "wb") as sink:
                    p = subprocess.run([self.program, *flags, "-nce", "0"], input=b"",
                                       stdout=sink, stderr=subprocess.PIPE, timeout=10)
                self.assertEqual((p.returncode, p.stderr), (141, b""))

    def test_halt_catches_a_range_error_but_discards_output_on_a_valid_halt(self):
        job = b'"job"\n'
        caught = job + b'"number too large to fit in target type"\n'
        for code, stdout, saved in [
            ("2147483648", caught, caught),
            ("-2147483648", job, b"old\n"),
        ]:
            with self.subTest(code=code), tempfile.TemporaryDirectory() as tmp:
                query = f".,(try halt({code}) catch .)"
                self.check(["--json-errors", "-ce", query], job, stdout)
                path = Path(tmp) / "output.json"
                path.write_bytes(b"old\n")
                self.check(["--json-errors", "-ce", "-o", path, query], job)
                self.assertEqual(path.read_bytes(), saved)
                self.assertEqual(list(Path(tmp).iterdir()), [path])

    def test_uncaught_halt_range_errors(self):
        for code, message in [
            ("-2147483649", '"number too small to fit in target type"'),
            ("2147483648", '"number too large to fit in target type"'),
        ]:
            event = dict(kind="diagnostic", file="<stdin>", category="evaluation",
                         message=message, status=5)
            diagnostic = json.dumps(event, separators=(",", ":")).encode() + b"\n"
            for name, prefix in [("halt", b""), ("halt_error", b"job")]:
                with self.subTest(code=code, name=name):
                    p = subprocess.run([self.program, "--json-errors", "-ce", f"{name}({code})"],
                                       input=b'"job"\n', capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (5, b"", prefix + diagnostic))

    def test_halt_error_exit_codes(self):
        # Pin the observed status independently of the implementation's conversion.
        cases = [
            ("0", 0, None), ("5", 5, None), ("7", 7, None),
            ("141", 141, None), ("255", 255, None),
            ("256", 0, None), ("-256", 0, None), ("257", 1, None),
            ("512", 0, None), ("-512", 0, None),
            ("2147483648", 5, '"number too large to fit in target type"'),
            ("0.5", 5, "cannot use 0.5 as integer"),
        ]

        def check(code, status, error, flags, prefix, edit):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                src = root / "input.json"
                files = {"input.json": b"1\n", "keep.json": b"42\n"}
                for name, data in files.items():
                    (root / name).write_bytes(data)
                output = []
                if edit == "-i":
                    output = ["-i"]
                elif edit:
                    output = ["-o", root / edit]
                halt = f'"bad" | halt_error({code})'
                query = f"0, ({halt})" if prefix else halt
                args = [self.program, *flags, *output, query]
                if edit:
                    args.append(src)
                p = subprocess.run(args, input=b"", capture_output=True, timeout=10)
                self.assertEqual(p.returncode, status)
                self.assertEqual(p.stdout, b"0\n" if prefix and not edit else b"")
                self.assertEqual({path.name: path.read_bytes() for path in root.iterdir()}, files)
                # halt_error writes its argument before converting the code.
                # Only a conversion error adds a diagnostic after the raw bytes.
                if error is None:
                    self.assertEqual(p.stderr, b"bad")
                elif "--json-errors" in flags:
                    self.assertEqual(p.stderr[:4], b"bad{")
                    self.assertTrue(p.stderr.endswith(b"\n"))
                    self.assertEqual(p.stderr.count(b"\n"), 1)
                    event = json.loads(p.stderr[3:])
                    self.assertIs(type(event["status"]), int)
                    self.assertEqual(event, dict(kind="diagnostic", file=str(src) if edit else "<stdin>",
                                                 category="evaluation", message=error, status=5))
                else:
                    location = f"{src}: " if edit else ""
                    self.assertEqual(p.stderr, f"badError: {location}{error}\n".encode())

        for code, status, error in cases:
            for prefix, edit in [(False, None), (True, None), (True, "-i"),
                                 (True, "keep.json"), (True, "new.json")]:
                for mode in (("-c", "-ce") if edit else ("-nc", "-nce")):
                    for flags in ([mode], ["--json-errors", mode]):
                        with self.subTest(code=code, flags=flags, prefix=prefix, edit=edit):
                            check(code, status, error, flags, prefix, edit)

    def test_halt_error_evaluates_and_prints_before_converting(self):
        for expr, status, out, err in [
            ('halt_error(empty)', 0, b'', b''),
            ('try halt_error(error("arg")) catch .', 0, b'"arg"\n', b''),
            ('try halt_error(("p"|stderr|empty),("q"|stderr|false)) catch .',
             0, b'"cannot use false as integer"\n', b'pqmsg'),
            ('halt_error(2147483648)', 5, b'', b'msgError: "number too large to fit in target type"\n'),
            ('halt_error(-1)', 255, b'', b'msg'),
            ('halt(-2147483648)', 0, b'', b''),
        ]:
            with self.subTest(expr=expr):
                p = subprocess.run([self.program, "-Mc", expr], input=b'"msg"\n',
                                   capture_output=True, timeout=10)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (status, out, err))

    def test_filter_file_comment_continuations(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "example.jq"
            path.write_bytes(b'# ignore\\\r\n1,\r\n"a\nb"\n')
            self.check(["-nc", "-f", path], expected=b'"a\\nb"\n')

    def test_jq_test_file_requires_an_input(self):
        self.check(["--run-tests"], b'.\n1\n1\n\n.',
                   b'Testing .\nTesting .\n1 out of 2 tests passed\n', 1)
        self.check(["--run-tests"], b' \t # comment\n.\n1\n1\n \t\nempty\nnull\n\n# end',
                   b'Testing .\nTesting empty\n2 out of 2 tests passed\n')

    def test_run_tests_file_runs_every_case(self):
        valid = b".\n1\n1\n\n.\n2\n2\n\nempty\nnull\n\n.[]\n[3,4]\n3\n4\n\n"
        listing = b"Testing .\nTesting .\nTesting empty\nTesting .[]\n"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "multiple cases.tests"
            for data, status, summary, diagnostic in [
                (valid, 0, b"4 out of 4 tests passed\n", b""),
                (valid.replace(b"2\n2\n", b"2\n1\n"), 1, b"3 out of 4 tests passed\n",
                 b"expected [1], obtained [2]\n"),
            ]:
                with self.subTest(status=status):
                    path.write_bytes(data)
                    p = subprocess.run([self.program, "--run-tests", path], input=b".\n9\n9\n",
                                       capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (status, listing + summary, diagnostic))
                    self.assertEqual(path.read_bytes(), data)

    def test_jq_tests(self):
        self.check(["--run-tests"], b'# skip\n.\n1\n1\n\nempty\nnull\n',
                   b'Testing .\nTesting empty\n2 out of 2 tests passed\n')
        self.check(["--run-tests"], b'.\n1\n2\n',
                   b'Testing .\n0 out of 1 tests passed\n', 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("program", type=Path)
    Flags.program = parser.parse_args().program.resolve()
    unittest.main(argv=["flags"])
