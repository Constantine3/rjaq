"""Offline checks for the semantic registry, real Git snapshots and final core stage."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import semantic_coverage as sc
from semantic_mutations import LOCAL, MATCH, MUTANTS, TARGETS, rejected, validate

RULES = [{"id": key, "reference": "Table 5"} for key in sorted(sc.REQUIRED)]
for rule in RULES:
    if rule["id"] in ("jq.identity", "jq.empty"):
        name = rule["id"].split(".")[1]
        rule["proof"] = dict(file="src/eval.rt", function="eval_leaf", clause=name,
                             model=dict(file=sc.MODEL, name=name), test=sc.LEAVES[rule["id"]][1],
                             counterexample=rule["id"])

MANIFEST = dict(schema=1, source=sc.SOURCE, rules=RULES)
SOURCES = {
    "src/main.rt": b"mod eval;",
    "src/eval.rt": """
fn run_cli() {
    let root = Env { runtime, parent: None, binding: Binding::Root, };
    match eval(expr, input, &root, &mut |v| emit(v).map_err(Signal::Output)) {}
}
fn eval() { match expr { Expr::Id | Expr::Empty => eval_leaf(expr, input, &mut |v| emit(v)), } }
fn eval_leaf()
    ensures identity { expr.now ≡ types.parser-Expr.Id → F-FnMut.post emit.old input result emit.new }
    ensures empty { expr.now ≡ types.parser-Expr.Empty → result ≡ Ok tt × emit.new ≡ emit.old }
{ n }
#[test] fn identity_preserves_input_and_signal() { run_cli(); assert_eq!(eval_leaf(1), 1); }
#[test] fn empty_skips_the_consumer() { run_cli(); assert_eq!(eval_leaf(0), 0); }
""".encode(),
}

MODEL = """
abbrev pub identity : A → Stream A
identity x = emit x ∷ []
abbrev pub empty : A → Stream A
empty x = []
"""
BRIDGE = """
pub mod Semantics
from Rattle.rjaq.crate.proofs.Semantics use identity as jaq_identity, empty as jaq_empty
from Rattle.rjaq.crate.needs use eval-eval_leaf-returns-clause-identity-goal,
    eval-eval_leaf-returns-clause-empty-goal
pub eval-eval_leaf-returns-clause-identity {𝓁} : eval-eval_leaf-returns-clause-identity-goal {𝓁}
eval-eval_leaf-returns-clause-identity it =
    let observed : Delivers g.F-FnMut.post it.args.emit.old it.if-matches.value it.args.emit.new
        (jaq_identity it.args.input) = grind_qf in observed
pub eval-eval_leaf-returns-clause-empty {𝓁} : eval-eval_leaf-returns-clause-empty-goal {𝓁}
eval-eval_leaf-returns-clause-empty it = let observed : Delivers g.F-FnMut.post it.args.emit.old
    it.if-matches.value it.args.emit.new (jaq_empty it.args.input) = grind_qf in observed.lower
"""
REPLAY = b"""import subprocess, sys
CASES = {"jq.identity": [(".", b"1", b"1")], "jq.empty": [("empty", b"0", b"")]}
for key in sys.argv[2:]:
    for query, data, out in CASES[key]:
        result = subprocess.run([sys.argv[1], "-c", query], input=data, capture_output=True, check=True)
        if result.stdout != out or result.stderr:
            raise SystemExit(2)
