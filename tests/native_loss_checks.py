"""Offline controls for the two losses in #627 and the intentional rewrite in #623."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from native_loss import compare


def tree(tests):
    return {"src/main.rt": b"#[cfg(test)] mod tests;", "src/tests.rt": tests.encode()}


GROUPED = '#[test] #[unconfined] fn grouped() { assert_eq!(plan(), "[1,4,5]"); }'
LOST = 'check("tie", "A,B"); check("nan", "[2,1]");'
KEPT = 'check("empty"); check("keys"); check("error");'
YAML = '#[test] fn yaml() { check("<<"); check("="); check("toyaml | fromyaml"); }'


def extrema(body):
    return "#[test] fn extrema() {" + body + "}"


class NativeLoss(unittest.TestCase):
    def test_independent_losses_equal_count_and_recovery(self):
        base = tree(GROUPED + extrema(LOST + KEPT))
        missing = extrema(KEPT)
        test, = compare(base, tree(extrema(LOST + KEPT)))
        self.assertEqual((test["kind"], test["test"], test["reason"]), ("loss", "grouped", "test removed"))
        self.assertIsNone(test["after"])
        calls, = compare(base, tree(GROUPED + missing))
        self.assertEqual((calls["kind"], calls["path"], calls["module"], calls["test"]),
                         ("loss", "src/tests.rt", "rjaq::tests", "extrema"))
        self.assertEqual(len(calls["missing"]), 2)
        self.assertIn('"[2,1]"', calls["missing"][0])
        self.assertIn('"A,B"', calls["missing"][1])
        self.assertNotEqual(calls["before"], calls["after"])

        # A new test with three unrelated checks masks both counts.
        for additions in (YAML, YAML + "#[test] fn extra() { assert!(true); }"):
            candidate = tree(additions + missing)
            self.assertEqual(compare(base, candidate), [calls, test])
            restored = tree(additions + GROUPED + extrema(LOST + KEPT))
            self.assertEqual(compare(base, restored), [])
            self.assertEqual(compare(candidate, restored), [])

    def test_literals_comments_and_extensions(self):
        source = r'''
            /* outer /* #[test] fn missing() {} */ check("fake"); */
            macro_rules! demo { () => { #[test] fn hidden() {} }; }
            #[test] #[unconfined] fn real() {
                let note = "check(\"fake\"); #[test] fn decoy() {}";
                let bytes = br##"assert!(false); "# }"##;
                // assert!(false);
                check(r##"a "# /* text */ b"##, "A B");
                for n in 0..3 { assert_eq!(f(n), 1); }
            }
        '''
        base = tree(source)
        pretty = source.replace('check(r##', 'check /* note */ (\n r##').replace('"A B")', '"A B",\n)')
        self.assertEqual(compare(base, tree(pretty.replace('assert_eq!', 'assert!(n < 3); assert_eq!'))), [])
        for before, after in [('/* text */', '/* changed */'), ('"A B"', '"AB"'), ('f(n), 1', 'f(n), 2')]:
            with self.subTest(before=before):
                row, = compare(base, tree(source.replace(before, after)))
                self.assertEqual((row["kind"], row["test"]), ("review", "real"))
                self.assertEqual(len(row["missing"]), 1)
        row, = compare(base, tree(""))
        self.assertEqual(row["test"], "real")

    def test_nested_formatting_and_non_executed_copies(self):
        old = tree(extrema('check(f(1), &["x"]);'))
        wrapped = tree(extrema('check(f(1,), &[\n "x",\n],);'))
        self.assertEqual(compare(old, wrapped), [])
        pair = tree(extrema("assert_eq!(got(), (0, 0));"))
        trailing = tree(extrema("assert_eq!(got(), (0, 0,));"))
        self.assertEqual(compare(pair, trailing), [])
        self.assertEqual(compare(trailing, pair), [])
        row, = compare(tree(extrema("assert_eq!(v, (x));")), tree(extrema("assert_eq!(v, (x,));")))
        self.assertEqual(row["kind"], "review")
        for template in ("macro_rules! demo { () => { CALL } }", "fn helper() { CALL }",
                         "#[cfg(not(test))] CALL", "demo! { CALL }"):
            with self.subTest(template=template):
                row, = compare(old, tree(extrema(template.replace("CALL", 'check(f(1), &["x"]);'))))
                self.assertEqual(row["kind"], "loss")

    def test_changed_literal_and_test_scope(self):
        code = 'let expected = "A B"; check(expected);'
        source = tree(extrema(code))
        row, = compare(source, tree(extrema(code.replace("A B", "AB"))))
        self.assertEqual((row["kind"], row["reason"]), ("review", "test body changed"))
        bindings = 'let want = "OK"; let unused = "bad"; check(want);'
        swapped = 'let want = "bad"; let unused = "OK"; check(want);'
        original = tree(extrema(bindings))
        self.assertEqual(compare(original, tree(extrema(swapped)))[0]["kind"], "review")
        self.assertEqual(compare(original, tree(extrema('let n = 2; ' + bindings))), [])
        inactive = tree(extrema(code))
        inactive["src/main.rt"] = b"#[cfg(not(test))] mod tests;"
        self.assertEqual(compare(source, inactive)[0]["kind"], "loss")
        self.assertEqual(compare(inactive, source), [])

    def test_setup_expressions_and_independent_additions(self):
        check = "assert_eq!(got(), want);"
        original = tree(extrema("let want = 1; " + check))
        for value in ("-1", "1 + 2"):
            with self.subTest(value=value):
                result = compare(original, tree(extrema(f"let want = {value}; " + check)))
                self.assertEqual([r["kind"] for r in result], ["review"])
        for extra, expected in (("check_more();", []), ("let other = 2;", []),
                                ("let want = -1;", ["review"])):
            with self.subTest(extra=extra):
                edited = tree(extrema("let want = 1; " + extra + check))
                self.assertEqual([r["kind"] for r in compare(original, edited)], expected)
        loop = "for i in [0, 1, 4] { check(i); }"
        extended = loop.replace("4]", "4, 2]").replace("check(i);", "check(i); check_more(i);")
        self.assertEqual(compare(tree(extrema(loop)), tree(extrema(extended))), [])

    def test_unsupported_statement_conditions(self):
        pair = "check(1); check(2);"
        for condition in ("cfg(any())", "cfg_attr(test, cfg(any()))"):
            with self.subTest(condition=condition), self.assertRaisesRegex(ValueError, "unsupported attribute"):
                compare(tree(extrema(pair)), tree(extrema(f"#[{condition}] " + pair)))

    def test_repeated_calls_and_nested_scopes(self):
        call = "assert_ne!(a, b);"
        row, = compare(tree(extrema(call * 2)), tree(extrema(call)))
        self.assertEqual((row["kind"], len(row["missing"])), ("loss", 1))
        base = tree("mod a { " + GROUPED + " } mod b;")
        base["src/tests/b/mod.rt"] = GROUPED.encode()
        after = {**base, "src/tests.rt": b"mod a {} mod b;"}
        missing, = compare(base, after)
        self.assertEqual((missing["kind"], missing["module"]), ("loss", "rjaq::tests::a"))
        moved = tree("mod a {} mod b; mod c { " + GROUPED.replace("grouped", "renamed") + " }")
        moved["src/tests/b/mod.rt"] = GROUPED.encode()
        row, = compare(base, moved)
        self.assertEqual(row["kind"], "review")
        replacement, = row["candidates"]
        self.assertEqual((replacement["module"], replacement["test"]), ("rjaq::tests::c", "renamed"))
        self.assertEqual(row["before"], replacement["after"])

    def test_intentional_matrix_rewrite(self):
        kept = 'assert!(classify("raw") == Err(Input));'
        old = 'for case in 0..8 { assert!(classify(opts(case)) == Err(why(case))); }'
        matrix = '''
            #[test] fn first_serial_reason() {
                for bits in 0u16..2048 {
                    assert!(classify(facts(bits)) == expected(bits), "{}", bits);
                }
            }
        '''
        original = tree(extrema(kept + old))
        cut = extrema(kept)
        self.assertEqual(compare(original, tree(cut))[0]["kind"], "loss")
        row, = compare(original, tree(cut + matrix))
        self.assertEqual(row["kind"], "review")
        self.assertEqual(row["candidates"][0]["test"], "first_serial_reason")
        for shorter in ("(0u16..2048).take(8)", "0u16..2048 / 256"):
            with self.subTest(shorter=shorter):
                rows = compare(tree(matrix), tree(matrix.replace("0u16..2048", shorter)))
                self.assertEqual([(r["kind"], r["test"]) for r in rows], [("review", "first_serial_reason")])

    def test_file_move_and_stable_order(self):
        base = tree(GROUPED)
        moved = {"src/main.rt": base["src/main.rt"], "src/tests/mod.rt": GROUPED.encode()}
        self.assertEqual(compare(base, moved)[0]["kind"], "review")
        base["src/main.rt"] += b"#[test] fn top() { assert!(true); }"
        candidate = tree("")
        rows = compare(base, candidate)
        self.assertEqual([r["path"] for r in rows], ["src/main.rt", "src/tests.rt"])
        self.assertEqual(json.loads(json.dumps(rows)), compare(dict(reversed(base.items())), candidate))

    def test_invalid_or_incomplete_snapshots(self):
        base = tree(GROUPED)
        for bad in ({}, [], {"src/main.rt": "text"}, {"src/main.rt": b"\xff"},
                    tree("/* unfinished"), tree("mod x;"), tree(GROUPED + GROUPED),
                    tree("#[test] mod fake {}"), tree("#[test] fn () {}"),
                    tree('#[path="file.rt"] mod extra;'), tree("#[test] fn broken() {"),
                    {**base, "src/unused.rt": b""}, {**base, "src/../main.rt": b""}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                compare(base, bad)


if __name__ == "__main__":
    unittest.main()