print("Semantic replay passed: " + ", ".join(sys.argv[2:]))
"""


def data(manifest=MANIFEST):
    return {sc.RULES: json.dumps(manifest).encode(), sc.REPLAY: REPLAY,
            sc.MUTATIONS: (b'print("jq.identity/missing-input")\n'
                           b'print("jq.identity/swallowed-error")\n'
                           + b"".join(f'print("local.{kind}/{label}")\n'.encode()
                                      for kind, label, _, _ in MUTANTS if kind in LOCAL)
                           + b'print("jq.empty/extra-output")\n'),
            sc.MODEL: MODEL.encode(), sc.BRIDGE: BRIDGE.encode(), sc.SPECS: b""}


def first(doc):
    return next(r for r in doc["rules"] if r["id"] == "jq.identity")


class Bindings(unittest.TestCase):
    def test_published_semantic_rates(self):
        rules = sc.checkout(ROOT)
        count, total = sc.count(rules), len(rules)
        rate = f"{count}/{total} ({count / total:.2%})"
        for name, label in [
            ("roadmap.md", "[Proof coverage of the model](semantics.md) is "),
            ("semantics.md", "Proof coverage of the model is "),
        ]:
            with self.subTest(document=name):
                doc = (ROOT / "docs" / name).read_text(encoding="utf-8")
                self.assertEqual(doc.count(label), 1)
                self.assertIn(label + rate, doc.replace("（", " (").replace("）", ")"))

    def test_zero_partial_and_proof(self):
        for kind, count in [(None, 0), ("partial", 0), ("proof", 2)]:
            doc = deepcopy(MANIFEST)
            for row in doc["rules"]:
                if "proof" in row:
                    binding = row.pop("proof")
                    if kind:
                        row[kind] = binding
            rules = sc.inventory(data(doc), SOURCES)
            self.assertEqual((sc.count(rules), len(rules)), (count, 12))

    def test_inventory_is_not_an_attestation(self):
        for change in [
            lambda doc: doc.update(schema=True), lambda doc: doc.update(source="other"),
            lambda doc: doc["rules"].pop(), lambda doc: doc["rules"].append(doc["rules"][0]),
            lambda doc: first(doc).update(status="proved"), lambda doc: first(doc).update(proof=None),
            lambda doc: first(doc)["proof"].update(function="dispatch"),
            lambda doc: first(doc)["proof"].update(clause="empty"),
            lambda doc: first(doc)["proof"]["model"].update(file=sc.BRIDGE),
            lambda doc: first(doc)["proof"]["model"].update(name="empty"),
            lambda doc: first(doc)["proof"].update(test="eval::missing"),
            lambda doc: first(doc)["proof"].update(counterexample="jq.empty"),
        ]:
            doc = deepcopy(MANIFEST)
            change(doc)
            with self.subTest(change=change), self.assertRaises(ValueError):
                sc.inventory(data(doc), SOURCES)
        swapped = deepcopy(MANIFEST)
        leaf, empty = [r for r in swapped["rules"] if r.get("proof")]
        leaf["proof"], empty["proof"] = empty["proof"], leaf["proof"]
        for row in (leaf, empty):
            row["proof"]["counterexample"] = row["id"]
        with self.assertRaises(ValueError):
            sc.inventory(data(swapped), SOURCES)
        duplicate = data()
        duplicate[sc.RULES] = duplicate[sc.RULES].replace(b'"schema":', b'"schema": 1, "schema":')
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            sc.inventory(duplicate, SOURCES)

    def test_actual_declarations_and_replay(self):
        for path, old, new in [
            ("src/eval.rt", "fn eval_leaf", "#[cfg(test)] fn eval_leaf"),
            ("src/eval.rt", "=> eval_leaf(", "=> ignore("),
            ("src/eval.rt", "fn eval() {", "fn dead() { eval_leaf(); } fn eval() { return Ok(());"),
            ("src/eval.rt", "Expr::Id | Expr::Empty", "Expr::Empty"),
            ("src/eval.rt", "match eval(expr", "match other(expr"),
            ("src/eval.rt", "match eval(expr", "return Ok(None); match eval(expr"),
            ("src/eval.rt", "emit(v)),", "Ok(())),"),
            ("src/eval.rt", "=> eval_leaf(expr, input", "=> eval_leaf(expr, other"),
            ("src/eval.rt", "ensures identity", "ensures other"),
            ("src/eval.rt", "F-FnMut.post emit.old input result emit.new", "result ≡ result"),
            ("src/eval.rt", "assert_eq!(eval_leaf(1), 1)", 'assert!("eval_leaf(1)" != "")'),
            ("src/eval.rt", "#[test] fn identity", "#[cfg(not(test))] #[test] fn identity"),
            (sc.BRIDGE, "pub mod Semantics", "-- pub mod Semantics"),
            (sc.BRIDGE, "identity as jaq_identity", "other as jaq_identity"),
            (sc.BRIDGE, "jaq_identity it.args.input", "other it.args.n -- jaq_identity"),
            (sc.BRIDGE, "identity-goal {𝓁}", "empty-goal {𝓁}"),
            (sc.MODEL, "identity x =", "-- identity x ="),
            (sc.MODEL, "empty x =", "from Rattle.rjaq.crate.needs use production\nempty x ="),
            (sc.REPLAY, '"jq.identity":', '"jq.identity": [], "jq.identity":'),
            (sc.REPLAY, '"jq.identity":', '"jq.comma":'),
            (sc.REPLAY, '[(".", b"1", b"1")]', "[]"),
            (sc.REPLAY, '(".", b"1", b"1")', '(".", "1", "1")'),
        ]:
            aux, src = data(), dict(SOURCES)
            files = src if path in src else aux
            self.assertIn(old.encode(), files[path])
            files[path] = files[path].replace(old.encode(), new.encode())
            with self.subTest(path=path, old=old), self.assertRaises(ValueError):
                sc.inventory(aux, src)

    def check_witness_edits(self, check, names, edits):
        # Parse the live bridge once. The inventory tests also exercise the
        # production call sites, without rescanning every .rt file per edit.
        bridge = sc.blocks((ROOT / sc.BRIDGE).read_bytes())
        check(bridge)
        for name in names:
            for i, block in enumerate(bridge):
                if block.startswith(name + " "):
                    for copies in (0, 2):
                        with self.subTest(name=name, part=block[:32], copies=copies), self.assertRaises(ValueError):
                            check(bridge[:i] + [block] * copies + bridge[i + 1:])
        for old, new in edits:
            with self.subTest(old=old):
                self.assertEqual(sum(b.count(old) for b in bridge), 1)
                with self.assertRaises(ValueError):
                    check([b.replace(old, new) for b in bridge])

    def test_recursion_witnesses(self):
        names = ("recursion-closure", "recursion-capture", "recursion-order")
        self.check_witness_edits(sc.check_recursion_witnesses, names, [
            ("finish (before ++ (selected ∷ [])) outer", "finish scope parent"),
            ("lexical-base (1 ∷ []) (2 ∷ []) ≡ emit 2", "lexical-base (1 ∷ []) [] ≡ emit 1"),
            ("lexical-base (3 ∷ []) [] ≡ emit 3", "lexical-base (1 ∷ []) [] ≡ emit 1"),
            ("counted-call 2 (emit 2 ∷ emit 1 ∷ emit 7 ∷ []) ×", "counted-call 2 (emit 7 ∷ []) ×"),
        ])

    def test_recursion_dispatch(self):
        sources = {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in (ROOT / "src").rglob("*.rt")}
        declarations = {}
        sc.rt.inventory_sources(sources, declarations=declarations)
        sc.check_recursion_dispatch(declarations)
        for module, before, after in [
            ("calls", "descend(caller, &mut || bind_frame", "descend(ctx, &mut || bind_frame"),
            ("calls", "return body(Ok(ctx));", "return body(Ok(caller));"),
            ("calls", "parent?.push(Binding::Functions(prefix))", "env.push(Binding::Functions(defs))"),
            ("product", "machine::run(def, input, bound, emit)", "machine::run(def, input, env, emit)"),
            ("machine", "calls::definition(ds, name.as_str(), args.len(), i)", "None"),
            ("machine", "e = restart(&mut locals, bound, &def.body);",
             "if !bound.is_empty() { e = restart(&mut locals, bound, &def.body); }"),
        ]:
            path = f"src/eval/{module}.rt"
            with self.subTest(before=before):
                self.assertEqual(sources[path].count(before.encode()), 1)
                src = {**sources, path: sources[path].replace(before.encode(), after.encode())}
                declarations = {}
                sc.rt.inventory_sources(src, declarations=declarations)
                with self.assertRaisesRegex(ValueError, "jq.recursion"):
                    sc.check_recursion_dispatch(declarations)

    def test_recursion_contract_dependencies_are_compared(self):
        sources = {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in (ROOT / "src").rglob("*.rt")}
        inputs = {p: (ROOT / p).read_bytes() for p in sc.INPUTS}
        previous = sc.inventory(inputs, sources)
        for path, before, after in [
            (sc.MODEL, "parent ≡ outer", "parent ≡ parent"),
            (sc.SPECS, "out ≡ prefix n body [] ++ tail", "out ≡ tail"),
        ]:
            self.assertEqual(inputs[path].count(before.encode()), 1)
            changed = inputs[path].replace(before.encode(), after.encode())
            with self.subTest(before=before), self.assertRaisesRegex(ValueError, "changed clause or model"):
                sc.compare(previous, sc.inventory({**inputs, path: changed}, sources))

    def test_map_witnesses(self):
        self.check_witness_edits(sc.check_map_witnesses, ("map-nonempty", "map-first-error", "map-first-jump"), [
            ("≡ Ok (4 ∷ 5 ∷ [])", "≡ Ok (5 ∷ 4 ∷ [])"),
            ("Ok 6 ∷ Err (inl 17)", "Ok 6 ∷ Err (inr 17)"),
            ("Ok 6 ∷ Err (inr 23)", "Ok 6 ∷ Err (inl 23)"),
            ("≡ fault (string 17) ∷ []", "≡ jump 17 ∷ []"),
            ("≡ jump 23 ∷ []", "≡ fault (string 23) ∷ []"),
        ])

    def test_live_compositions(self):
        # Keep the two-rule historical fixtures. Test the additions against
        # actual module reachability, proof terms and match arms.
        source = {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in (ROOT / "src").rglob("*.rt")}
        inputs = {p: (ROOT / p).read_bytes() for p in sc.INPUTS}
        rules = sc.inventory(inputs, source)
        self.assertFalse(rules["jq.update"].full)
        self.assertIsNotNone(rules["jq.update"].binding)
        for key in (*sc.COMPOSITIONS, "jq.map", "rjaq.stream", "rjaq.planner"):
            self.assertTrue(rules[key].full)
        for file, old, new in [
            (sc.REPLAY, r"b'[0,1,2]\n', b'[1,2]\n'", r"b'[0,1,2]\n', b'[2,2]\n'"),
            (sc.RULES, '"partial": {\n        "file": "src/eval/update.rt"',
             '"proof": {\n        "file": "src/eval/update.rt"'),
            ("src/planner.rt", "ensures path_default", "ensures ignored"),
            ("src/planner.rt", "if !constant_default(right)", "if false"),
            ("src/planner.rt", "Some(keys) => Input::Path(keys)", "Some(_) => Input::Records"),
            ("src/planner/view.rt", "any(|step| step.optional)", "any(|_| false)"),
            ("src/main.rt", "RecordMode::Records(keys), None", "RecordMode::Records(Vec::new()), None"),
            ("src/json.rt", "if retain_path_key(key, name, matched)", "if matched"),
            ("src/json.rt", "(result ≡ true ↔ decoded ≡ name.now)", "(decoded ≡ name.now → result ≡ true)"),
            ("src/json.rt", "matched ≡ true → decoded ≡ name.now", "decoded ≡ name.now"),
            ("src/json.rt", "ensures selected {", "requires { matched ≡ true } ensures selected {"),
            ("src/planner/tests/reference.rt", "let control = execute(&program, ordinary, data)",
             "let control = result.clone()"),
            (sc.MODEL, "retained ≡ true ↔ key ≡ wanted", "retained ≡ true ↔ retained ≡ true"),
            (sc.BRIDGE, "trace-complete viewed-read viewed-visit", "other viewed-read viewed-visit"),
            (sc.BRIDGE, "path-events rows (gate.0 accepted) masks", "unused rows (gate.0 accepted) masks"),
            (sc.BRIDGE, "trace.0 ≡ true ∷ true ∷ []", "trace.0 ≡ []"),
            (sc.REPLAY, 'control, data, "records"', 'control, data, plan'),
            (sc.REPLAY, 'b\'17\\n\', "-ec", 5,', 'b\'\', "-ec", 5,'),
            ("src/eval/product.rt", "match calls::resolve(name, args.len(), env)", "match None"),
            ("src/eval/product.rt", "_ => forward(emit, &mut |out| calls::builtin(",
             '("map", _) => Ok(()), _ => forward(emit, &mut |out| calls::builtin('),
            ("src/eval/calls.rt", '("map", 1) => map(', '("unused", 1) => map('),
            ("src/eval/calls.rt", '("map", 1) => map(', '(_, 1) => Ok(()), ("map", 1) => map('),
            ("src/eval/calls.rt", "return map_array(items,", "return map_array(&[],"),
            ("src/eval/calls.rt", "map_result(out, value.clone())", "map_result(out, item.clone())"),
            ("src/eval/calls.rt", "map_push(out, value);", "map_push(out, Value::Null);"),
            ("src/eval/calls.rt", "specs.mapEvents meaning xs", "specs.mapEvents meaning []"),
            (sc.SPECS, "after ≡ before ++ (value ∷ [])", "after ≡ before"),
            (sc.MODEL, "gather (pipe (iterate xs) f)", "gather (iterate xs)"),
            (sc.BRIDGE, "let (trace, prefix) = it.rows.invariant", "let (trace, prefix) = other"),
            (sc.BRIDGE, "stop-map label (meaning x)", "unused label (meaning x)"),
            (sc.BRIDGE, "map-exact same-visitor", "unused same-visitor"),
            (sc.BRIDGE, "int-tag _ = (3, [])", "int-tag n = (3, n ∷ [])"),
            (sc.BRIDGE, "Ok 6 ∷ Err (inl 17)", "Ok 6 ∷ Err (inr 17)"),
            (sc.BRIDGE, "Ok 6 ∷ Err (inr 23)", "Ok 6 ∷ Err (inl 23)"),
            (sc.BRIDGE, "map-first-error : MapExample", "unused : MapExample"),
            (sc.BRIDGE, "map-first-jump : MapExample", "unused : MapExample"),
            (sc.BRIDGE, "map-nonempty : MapExample", "unused : MapExample"),
            (sc.REPLAY, "[2,[2],3,[3]]", "[2,2,3,3]"),
            ("src/main.rt", "runtime.next_input(), &mut |value|", "Ok(None), &mut |value|"),
            ("src/main.rt", "self.apply(expr, &runtime, value, sink", "self.apply(expr, &runtime, &Value::Null, sink"),
            ("src/main.rt", "specs.Trace (λ r x s.", "specs.Trace (λ r x other."),
            ("src/tests.rt", "serial_records_with_shared_state", "unrelated_with_shared_state"),
            (sc.SPECS, "visit h v (Ok tt) j", "visit h v (Ok tt) h"),
            (sc.SPECS, "visit h v (Err e) k", "visit h v (Err e) h"),
            (sc.SPECS, "Refines done stop result", "Refines [] stop result"),
            (sc.SPECS, "Observed meaning score done stop before after", "⊥"),
            (sc.BRIDGE, "hidden-eof", "unrelated-eof"),
            (sc.BRIDGE, "hidden-failure", "unrelated-failure"),
            (sc.BRIDGE, "trace.7 Bool partial truth-score", "unused Bool partial truth-score"),
            (sc.BRIDGE, "fresh-suffix", "unrelated-suffix"),
            (sc.BRIDGE, "tail.1 ≡ 4 → combined ≡ middle.1", "tail.1 ≡ 4 → combined ≡ 4"),
            (sc.BRIDGE, "serial-observed meaning score done stop rows", "unrelated mean score done stop rows"),
            (sc.REPLAY, r"true\ntrue\nfalse\nfalse\n", r"true\ntrue\ntrue\ntrue\n"),
            (sc.REPLAY, r"2\nfalse\n0\n0\n", r"2\nfalse\n"),
            (sc.SPECS, "result ≡ first xs", "result ≡ result"),
            (sc.MODEL, "expand x ++ serial expand xs", "serial expand xs ++ expand x"),
            (sc.BRIDGE, "let complete = trace-complete", "let complete = other"),
            (sc.BRIDGE, "serial-resume meaning score (Ok v ∷ [])", "unused meaning score (Ok v ∷ [])"),
            (sc.REPLAY, r"1\n1\n2\n2\n3\n3\n", r"1\n1\n1\n1\n3\n3\n"),
            ("src/eval.rt", "Expr::Comma(left, right) => eval_comma",
             "Expr::Comma(..) => Ok(()), Expr::Comma(left, right) => eval_comma"),
            ("src/eval.rt", "Expr::Comma(left, right) => eval_comma",
             "anything => Ok(()), Expr::Comma(left, right) => eval_comma"),
            ("src/eval.rt", "Expr::Comma(left, right) => eval_comma",
             "_ if matches!(expr, Expr::Comma(..)) => Ok(()), Expr::Comma(left, right) => eval_comma"),
            ("src/eval/product.rt", "Expr::Pipe(l, r) => {",
             "_ if matches!(expr, Expr::Pipe(..)) => Ok(()), Expr::Pipe(l, r) => {"),
            ("src/eval.rt", "eval_comma(&**left, &**right", "eval_comma(&**right, &**left"),
            ("src/eval/product.rt", "each(branch, value, env, emit)", "each(branch, input, env, emit)"),
            (sc.MODEL, "comma xs ys = xs ++ ys", "comma xs ys = ys ++ xs"),
            (sc.BRIDGE, "(observed (g.B.Value", "(independent (g.B.Value"),
            (sc.BRIDGE, "record-prefix ", "record-disabled "),
            (sc.BRIDGE, "Run consume (jaq_comma ", "Run consume (other "),
            (sc.REPLAY, '". + 1, . + 2"', '". + 2, . + 1"'),
            ("src/eval.rt", "pipe_step(right.as_ref(), Ok(v)", "pipe_step(right.as_ref(), Ok(input)"),
            ("src/eval/product.rt", "pipe_step(r.as_ref(), x", "pipe_step(l.as_ref(), x"),
            (sc.MODEL, "g x ++ pipe xs g", "pipe xs g ++ g x"),
            (sc.BRIDGE, "(observed (Result ", "(independent (Result "),
            (sc.BRIDGE, "Run consume (jaq_pipe (Request value signal it.args.item ∷ xs)", "Run consume (jaq_pipe []"),
            (sc.BRIDGE, "run-pipe :", "unused :"),
            (sc.BRIDGE, "Run post xs start result last ↔ Run post (observe xs)",
             "Run post xs start result last ↔ Run post xs"),
            (sc.BRIDGE, "result ≡ Verdict xs × after ≡ before ++ observe xs",
             "result ≡ result × after ≡ after"),
            (sc.BRIDGE, "record-run :", "unused :"),
            (sc.BRIDGE, "Run post (jaq_pipe xs g) start answer last", "Run post [] start answer last"),
            (sc.BRIDGE, "post h (jump n) (Ok tt) k → ⊥", "post h (jump n) (Ok tt) k → ⊤"),
            (sc.BRIDGE, "Run post (jaq_pipe (observe xs) g) start result last ↔",
             "Run post (jaq_pipe xs g) start result last ↔"),
            (sc.BRIDGE, "Run consume (jaq_pipe ", "Run consume (other "),
            (sc.REPLAY, '"(.+1, .+2) | (., . * 10)"', '"(.+1, .+2) | ."'),
        ]:
            changed, src = inputs.copy(), source.copy()
            target = src if file in source else changed
            with self.subTest(file=file, edit=old):
                self.assertIn(old.encode(), target[file])
                target[file] = target[file].replace(old.encode(), new.encode())
                with self.assertRaises(ValueError):
                    sc.inventory(changed, src)

    def test_local_binding_witnesses(self):
        bridge = sc.blocks((ROOT / sc.BRIDGE).read_bytes())
        for name, proof, expected in (
            ("lookup-shadow", "nearest-index", "≡ emit 1 ∷ []"),
            ("binding-restores", "bind-sibling", "≡ emit 2 ∷ emit 1 ∷ []"),
            ("bind-continues", "run-bind", "(emit 10 ∷ emit 1 ∷ fault 17 ∷ jump 31 ∷ emit 10 ∷ emit 2 ∷ [])"),
        ):
            with self.subTest(name=name):
                statement, term = sc.witness(bridge, name)
                self.assertTrue(statement.endswith(expected))
                self.assertIn(proof, term)
        self.assertTrue(any("run-bind-eval : " in block and "run-pipe-prefix " in block
                            for block in bridge))

    def test_local_binding_adapters(self):
        # The recursive Env references are outside the AnTT model. Check the
        # actual producer of frames and both consumers of the dispatch packet
        # independently of the 12 scored entries.
        sources = {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in (ROOT / "src").rglob("*.rt")}
        declarations = {}
        sc.rt.inventory_sources(sources, declarations=declarations)
        path, product = "src/eval.rt", "src/eval/product.rt"
        local = "impl < 'a > Env < 'a >::"
        prefix = tuple(sc.rt.tokens("""
            let mut scope = Some(self);
            let mut imports = None;
            let found = local_lookup(name, &mut |()| next_variable(&mut scope, name, &mut imports));
            if found.is_some() { return found; }
        """))
        self.assertEqual(declarations[path, local + "variable"][1][1:1 + len(prefix)], prefix)
        self.assertEqual(declarations[path, "next_variable"][1], sc.rt.tokens("""
            {
                while let Some(frame) = *scope {
                    *scope = frame.parent;
                    match &frame.binding {
                        Binding::Variable(n, v) => return Some((*n, *v)),
                        Binding::Defaults(names, null) => {
                            for n in *names {
                                if n == name { return Some((n, *null)); }
                            }
                        }
                        Binding::Imports(vars) if name != "#input_filename" => {
                            *imports = Some(*vars);
                            return None;
                        }
                        _ => {}
                    }
                }
                None
            }
        """)[0])
        self.assertEqual(declarations[path, local + "push"][1], sc.rt.tokens(
            "{ Env { runtime: self.runtime, parent: Some(self), binding, } }")[0])
        self.assertEqual(declarations[path, "bind"][1], sc.rt.tokens(
            "{ bind_in(pat, v, Some(env), env, body) }")[0])
        _, branch = declarations[path, "bind_in"]
        self.assertEqual(branch[1:3], ("match", "pat"))
        first_arm = tuple(sc.rt.tokens("Pattern::Var(name) => body(&env.push(Binding::Variable(name, v))),"))
        self.assertEqual(branch[3][1:1 + len(first_arm)], first_arm)
        var = sc.dispatch(declarations, path, "eval", "Expr::Var(name) => match env.variable(name)")
        found = tuple(sc.rt.tokens("Some(v) => emit(v),"))
        self.assertEqual(var[0][1:1 + len(found)], found)
        sc.dispatch(declarations, product, "atom", "Expr::Var(name) => env.variable(name),")
        sc.dispatch(declarations, path, "eval", """
            Expr::Bind(values, pat, body) => eval(values, input, env, &mut |v| {
                bind_step((pat, env, body.as_ref()), input, Ok(v), &mut |request: Result<_, Signal>| {
                    let (((pattern, outer, filter), original), value) = request?;
                    bind(pattern, value, outer, &mut |ctx| eval(filter, original, ctx, emit))
                })
            }),
        """)
        sc.dispatch(declarations, product, "each", """
            Expr::Bind(values, pat, body) => each(values, input, env, &mut |item| {
                bind_step((pat, env, body.as_ref()), input, item, &mut |request| match request {
                    Ok((((pattern, outer, filter), original), value))
                        if matches!(pattern, Pattern::Choices(..)) =>
                        forward(emit, &mut |out| {
                            bind(pattern, value, outer, &mut |ctx| eval(filter, original, ctx, out))
                        }),
                    Ok((((pattern, outer, filter), original), value))
                        if matches!(pattern, Pattern::Parts(_)) => {
                        let mut downstream = false;
                        let outcome = bind(pattern, value, outer, &mut |ctx| {
                            let status = each(filter, original, ctx, emit);
                            downstream = status.is_err();
                            status
                        });
                        finish_binding(outcome, downstream, &mut |event| emit(event))
                    }
                    Ok((((pattern, outer, filter), original), value)) =>
                        bind(pattern, value, outer, &mut |ctx| each(filter, original, ctx, emit)),
                    Err(signal) => emit(Err(signal)),
                })
            }),
        """)

    def test_live_reduce(self):
        sources = {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in (ROOT / "src").rglob("*.rt")}
        inputs = {p: (ROOT / p).read_bytes() for p in sc.INPUTS}
        row = sc.inventory(inputs, sources)["jq.reduce"]
        self.assertFalse(row.full)
        self.assertIsNotNone(row.binding)
        self.assertGreaterEqual(len(row.examples), 18)
        path = "src/eval/fold.rt"
        for file, old, new in [
            ("src/eval.rt", "fold::run(*each, values", "fold::run(true, values"),
            ("src/eval/product.rt", "fold::run(*project, values", "fold::run(false, values"),
            (path, "types.eval-fold-Progress.Tail y", "types.eval-fold-Progress.Tail state"),
            (path, "eval(init, input, env,", "eval(init, &Value::Null, env,"),
            (path, "reduce_turn(row, state,", "reduce_turn(row, Value::Null,"),
            (path, "Progress::Tail(x) => Ok(x)", "Progress::Tail(x) => Ok(Value::Null)"),
            (path, "next = Some(x.clone());", "if next.is_none() { next = Some(x.clone()); }"),
            (path, "eval(values, input, env,", "eval(values, seed, env,"),
            (path, "if !self.each {", "if self.each {"),
            (sc.MODEL, "pipe (step x acc)", "pipe (step acc x)"),
            (sc.MODEL, "initial env input", "initial [] input"),
            (sc.BRIDGE, "observed x (Ok (some y))", "other x (Ok (some y))"),
            (sc.BRIDGE, "(before after : S)", "(before after : g.F.Value)"),
            (sc.BRIDGE, "response before r after", "response it.args.visit.old r it.args.visit.new"),
            (sc.BRIDGE, "next ≡ at + 1 × response", "next ≡ at × response"),
            (sc.BRIDGE, "observe-turn (AdvanceVisit (Ok none))", "unrelated (AdvanceVisit (Ok none))"),
            (sc.BRIDGE, "observe-turn (AdvanceVisit (Ok (some tt)))", "unrelated (AdvanceVisit (Ok (some tt)))"),
            (sc.REPLAY, 'reduce (2,error("unused"))', "reduce (2,3)"),
            (sc.REPLAY, 'then .+$x else ((.+$x,empty)|.)', 'then . else ((.+$x,empty)|.)'),
            (sc.BRIDGE, "fold-fault = reduce-prefix", "fold-fault = unused"),
            (sc.BRIDGE, "fold-stop = run-reduce", "fold-stop = unrelated"),
            (sc.REPLAY, r"b'-1\n'", r"b'3\n-1\n'"),
        ]:
            changed, src = inputs.copy(), sources.copy()
            target = src if file in sources else changed
            with self.subTest(file=file, edit=old):
                self.assertIn(old.encode(), target[file])
                target[file] = target[file].replace(old.encode(), new.encode())
                with self.assertRaises(ValueError):
                    sc.inventory(changed, src)

    def test_catch_witnesses(self):
        self.check_witness_edits(sc.check_catch_witnesses, ("catch-success", "catch-error", "catch-break"), [
            ("body ≡ Ok tt × flag ≡ false × k ≡ h", "body ≡ Ok tt × flag ≡ true × k ≡ h"),
            ("catch-success = run-catch", "catch-success = unrelated"),
            ("catch-success = run-catch CatchHandler handler-example CatchRecord (Ok tt) false",
             "catch-success = run-catch CatchHandler handler-example CatchRecord (Ok tt) true"),
        ])

    def test_terminal_jump_only_in_pre_fix_parent(self):
        sources = {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in (ROOT / "src").rglob("*.rt")}
        inputs = {p: (ROOT / p).read_bytes() for p in sc.INPUTS}
        path = "src/eval/product.rt"
        product = sources[path].decode()
        start = product.index("let result = each(body, input, env, &mut |item| match item {")
        end = product.index("catch_step(result, downstream,", start)
        product = product[:start] + """let result = eval(body, input, env, &mut |v| {
                try_emit(v, &mut downstream, &mut |x| emit(Ok(x)))
            });
            """ + product[end:]
        sources[path] = product.encode()
        with self.assertRaises(ValueError):
            sc.inventory(inputs, sources, previous=True)
        sources[path] = product.replace("fn try_signal<", "fn other<").encode()
        self.assertTrue(sc.inventory(inputs, sources, previous=True)["jq.catch"].full)
        with self.assertRaises(ValueError):
            sc.inventory(inputs, sources)

    def test_live_catch(self):
        sources = {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in (ROOT / "src").rglob("*.rt")}
        inputs = {p: (ROOT / p).read_bytes() for p in sc.INPUTS}
        catch = sc.inventory(inputs, sources)["jq.catch"]
        self.assertTrue(catch.full)
        self.assertGreaterEqual(len(catch.examples), 13)
        product = "src/eval/product.rt"
        sender = """fn try_emit<T: Drop, E: Drop, F: FnMut(T) -> Result<(), E> + std::marker::Unconditional>(
    value: T, downstream: &mut bool, emit: &mut F,
) -> Result<(), E>"""
        for file, old, new in [
            ("src/eval.rt", "Expr::Try(..) | Expr::Label", "Expr::Try(..) if true => Ok(()), Expr::Label"),
            (product, "Expr::Try(body, catch) => {", "Expr::Try(..) => Ok(()), Expr::Try(body, catch) => {"),
            (product, sender, sender.replace("E: Drop, ", "").replace("Result<(), E>", "Flow")),
            (product, "let result = emit(value);", "let result = emit(value).or(Ok(()));"),
            (product, "assert!(matches!(result, Err(Signal::Error(Value::Int(17)))))", "assert!(result.is_err())"),
            (product, "try_emit(v, &mut downstream", "try_emit(input, &mut downstream"),
            (product, "try_signal(s, &mut downstream", "skip_signal(s, &mut downstream"),
            (product, "try_emit(id, downstream, jump)", "Err(Signal::Break(id))"),
            (product, "F-FnMut.post jump.old id result jump.new", "jump.new ≡ jump.old"),
            (product, "assert_eq!(trace, vec![1, -31, 73]);", "assert!(!trace.is_empty());"),
            (sc.BRIDGE, "JumpSent g.F-FnMut.post", "JumpSent other"),
            (sc.BRIDGE, "JumpRecord reply h (jump i) r k = r ≡ reply × k ≡ h ++ (i ∷ [])",
             "JumpRecord reply h (jump i) r k = r ≡ reply × k ≡ h"),
            (sc.BRIDGE, "inl (step.0, inl step.1.0, run-catch", "inl (step.0, inl step.1.0, other"),
            (sc.BRIDGE, "catch-reject : Run", "missing-reject : Run"),
            (sc.BRIDGE, "catch-continue : Run", "missing-continue : Run"),
            (sc.REPLAY, "try (input,break $o,input) catch 9", "try (input,break $o) catch 9"),
            (product, "catch_step(result, downstream,", "catch_step(result, false,"),
            (product, "each(catch, &catch_value(v, &mut catch_message)", "each(catch, input"),
            (product, "downstream.new ≡ true ↔ result ≢ Ok tt", "downstream.new ≡ true"),
            (product, "result ≡ v × make.new ≡ make.old", "result ≡ v"),
            (product, "F-FnMut.post make.old s result make.new", "make.new ≡ make.old"),
            (product, "ensures message { result ≡ (7, s) }", "ensures message { result ≡ (7, []) }"),
            # No extra concrete transformation may sit between the checked move and the handler.
            (product, "each(catch, &catch_value(v, &mut catch_message), env, emit)",
             "{ let mut x = catch_value(v, &mut catch_message); if let Value::Int(n) = &mut x { *n = 17; } "
             "each(catch, &x, env, emit) }"),
            ("src/ops.rt", "ghost Str = { λ s. (7, s) }", "ghost Str = { λ s. (7, []) }"),
            (product, "result ≡ body × handle.new ≡ handle.old", "result ≡ body"),
            (product, "assert!(matches!(flow, Err(Signal::Break(31))))", "assert!(flow.is_err())"),
            (product, "fn catch_preserves_concrete_payloads", "fn missing_payloads"),
            (product, "fn catch_distinguishes_body_input", "fn missing_diagnostics"),
            (sc.MODEL, "tryCatch (fault e ∷ xs) g = g e", "tryCatch (fault e ∷ xs) g = g e ++ tryCatch xs g"),
            (sc.MODEL, "mark (g e) ++ (none ∷ lowered xs g)", "mark (g e) ++ lowered xs g"),
            (sc.MODEL, "pub try-lowering :", "pub unused :"),
            (sc.BRIDGE, "Sent h v (Ok tt) false next × BodyRun xs next body flag k", "⊥"),
            (sc.BRIDGE, "run-catch g.F-FnMut.post", "unused g.F-FnMut.post"),
            (sc.BRIDGE, "(observed jaq_identity (Token", "(unused jaq_identity (Token"),
            (sc.BRIDGE, "handler-run post (handler e)", "handler-run post []"),
            (sc.BRIDGE, "inr (Break {ℓ} V i, inr record", "inr (Break {ℓ} V i, inl record"),
            (sc.BRIDGE, "CatchRecord _ (jump _) _ _ = ⊥", "CatchRecord _ (jump _) _ _ = ⊤"),
            (sc.BRIDGE, "body ≡ Ok tt × flag ≡ false × k ≡ h", "body ≡ Ok tt × flag ≡ true × k ≡ h"),
            (sc.BRIDGE, "catch-success : Run", "uncounted : Run"),
            (sc.BRIDGE, "catch-break = run-catch", "catch-break = unrelated"),
            (sc.BRIDGE, "catch-error : Run", "uncounted : Run"),
            (sc.BRIDGE, "1 ∷ 17 ∷ 18 ∷ []", "1 ∷ 18 ∷ 17 ∷ []"),
            (sc.REPLAY, "try (1,break $out,2) catch 9", "try (1,break $out,2) catch empty"),
            (sc.REPLAY, "try ((try . catch 9) | error(.)) catch .", "try . catch ."),
            (sc.REPLAY, "try (1,error(.),2) catch .", "try (1,error(.),2) catch 17"),
        ]:
            changed, src = inputs.copy(), sources.copy()
            target = src if file in sources else changed
            with self.subTest(file=file, edit=old):
                self.assertIn(old.encode(), target[file])
                target[file] = target[file].replace(old.encode(), new.encode())
                with self.assertRaises(ValueError):
                    sc.inventory(changed, src)

    def test_fixed_updates_reach_the_current_array(self):
        sources = {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in (ROOT / "src").rglob("*.rt")}
        # Parse the real module graph. A dead call or a comment must not
        # authorize stale roots, skipped callbacks or a missing output.
        for path, old, new in [
            ("src/eval.rt", "update::assign(*kind, place, rhs, input, env, emit)", "Ok(())"),
            (sc.UPDATE_PATH, "eval(rhs, v, env, out)", "eval(rhs, input, env, out)"),
            (sc.UPDATE_PATH, "edits::remove(current, paths, env, emit)", "emit(&current)"),
            (sc.UPDATE_PATH, "apply(right, current, env, change, emit)", "apply(right, input, env, change, emit)"),
            (sc.UPDATE_PATH, "paths::prepare(base, path, input, env)?", "paths::prepare(base, path, input, env)"),
            (sc.UPDATE_PATH, "steps(path, keys, old.as_ref().unwrap_or(child)", "steps(path, keys, child"),
            (sc.UPDATE_PATH, "if matches!(step.lookup, Lookup::Each)",
             "if step.range { return emit(v); } if matches!(step.lookup, Lookup::Each)"),
            (sc.UPDATE_PATH, "indexed(v, key, step.optional, env, &mut descend, emit)", "Ok(())"),
            (sc.UPDATE_PATH, "edit_slot(out, j, &mut |v| first(v, env, change))?",
             "out /* edit_slot(out, j, &mut |v| first(v, env, change))? */"),
            (sc.UPDATE_PATH, "requires { index < length items }", "requires { index < 0 }"),
            (sc.UPDATE_PATH, "slot.new ≡ Some value", "slot.new ≡ slot.new"),
            (sc.UPDATE_PATH, "return emit(&Value::array(out));", "return Ok(());"),
            (sc.UPDATE_PATH, "calls::stopped(r, id)?;", "let _ = r;"),
        ]:
            declarations = {}
            altered = sources[path].replace(old.encode(), new.encode(), 1)
            self.assertNotEqual(altered, sources[path], old)
            sc.rt.inventory_sources({**sources, path: altered}, declarations=declarations)
            with self.subTest(change=old), self.assertRaises(ValueError):
                sc.check_update_route(declarations)

    def test_fixed_updates_need_each_order_and_the_visited_values(self):
        original = (ROOT / sc.BRIDGE).read_bytes()
        sc.check_update_witnesses(sc.blocks(original))
        for edit in ["int-tag 0 ≡ int-tag 1", "editView int-tag (choose-edit 1)", "edit-erasure :"]:
            altered = original.replace(edit.encode(), b"changed")
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                sc.check_update_witnesses(sc.blocks(altered))
        for name, _, _, _, left, right in sc.UPDATE_WITNESSES:
            term = next(line for line in original.splitlines() if line.startswith(name.encode() + b" = "))
            for replacement in [b"", term + b"\n" + term,
                                term.replace(f"({right}, refl".encode(), f"({left}, refl".encode())]:
                with self.subTest(example=name, replacement=replacement), self.assertRaises(ValueError):
                    sc.check_update_witnesses(sc.blocks(original.replace(term, replacement)))

    def test_fixed_updates_retain_slot_and_sequence_equations(self):
        sources = {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in (ROOT / "src").rglob("*.rt")}
        inputs = {p: (ROOT / p).read_bytes() for p in sc.INPUTS}
        old = sc.inventory(inputs, sources)
        self.assertFalse(old["jq.update"].full)
        self.assertIsNotNone(old["jq.update"].binding)
        expected, changed = sc.jq_transition()
        key = "jq.update"
        self.assertEqual(len(expected[key]), 15)
        originals = [case for rule, case in changed if rule == key]
        self.assertEqual(len(originals), 8)
        self.assertTrue(sc.retained_examples(key, originals, old[key].examples))
        self.assertFalse(sc.retained_examples(key, originals, old[key].examples[:-1]))
        self.assertFalse(sc.retained_examples(key, [("empty", b"", b"")], old[key].examples))
        for path, before, after in [
            (sc.SPECS, "take i xs ++ drop (suc i) xs", "take i xs ++ drop i xs"),
            (sc.SPECS, "editView view (Some y) = Some (view y)", "editView view (Some y) = None"),
            (sc.SPECS, "EditTrace (applySlot xs i (choose x))", "EditTrace xs"),
            (sc.MODEL, "some ys ↦ update ys rest choose", "some ys ↦ update xs rest choose"),
            (sc.MODEL, "replaceHead xs none = xs", "replaceHead xs none = []"),
            (sc.MODEL, "firstChoice (x ∷ _) = some x", "firstChoice (x ∷ _) = none"),
        ]:
            edited = inputs[path].replace(before.encode(), after.encode())
            with self.subTest(edit=before), self.assertRaisesRegex(ValueError, "changed clause or model"):
                sc.compare(old, sc.inventory({**inputs, path: edited}, sources))

    def test_map_contract_dependencies_are_compared(self):
        sources = {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in (ROOT / "src").rglob("*.rt")}
        inputs = {p: (ROOT / p).read_bytes() for p in sc.INPUTS}
        previous = sc.inventory(inputs, sources)
        for old, new in [
            ("collect label [] a = Ok a", "collect label [] a = Ok []"),
            ("Contributes label (meaning x) old r next", "⊤"),
            ("r ≡ Err e × k ≡ h", "r ≡ Err e × k ≡ k"),
        ]:
            altered = inputs[sc.SPECS].replace(old.encode(), new.encode())
            with self.subTest(edit=old), self.assertRaisesRegex(ValueError, "changed clause or model"):
                sc.compare(previous, sc.inventory({**inputs, sc.SPECS: altered}, sources))

    def test_serial_contract_dependencies_are_compared(self):
        sources = {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in (ROOT / "src").rglob("*.rt")}
        inputs = {p: (ROOT / p).read_bytes() for p in sc.INPUTS}
        previous = sc.inventory(inputs, sources)
        inputs[sc.SPECS] = inputs[sc.SPECS].replace(b"status score prior [] = prior", b"status score prior [] = 4")
        with self.assertRaisesRegex(ValueError, "changed clause or model"):
            sc.compare(previous, sc.inventory(inputs, sources))

    def test_retention_includes_status_diagnostics_and_all_equations(self):
        witness = b'(".", b"bad", b"", "-c", 5, b"error")'
        plain = b'(".", b"1", b"1")'
        both = data()
        both[sc.REPLAY] = REPLAY.replace(plain, plain + b", " + witness)
        old = sc.inventory(both, SOURCES)
        for edited in (REPLAY, both[sc.REPLAY].replace(b", 5,", b", 4,"),
                       both[sc.REPLAY].replace(b"error", b"fault")):
            with self.assertRaisesRegex(ValueError, "lost regression evidence"):
                sc.compare(old, sc.inventory({**both, sc.REPLAY: edited}, SOURCES))
        spec = ["abbrev pub pipe : A", "pipe [] g = []", "pipe (x :: xs) g = append x xs"]
        _, body = sc.definition(spec, "pipe", r" .*: .+", equations=True)
        self.assertEqual(body.splitlines(), spec[1:])

    def test_retention_uses_ids_and_evidence(self):
        old = sc.inventory(data(), SOURCES)
        sc.compare(None, old)
        sc.compare(None, None)
        with self.assertRaisesRegex(ValueError, "removed"):
            sc.compare(old, None)
        for change in [
            lambda d: first(d).pop("proof"),
            lambda d: first(d).update(reference="Other table"),
            lambda d: first(d).update(partial=first(d).pop("proof")),
            lambda d: d["rules"].append(dict(id="jq.next", reference="Table 6")),
        ]:
            doc = deepcopy(MANIFEST)
            change(doc)
            with self.assertRaises(ValueError):
                sc.compare(old, sc.inventory(data(doc), SOURCES))
        for path, before, after in [
            (sc.REPLAY, b'b"1"', b'b"2"'),
            (sc.MODEL, b"identity : A", b"identity : B"),
        ]:
            changed = data()
            changed[path] = changed[path].replace(before, after)
            with self.assertRaises(ValueError):
                sc.compare(old, sc.inventory(changed, SOURCES))


class Controls(unittest.TestCase):
    def test_local_controls_have_no_rule_credit(self):
        actual = [f"local.{kind}/{label}" for kind, label, _, _ in MUTANTS if kind in LOCAL]
        self.assertCountEqual(actual, sc.LOCAL_CONTROLS)
        self.assertIn("local.prepared/deferred-key-read", actual)
        self.assertTrue(all(f"jq.{kind}" not in sc.CONTROLS for kind in LOCAL))

    def test_duplicating_a_fault_cannot_replace_another(self):
        sources = {path: (ROOT / path).read_text() for path, _, _ in TARGETS.values()}
        validate(MUTANTS, sources)
        name, label, old, change = MUTANTS[0]
        for duplicate in ((name, label, old, MATCH + " "), (name, "swallowed-error", old, change),
                          (name, "unchanged", old, MATCH),
                          (name, "same-edit", " " + old, " " + change)):
            with self.assertRaises(ValueError):
                validate([MUTANTS[0], duplicate], sources)

    def test_offline_control_checks_the_effect_and_not_a_type_error(self):
        failure = ("error: `cli-text_file` has goals that its tactic doesn't prove\n"
                   "   --> src/cli.rt:164:1\n    goal bind-effects, line 165 : DoesNoOther bind limit\n")
        rejected("offline", "", 1, failure)
        for wrong in [failure.replace("bind-effects", "bind-allowed"),
                      failure.replace("DoesNoOther", "DoesNoMore"), "error: unknown UdpSocket"]:
            with self.assertRaises(ValueError):
                rejected("offline", "", 1, wrong)

    def test_effect_control_needs_the_expected_call_site(self):
        failure = ("error: `install` has goals that its tactic doesn't prove\n"
                   "   --> src/main.rt:971:1\n    goal rename-allowed, line 992 : DoesNoMore call limit\n")
        rejected("install", "", 1, failure)
        for wrong in [failure.replace("install", "write"), failure.replace("main.rt", "json.rt"),
                      failure.replace("rename-allowed", "remove-allowed"), failure + failure,
                      failure.replace("DoesNoMore", "Other"), failure + "    goal unexpected, line 1\n"]:
            with self.assertRaises(ValueError):
                rejected("install", "", 1, wrong)
        with self.assertRaises(ValueError):
            rejected("install", "", 0, failure)

    def test_targeted_rejections(self):
        for kind, symbol in [
            ("filtered", "aggregate-ordered-feed-returns-clause-route"),
            ("maxima", "aggregate-winner-replace_best-returns-clause-decision"),
            ("ends", "aggregate-ordered-remember-returns-clause-ends"),
            ("column", "aggregate-ordered-project-returns-clause-one"),
            ("leaf", "json-remember_hit-returns-clause-replace"),
            ("publish", "output-batch-settle-returns-clause-outcome"),
            ("files", "file_jobs-next-returns-clause-order"),
            ("jobs", "file_jobs-combine-returns-clause-turn"),
            ("channel", "file_jobs-window-coalesce-returns-clause-channel"),
            ("simd", "json-scan-mask_index-returns-clause-mask"),
            ("comma", "eval-eval_comma-returns-clause-comma"),
            ("pipe", "eval-pipe_step-returns-clause-dispatch"),
            ("reduce", "eval-fold-reduce_turn-returns-clause-advance"),
            ("catch", "eval-product-catch_step-returns-clause-dispatch"),
            ("map", "eval-calls-map_result-returns-clause-one"),
            ("computed", "eval-paths-index_step-returns-clause-indexed"),
            ("prepared", "eval-paths-key_result-returns-clause-dispatch"),
            ("scope", "validate-same_symbol-returns-clause-symbol"),
            ("scope2", "validate-same_symbol-returns-clause-symbol"),
            ("binding", "eval-local_lookup-returns-clause-nearest"),
            ("binding2", "eval-bind_step-returns-clause-scoped"),
            ("constructor", "eval-constructor-returns-clause-one"),
            ("array_push", "eval-array_push-returns-clause-one"),
            ("array_collect", "eval-array_collect-returns-clause-collection"),
            ("field_pair", "eval-field_pair-returns-clause-order"),
            ("object_key", "json-object_key-returns-clause-split"),
            ("write_slot", "json-write_slot-returns-clause-order"),
            ("update", "eval-update-edit_slot-returns-clause-pathless"),
            ("recursion", "eval-machine-restart-returns-clause-lexical"),
            ("stream", "serial_records-records-preserved"),
            ("planner", "planner-constant_default-returns-clause-independent"),
            ("path-key", "json-retain_path_key-returns-clause-selected"),
        ]:
            proof = symbol + " g it =\n    grind_qf\nother x = grind_qf\n"
            failure = "error: `grind_qf` finds no proof\n  --> proofs/Lib.antt:2:5\n"
            rejected(kind, proof, 1, failure)
            with self.assertRaises(ValueError):
                rejected(kind, proof, 1, failure.replace(":2:", ":3:"))

    def test_counterexample_requires_one_error_at_the_expected_goal(self):
        proof = "eval-eval_leaf-returns-clause-identity g it =\n    grind_qf\nother x = grind_qf\n"
        failure = ("error: change the statement, or bring in a hypothesis that rules out the values shown "
                   "— `grind_qf`: the goal does not follow.\n    --> proofs/Lib.antt:2:5\n")
        rejected("identity", proof, 1, failure)
        for output in [
            failure.replace("Lib.antt", "Semantics.antt"),
            failure.replace(":2:", ":3:"),
            failure.replace("the goal does not follow.", "unrelated error"),
            failure.replace("`grind_qf`", "`grind`"),
            failure.replace("error: ", "error: unknown field\n"),
            failure + "error: unknown field\n",
            failure + "  --> src/eval.rt:1:1\n",
        ]:
            with self.subTest(output=output), self.assertRaises(ValueError):
                rejected("identity", proof, 1, output)

    def test_rejection_must_be_at_the_checked_obligation(self):
        bridge = ("eval-eval_leaf-returns-clause-identity g it matched =\n"
                  "    grind_qf\n"
                  "eval-eval_leaf-returns-clause-empty g it matched =\n"
                  "    grind_qf\n")
        failure = "error: `grind_qf` finds no proof\n  --> proofs/Lib.antt:2:5\n"
        rejected("identity", bridge, 1, failure)
        for status, output in [
            (0, failure), (2, failure), (-9, failure),
            (1, failure.replace(":2:", ":4:")),
            (1, failure.replace("Lib.antt", "Semantics.antt")),
            (1, failure.replace("`grind_qf` finds no proof", "unknown field")),
            (1, failure + failure),
        ]:
            with self.subTest(status=status, output=output), self.assertRaises(ValueError):
                rejected("identity", bridge, status, output)


class Dispatch(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "GITHUB_"))}
        for who in ("AUTHOR", "COMMITTER"):
            self.env[f"GIT_{who}_NAME"] = "fixture"
            self.env[f"GIT_{who}_EMAIL"] = "fixture@example.invalid"
        for name, content in {**data(), **SOURCES}.items():
            self.put(name, content)

    def put(self, name, content):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(content)
        return path

    def test_checked_and_verified_are_separate(self):
        for script in ("semantic_coverage", "contract_coverage", "native_loss"):
            name = f"scripts/{script}.py"
            shutil.copy(ROOT / name, self.root / name)
        # This two-leaf fixture predates the printed tables. The full
        # checkout and its extra replay are tested in printed_rules_checks.
        self.put("scripts/printed_rules.py", b"""import semantic_coverage
class Fixture:
    def index(self): return {}
    def report(self, *, verified): return ""
    def additional_replays(self): return {}
def checkout(root):
    return semantic_coverage.checkout(root), Fixture()
""")

        def run(*args, fail=False):
            result = subprocess.run([sys.executable, "-B", "scripts/semantic_coverage.py", *args],
                                    cwd=self.root, env=self.env, text=True, capture_output=True)
            self.assertEqual(result.returncode, int(fail), result)
            if fail or "--core" not in args:
                self.assertNotIn("Verified semantic", result.stdout)
            return result.stdout

        self.assertIn("Semantic candidates: 2/12", run("--check"))
        self.assertEqual(sorted(json.loads(run("--json"))["candidates"]), ["jq.empty", "jq.identity"])
        core = ("--core", "./bazel-bin/rjaq")
        tool = b'#!/bin/sh\nif [ "$2" != empty ]; then cat; fi\n'
        for binary in ("rjaq", "rjaq_test_harness"):
            self.put("bazel-bin/" + binary, tool).chmod(0o755)
            self.put("bazel-bin/" + binary + ".verdict", tool)
        tests = b"0000000000000001 rjaq::eval::identity_preserves_input_and_signal\n0000000000000002 rjaq::eval::empty_skips_the_consumer\n"
        self.put("bazel-bin/rjaq.tests.test-list", tests)
        log = b"ok rjaq::eval::identity_preserves_input_and_signal\nok rjaq::eval::empty_skips_the_consumer\n2 passed, 0 failed\n"
        self.put("bazel-testlogs/rjaq_test/test.log", log)
        self.assertIn("Verified semantic rules: 2/12", run(*core))
        partial = deepcopy(MANIFEST)
        first(partial)["partial"] = first(partial).pop("proof")
        self.put(sc.RULES, data(partial)[sc.RULES])
        self.assertIn("Verified semantic rules: 1/12", run(*core))
        # A narrower claim must retain its existing negative controls.
        self.put(sc.MUTATIONS, data()[sc.MUTATIONS].partition(b"\n")[2])
        run(*core, fail=True)
        self.put(sc.MUTATIONS, data()[sc.MUTATIONS])
        self.put(sc.RULES, data()[sc.RULES])
        for file, bad in [
            ("bazel-bin/rjaq.verdict", b"wrong"),
            ("bazel-bin/rjaq_test_harness.verdict", b"wrong"),
            ("bazel-bin/rjaq.tests.test-list", tests.partition(b"\n")[2]),
            ("bazel-testlogs/rjaq_test/test.log", log.partition(b"\n")[2]),
            (sc.REPLAY, REPLAY.replace(b'b"1", b"1"', b'b"1", b"0"')),
            (sc.REPLAY, REPLAY.replace(b"Semantic replay passed", b"only a subset")),
            (sc.MUTATIONS, b"raise SystemExit(3)"),
            (sc.MUTATIONS, b"pass"),
            (sc.MUTATIONS, data()[sc.MUTATIONS].replace(b"local.prepared/", b"jq.prepared/")),
            (sc.MUTATIONS, data()[sc.MUTATIONS].replace(b"swallowed-error", b"missing-input")),
        ]:
            path = self.root / file
            original = path.read_bytes()
            path.write_bytes(bad)
            with self.subTest(file=file):
                run(*core, fail=True)
            path.write_bytes(original)
        (self.root / sc.RULES).unlink()
        run("--check", fail=True)

    def test_actual_pr_and_standalone_queue_trees(self):
        from retention_checks import History

        history = History()
        history.setUp()
        self.addCleanup(history.doCleanups)

        def tree(doc):
            history.git("read-tree", history.base)
            for name, content in {**data(doc), **SOURCES}.items():
                history.git("update-index", "--add", "--cacheinfo", f"100644,{history.blob(content)},{name}")
            return history.git("write-tree")

        pending = deepcopy(MANIFEST)
        first(pending).pop("proof")
        without = tree(pending)
        full = tree(MANIFEST)
        history.base = history.commit(without, "old")
        tip = history.commit(full, "proof", history.base)
        merged = history.commit(full, "test", history.base, tip)
        self.assertIn("1/12 -> 2/12", history.event(history.base, tip, merged).stdout)
        # The final tree matches the base but has lost a proof supplied by
        # the first reviewed member. Comparing only the PR base would pass.
        revert = history.commit(without, "drop", tip)
        batch = history.batch({661: tip, 663: revert})
        failure = history.event(**batch, depth=2, fails=True)
        self.assertIn("queue member #661 semantic", failure.stderr)
        self.assertIn("lost proof binding", failure.stderr)
        bad = history.commit(without, "bad test merge", tip, merged)
        self.assertIn("PR semantic", history.event(tip, merged, bad, fails=True).stderr)

    def test_push_checks_committed_trees_and_bootstrap(self):
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=self.root, env=self.env, text=True).strip()

        def revision(*parents):
            git("add", "-A")
            return git("commit-tree", git("write-tree"), "-m", "fixture",
                       *(a for p in parents for a in ("-p", p)))

        def compare(base, tip, lost=False):
            git("update-ref", "HEAD", tip)
            path = Path(self.root.parent, self.root.name + "-event.json")
            self.addCleanup(path.unlink, missing_ok=True)
            path.write_text(json.dumps({"before": base, "after": tip}))
            summary = path.with_suffix(".summary")
            self.addCleanup(summary.unlink, missing_ok=True)
            env = dict(self.env, GITHUB_EVENT_NAME="push", GITHUB_EVENT_PATH=str(path), GITHUB_SHA=tip,
                       GITHUB_STEP_SUMMARY=str(summary))
            run = subprocess.run([sys.executable, "-B", ROOT / "scripts/contract_delta.py", "--ci"],
                                 cwd=self.root, env=env, text=True, capture_output=True)
            self.assertEqual(run.returncode, int(lost), run)
            if not lost:
                self.assertIn("Semantic candidates against", summary.read_text())
                self.assertIn("0/12 -> 2/12", summary.read_text())
            return run.stderr + run.stdout

        git("init", "--quiet")
        (self.root / sc.RULES).unlink()
        (self.root / sc.REPLAY).unlink()
        (self.root / sc.MUTATIONS).unlink()
        old = revision()
        self.put(sc.RULES, data()[sc.RULES])
        self.put(sc.REPLAY, REPLAY)
        self.put(sc.MUTATIONS, data()[sc.MUTATIONS])
        first_tree = revision(old)
        self.assertIn("0/12 -> 2/12 (0.00% -> 16.67%, +2 rules, +16.67 percentage points)",
                      compare(old, first_tree))
        lost = deepcopy(MANIFEST)
        first(lost).pop("proof")
        path = self.put(sc.RULES, data(lost)[sc.RULES])
        bad = revision(first_tree)
        path.write_bytes(data()[sc.RULES])
        self.assertIn("lost proof binding", compare(first_tree, bad, True))
        path.unlink()
        self.assertIn("missing", compare(first_tree, revision(first_tree), True))
        path.symlink_to("other")
        self.assertIn("regular semantic", compare(first_tree, revision(first_tree), True))


if __name__ == "__main__":
    unittest.main()
