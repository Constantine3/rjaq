#!/usr/bin/env python3
"""Check reviewed semantic bindings offline. Only the final core stage runs the candidate."""
import argparse
import ast
from dataclasses import dataclass
from functools import cache
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

import contract_coverage as rt
import native_loss

ROOT = Path(__file__).resolve().parents[1]
RULES = "scripts/semantic-rules.json"
MODEL = "proofs/Semantics.antt"
BRIDGE = "proofs/Lib.antt"
SPECS = "specs/Lib.antt"
REPLAY = "tests/semantic_replay.py"
MUTATIONS = "tests/semantic_mutations.py"
CONTROLS = {
    "jq.identity": ("missing-input", "swallowed-error"),
    "jq.empty": ("extra-output",),
    "jq.comma": ("swapped-branches",),
    "jq.pipe": ("dropped-result", "dropped-signal"),
    "jq.map": ("extra-flatten",),
    "jq.reduce": ("stale-accumulator",),
    "jq.update": ("shifted-deletion",),
    "jq.recursion": ("stale-locals",),
    "jq.catch": ("swallowed-break",),
    "rjaq.stream": ("replayed-record",),
    "rjaq.planner": ("sibling-default", "lost-match"),
}
# A local obligation can reject a production fault without establishing
# a full rule. Only a separate correspondence can earn printed credit.
LOCAL_CONTROLS = (
    "local.offline/unexpected-socket",
    "local.install/rename-on-error",
    "local.simd/ignored-control",
    "local.channel/mixed-streams",
    "local.jobs/lost-error",
    "local.files/last-first",
    "local.publish/lost-write-error",
    "local.leaf/inverted-hit",
    "local.column/lost-prefix",
    "local.ends/lost-first",
    "local.maxima/first-max-tie",
    "local.filtered/lost-filter-error",
    "local.computed/key-as-input",
    "local.protected/bypassed-product",
    "local.write_slot/first-value-wins",
    "local.object_key/big-key-coercion",
    "local.field_pair/reversed-field",
    "local.array_collect/partial-array",
    "local.array_push/last-only",
    "local.constructor/missing-constructor",
    "local.binding2/bound-as-input",
    "local.binding/lost-nearest",
    "local.scope2/mixed-namespaces",
    "local.scope/ignored-arity",
    "local.prepared/deferred-key-read",
)
INPUTS = (RULES, MODEL, BRIDGE, SPECS, REPLAY, MUTATIONS, "scripts/semantic_coverage.py")
SOURCE = "https://arxiv.org/pdf/2403.20132v2"
# Initial scope. The parent comparison also protects every subsequent addition.
REQUIRED = set("""
jq.identity jq.empty jq.comma jq.pipe jq.select jq.map jq.reduce jq.update jq.recursion jq.catch
rjaq.stream rjaq.planner
""".split())


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(pairs):
    data = {}
    for key, value in pairs:
        require(key not in data, f"duplicate key {key!r}")
        data[key] = value
    return data


def cases(source, name="CASES"):
    # Read reviewed examples as data. Never import or run code from a Git snapshot.
    try:
        tree = ast.parse(source)
        assignments = [node for node in tree.body if isinstance(node, ast.Assign)
                       and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)]
        require(len(assignments) == 1 and isinstance(assignments[0].value, ast.Dict),
                f"{REPLAY} needs one literal {name} dictionary")
        table = assignments[0].value
        result = unique((ast.literal_eval(k), ast.literal_eval(v)) for k, v in zip(table.keys, table.values))
    except (SyntaxError, TypeError) as error:
        raise ValueError(f"invalid {REPLAY}: {error}") from error
    for name, rows in result.items():
        options = ("-c", "-ec", "-nc") if name == "jq.catch" else ("-c", "-ec")
        require(isinstance(rows, list) and rows and all(
            isinstance(r, tuple) and len(r) in (3, 6) and isinstance(r[0], str) and r[0].strip()
            and isinstance(r[1], bytes) and isinstance(r[2], bytes)
            and (len(r) == 3 or (r[3] in options and type(r[4]) is int
                                and 0 <= r[4] < 256 and isinstance(r[5], bytes))) for r in rows),
            f"{name} needs explicit query, input and output bytes")
    return result


def calls(items, name):
    for i, token in enumerate(items):
        if isinstance(token, tuple):
            if i and items[i - 1] == name and token[0] == "(":
                return True
            if calls(token[1:-1], name):
                return True
    return False


def blocks(source):
    # Follow the project's top-level AnTT layout. A comment or an occurrence
    # in an unrelated theorem cannot supply an import, definition or proof.
    text = re.sub(r"--[^\n]*", "", source.decode())
    require("{-" not in text and '"' not in text, "unsupported AnTT block comment or literal")
    return [" ".join(b.split()) for b in re.split(r"\n(?=\S)", text) if b.strip()]


def definition(items, name, signature, *, equations=False):
    headers = [b for b in items if re.fullmatch(r"(?:abbrev )?pub " + re.escape(name) + signature, b)]
    bodies = [b for b in items if b.startswith(name + " ") and " = " in b]
    require(len(headers) == 1 and bodies and (equations or len(bodies) == 1),
            f"missing or ambiguous AnTT definition {name}")
    return headers[0], "\n".join(bodies)


# The two initial rules share a function. Their names alone cannot distinguish
# a swapped branch, a dummy consumer or a proof of the other equation.
LEAVES = {
    "jq.identity": ("identity", "eval::identity_preserves_input_and_signal", ".",
                    "{ expr.now ≡ types.parser-Expr.Id → F-FnMut.post emit.old input result emit.new }",
                    r"identity (\w+) = emit \1 ∷ \[\]"),
    "jq.empty": ("empty", "eval::empty_skips_the_consumer", "empty",
                 "{ expr.now ≡ types.parser-Expr.Empty → result ≡ Ok tt × emit.new ≡ emit.old }",
                 r"empty \w+ = \[\]"),
}


def check_leaf(key, binding, declarations, test, clause, equation, proof, examples):
    symbol, native, query, guarantee, model = LEAVES[key]
    path = "src/eval.rt"
    require(binding["file"] == path and binding["function"] == "eval_leaf"
            and binding["clause"] == binding["model"]["name"] == symbol
            and test.module + "::" + test.test == "rjaq::" + native and calls(test.body, "run_cli"),
            f"{key} needs its own production clause, model and evaluator test")
    require(clause == rt.tokens(guarantee)[0] and re.fullmatch(model, equation),
            f"{key} does not match the reviewed equation")
    # Demand the direct return from the live match arm. A helper elsewhere,
    # an unused call or a call after an early return cannot satisfy this.
    arm = tuple(rt.tokens("Expr::Id | Expr::Empty => eval_leaf(expr, input, &mut |v| emit(v)),"))
    _, body = declarations[path, "eval"]
    require(len(body) == 5 and body[1:3] == ("match", "expr") and body[3][1:1 + len(arm)] == arm,
            f"{key} bypasses production dispatch")
    _, run = declarations[path, "run_cli"]
    dispatch = tuple(rt.tokens("match eval(expr, input, &root, &mut |v| emit(v).map_err(Signal::Output))"))
    setup = tuple(rt.tokens("let root = Env { runtime, parent: None, binding: Binding::Root, };"))
    require(run[1:-2] == setup + dispatch, f"{key} bypasses run_cli dispatch")
    observation = ("let observed : Delivers g.F-FnMut.post it.args.emit.old it.if-matches.value "
                   f"it.args.emit.new (jaq_{symbol} it.args.input) = ")
    require(observation in proof and proof.endswith(" in observed" + (".lower" if symbol == "empty" else "")),
            f"{key} must return its stream observation")
    require(any(q == query and source.strip() and output == (source if query == "." else b"")
                for q, source, output, *extra in examples if not extra), f"{key} needs a direct CLI witness")


# The operands may emit several items, including a fault an intermediate
# consumer accepts. Check that both evaluator entries use the reviewed step.
COMPOSITIONS = {
    "jq.comma": ("eval_comma", "comma", "comma_preserves_input_order_and_stop", """
        { ((middle : F) × F-FnMut.post visit.old (left, input) (Ok tt) middle
            × F-FnMut.post middle (right, input) result visit.new) ⊎
          ((err : E) × F-FnMut.post visit.old (left, input) (Err err) visit.new
            × result ≡ Err err) }
    """),
    "jq.pipe": ("pipe_step", "dispatch", "pipe_forwards_values_and_signals_in_order", """
        { ((v : _) → item ≡ Ok v → F-FnMut.post next.old (Ok (right, v)) result next.new) ×
          ((s : _) → item ≡ Err s → F-FnMut.post next.old (Err s) result next.new) }
    """),
}


def dispatch(declarations, path, name, arm, *, subject="expr"):
    _, body = declarations[path, name]
    require(len(body) == 5 and body[1:3] == ("match", subject), f"expected direct match in {name}")
    items = body[3][1:-1]
    pattern = tuple(rt.tokens(arm))
    # An earlier arm for the same variant could shadow the reviewed call.
    places = [i for i, token in enumerate(items) if token == pattern[2]]
    require(len(places) == 1, f"expected one {name} arm for {pattern[2]}")
    start = places[0] - 2
    wildcard = any(token == "=>" and isinstance(items[i - 1], str) and items[i - 2] != "::"
                   for i, token in enumerate(items[:start]))
    # A guard can mention the variant inside a macro or a grouped expression.
    # Its tokens are nested, so the top-level variant count cannot rule it out.
    guarded = any(t == "if" and items[i - 1] != "=>" for i, t in enumerate(items[:start]))
    require(not (wildcard or guarded) and items[start:start + len(pattern)] == pattern,
            f"{name} must dispatch {pattern[2]} to its production step")
    return items[start + len(pattern):]


def witness(bridge, name):
    # blocks() has removed comments and normalized each top-level declaration.
    # The statement and its single proof must belong to the same example.
    parts = [b for b in bridge if b.startswith(name + " ")]
    require(len(parts) == 2 and parts[0].startswith(name + " : ") and parts[1].startswith(name + " = "),
            f"missing or ambiguous witness {name}")
    return parts[0].removeprefix(name + " : "), parts[1].removeprefix(name + " = ")


def check_map_witnesses(bridge):
    # The identity projection sends both constructors to the same number.
    # Check the stream before that projection and the first error after it.
    require([b for b in bridge if b.startswith("map-example-filter ")] == [
        "map-example-filter natZero = []",
        "map-example-filter (natSucc natZero) = Ok 4 ∷ Ok 5 ∷ []",
        "map-example-filter (natSucc (natSucc natZero)) = Ok 6 ∷ Err (inl 17) ∷ []",
        "map-example-filter _ = Ok 6 ∷ Err (inr 23) ∷ []",
    ], "jq.map needs distinct fault and jump inputs")
    statement, term = witness(bridge, "map-nonempty")
    require(statement == "MapExample (0 ∷ 1 ∷ []) (map-example-prefix []) (4 ∷ 5 ∷ []) (Ok tt) "
            "(tags (4 ∷ 5 ∷ []) ∷ []) × collect (λ k. k) (mapEvents map-example-filter (0 ∷ 1 ∷ [])) [] "
            "≡ Ok (4 ∷ 5 ∷ [])" and term.startswith("(map-example (0 ∷ 1 ∷ []) "),
            "jq.map needs the concrete order of the nonempty example")
    for name, first, later, code, event in [
        ("map-first-error", 2, 3, 17, "fault (string 17)"),
        ("map-first-jump", 3, 2, 23, "jump 23"),
    ]:
        xs = f"(0 ∷ 1 ∷ {first} ∷ {later} ∷ [])"
        statement, term = witness(bridge, name)
        expected = (
            f"MapExample {xs} (map-example-prefix ((int-tag {first}, tags (4 ∷ 5 ∷ []), Err {code}, "
            f"tags (4 ∷ 5 ∷ 6 ∷ [])) ∷ [])) (4 ∷ 5 ∷ 6 ∷ []) (Err {code}) [] × "
            f"collect (λ k. k) (mapEvents map-example-filter {xs}) [] ≡ Err {code} × "
            f"mapArray (operand map-example-filter) (mapItems number string {xs} noElements) ≡ {event} ∷ []"
        )
        require(statement == expected and term.startswith(f"(map-example {xs} _ (4 ∷ 5 ∷ 6 ∷ []) _ [] "),
                f"jq.map needs the exact stream and result of {name}")


def has_local_theorem(bridge, statement):
    # blocks() folds local declarations into the containing AnTT module.
    # Match the type up to the first equation. Leave the proof to AnTT.
    name = statement.split()[0]
    return any(f" {statement} {name} " in block for block in bridge)


def check_composition(key, binding, declarations, test, clause, equation, proof, examples, bridge):
    fn, condition, native, guarantee = COMPOSITIONS[key]
    symbol = key.removeprefix("jq.")
    require(binding["file"] == "src/eval.rt" and binding["function"] == fn
            and binding["clause"] == condition and binding["model"]["name"] == symbol
            and clause == rt.tokens(guarantee)[0], f"{key} needs its own production guarantee")
    require(test.module == "rjaq::eval" and test.test == native and calls(test.body, "run_cli"),
            f"{key} needs a regression through the evaluator")
    observation, _, conclusion = proof.rpartition(" in ")
    require("let observed :" in observation and has_local_theorem(bridge,
            "run-observe : (xs : Stream A) → {start last : H} {result : Result ⊤ E} → "
            "Run post xs start result last ↔ Run post (observe xs) start result last")
            and ("record-prefix : {A : Type 0} → (xs : Stream A) → "
                 "{before after : Stream A} {result : Result ⊤ (Outcome A)} → "
                 "Run Record xs before result after → "
                 "result ≡ Verdict xs × after ≡ before ++ observe xs") in bridge
            and ("record-run : {A : Type 0} → (xs before : Stream A) → "
                 "Run Record xs before (Verdict xs) (before ++ observe xs)") in bridge,
            f"{key} must relate the actual consumer to the ordered stream")
    if key == "jq.comma":
        require("Run consume (jaq_comma (meaning it.args.left it.args.input) "
                "(meaning it.args.right it.args.input))" in observation
                and conclusion.startswith("read-comma g.F-FnMut.post ")
                and "(observed (g.B.Value × g.T.Value) " in conclusion,
                "jq.comma must recover the visits from the observed run")
        require(equation == "comma xs ys = xs ++ ys", "expected ordered concatenation")
        for path, name, left, right in [("src/eval.rt", "eval", "left", "right"),
                                        ("src/eval/product.rt", "each", "l", "r")]:
            dispatch(declarations, path, name,
                     f"Expr::Comma({left}, {right}) => eval_comma(&**{left}, &**{right}, input, "
                     f"&mut |(branch, value)| {{ {name}(branch, value, env, emit) }}),")
        require((". + 1, . + 2", b"2\n3\n", b"3\n4\n4\n5\n") in examples,
                "jq.comma needs distinguishable branches on the same input")
    elif key == "jq.pipe":
        require("Run consume (jaq_pipe (Request value signal it.args.item ∷ xs) "
                "(meaning it.args.right))" in observation
                and conclusion.startswith("read-route g.F-FnMut.post ")
                and "(observed (Result (g.R.Value × g.T.Value) " in conclusion
                and has_local_theorem(bridge,
                    "run-pipe : (xs : Stream A) → {start last : H} {answer : Result ⊤ E} → "
                    "Run (λ h x. Route send right (Encode raised label x) h) xs start answer last → "
                    "Run post (jaq_pipe xs g) start answer last")
                and ("run-pipe-prefix {ℓ} : {A H E : Type 0} → "
                     "(post : H → Outcome A → Result ⊤ E → H → Type ℓ) → "
                     "((h k : H) (e : A) → post h (fault e) (Ok tt) k → ⊥) → "
                     "((h k : H) (n : ℕ) → post h (jump n) (Ok tt) k → ⊥) → "
                     "(xs : Stream A) → (g : A → Stream A) → {start last : H} {result : Result ⊤ E} → "
                     "Run post (jaq_pipe (observe xs) g) start result last ↔ "
                     "Run post (jaq_pipe xs g) start result last") in bridge,
                "jq.pipe needs the dispatch specialization, stream induction and terminal prefix")
        require(equation.splitlines() == [
            "pipe [] g = []",
            "pipe (emit x ∷ xs) g = g x ++ pipe xs g",
            "pipe (fault e ∷ xs) g = fault e ∷ pipe xs g",
            "pipe (jump k ∷ xs) g = jump k ∷ pipe xs g",
        ], "expected ordered bind and signal propagation")
        dispatch(declarations, "src/eval.rt", "eval", """
            Expr::Pipe(left, right) => {
                if let Some(flow) = codepoints(left, right, input, env, &mut |v, tail| match tail {
                    Some(rest) => eval(rest, v, env, emit),
                    None => emit(v),
                }) { return flow; }
                eval(left, input, env, &mut |v| {
                    pipe_step(right.as_ref(), Ok(v), &mut |request: Result<(&Expr, &Value), Signal>| {
                        let (filter, value) = request?;
                        eval(filter, value, env, emit)
                    })
                })
            }
        """)
        dispatch(declarations, "src/eval/product.rt", "each", """
            Expr::Pipe(l, r) => {
                if let Some(flow) = codepoints(l, r, input, env, &mut |v, tail| match tail {
                    Some(rest) => each(rest, v, env, emit),
                    None => emit(Ok(v)),
                }) { return flow; }
                each(l, input, env, &mut |x| {
                    pipe_step(r.as_ref(), x, &mut |request| match request {
                        Ok((filter, value)) => each(filter, value, env, emit),
                        Err(signal) => emit(Err(signal)),
                    })
                })
            }
        """)
        require(("(.+1, .+2) | (., . * 10)", b"2\n3\n", b"3\n30\n4\n40\n4\n40\n5\n50\n") in examples,
                "jq.pipe needs multiple distinct left results and ordered right results")


def check_catch_witnesses(bridge):
    # The success case reaches the empty tail. Error and jump stop before it.
    tail = "BodyRun [] h body flag k = Lift {0, ℓ} (body ≡ Ok tt × flag ≡ false × k ≡ h)"
    require(sum(b.count("BodyRun [] h body flag k =") for b in bridge) == 1
            and any(tail + " BodyRun (emit v ∷ xs)" in b for b in bridge),
            "jq.catch needs a successful empty tail with a clear flag")
    for name, rest, body, result in [
        ("catch-success", "[]", "(Ok tt)", "(Ok tt) (1 ∷ [])"),
        ("catch-break", "jump 31 ∷ emit (Ok 2) ∷ []", "(Err (Break {0} ℕ 31))",
         "(Err (Break {0} ℕ 31)) (1 ∷ [])"),
        ("catch-error", "fault (Ok 17) ∷ emit (Ok 2) ∷ []", "(Err (Explicit {0} ℕ 17))",
         "(Err (Explicit {0} ℕ 19)) (1 ∷ 17 ∷ 18 ∷ [])"),
    ]:
        xs = f"(emit (Ok 1) ∷ {rest})"
        statement, term = witness(bridge, name)
        require(statement == f"Run (Escaped CatchRecord) (tryCatch {xs} handler-example) [] {result}"
                and term.startswith(f"run-catch CatchHandler handler-example CatchRecord {body} false (1 ∷ []) {result} ")
                and f"{xs} [] (inl (1 ∷ [], catch-first, " in term,
                f"jq.catch needs the checked {name} instance")


def check_reduce(binding, declarations, test, clause, equation, proof, examples, bridge, model,
                 *, legacy=False, previous=False):
    path = "src/eval/fold.rt"
    guarantee = """
        {
            (row ≡ Ok None → result ≡ Ok (types.eval-fold-Progress.Exhausted state) × visit.new ≡ visit.old) ×
            ((e : _) → row ≡ Err e → result ≡ Err e × visit.new ≡ visit.old) ×
            ((x : _) → row ≡ Ok (Some x) →
                ((v : _) → result ≢ Ok (types.eval-fold-Progress.Exhausted v)) ×
                (result ≡ Ok types.eval-fold-Progress.Complete →
                    F-FnMut.post visit.old (record { now = x }, record { now = state }) (Ok None) visit.new) ×
                ((y : _) → result ≡ Ok (types.eval-fold-Progress.Tail y) →
                    F-FnMut.post visit.old (record { now = x }, record { now = state }) (Ok (Some y)) visit.new) ×
                ((e : _) → result ≡ Err e →
                    F-FnMut.post visit.old (record { now = x }, record { now = state }) (Err e) visit.new))
        }
    """
    require(binding["file"] == path and binding["function"] == "reduce_turn"
            and binding["clause"] == "advance" and binding["model"]["name"] == "reduce"
            and clause == rt.tokens(guarantee)[0], "jq.reduce needs its accumulator and stop guarantee")
    dispatch(declarations, "src/eval.rt", "eval", """
        Expr::Fold(each, values, pat, args) => {
            fold::run(*each, values, pat, args, input, env, &mut |v| emit(v?))
        }
    """)
    dispatch(declarations, "src/eval/product.rt", "each", """
        Expr::Fold(project, values, pat, args) => stream(emit, &mut |out| {
            fold::run(*project, values, pat, args, input, env, out)
        }),
    """)
    if legacy:
        # Check the live replay branch, down to the state returned to its loop.
        _, run = declarations[path, "run"]
        start = tuple(rt.tokens("""
            let [init, step, rest @ ..] = args else { return Err("missing fold arguments".to_string().into()); };
            let mut fold = Fold { step, each, projection: rest.first(), current: None, pending: Vec::new(),
                                  seeds: Vec::new(), input, };
            if needs_replay(each, values, pat, init, step, input, env) {
                let stream = source::Values::new(values, input, env)?;
                return eval(init, input, env, &mut |s| direct(&fold, &stream, 0, pat, s.clone(), env, emit, 0));
            }
        """))
        require(run[1:1 + len(start)] == start, "jq.reduce must use the original input for generator and seeds")
        _, direct = declarations[path, "direct"]
        _, project = declarations[path, "impl < 'a > Fold < 'a >::project"]
        prefix = tuple(rt.tokens("if !self.each { Ok(()) }"))
        require(project[1:1 + len(prefix)] == prefix, "jq.reduce may only publish final branches")
        before = tuple(rt.tokens("""
            if depth >= 32 || !branching(fold.step, env) {
                return queued(fold, values, at, pat, state, env, emit);
            }
            let next_depth = depth + 1;
            loop
        """))
        require(direct[1:-2] == before, "jq.reduce needs the reviewed replay path")
        loop = direct[-2]
        after = tuple(rt.tokens("""
            match progress {
                Progress::Tail(x) => state = x,
                Progress::Complete => return Ok(()),
                Progress::Exhausted(x) => return if fold.each { Ok(()) } else { emit(Ok(&x)) },
            }
        """))
        require(loop[1:13] == tuple(rt.tokens("let row = values.get(at); let progress = reduce_turn"))
                and loop[14:-1] == ("?", ";") + after, "jq.reduce must consume the checked result")
        request = loop[13]
        require(request[1:-2] == tuple(rt.tokens("row, state, &mut |(v, state)|")),
                "jq.reduce must forward the current row and state")
        handler = request[-2]
        bound = handler[-6] if len(handler) >= 6 else ()
        require(handler[1:-6] == tuple(rt.tokens("at = at.saturating_add(1); let mut next = None; bind"))
                and handler[-5:-1] == tuple(rt.tokens("?; Ok(next)"))
                and bound[1:-2] == tuple(rt.tokens("pat, v, env, &mut |ctx|")),
                "jq.reduce must extend the original environment")
        # The selected step and single-result classifier are premise boundaries.
        # Check both calls to eval, including the argument order of the recursive call.
        selected = bound[-2]
        visits = tuple(rt.tokens("""
            if paths::single_key(expr, ctx) {
                eval(expr, state, ctx, &mut |x| { next = Some(x.clone()); Ok(()) })?;
                if let Some(x) = &next { fold.project(x, ctx, emit)?; }
                Ok(())
            } else {
                eval(expr, state, ctx, &mut |x| {
                    fold.project(x, ctx, emit)?;
                    direct(fold, values, at, pat, x.clone(), env, emit, next_depth)
                })
            }
        """))
        require(selected[1:8] == tuple(rt.tokens("let mut expr = fold.step"))
                and selected[-1-len(visits):-1] == visits, "jq.reduce must visit successors before siblings")
    else:
        # Only the per-row callback remains evidence for this model.
        # Verify its two call sites and the exact carry consumed on return.
        _, run = declarations[path, "run"]
        _, direct = declarations[path, "direct"]
        _, project = declarations[path, "impl < 'a > Fold < 'a >::project"]
        prefix = tuple(rt.tokens("if !self.each { Ok(()) }"))
        require(project[1:1 + len(prefix)] == prefix, "jq.reduce publishes only the final carry")
        require(run[1:-1] == tuple(rt.tokens("""
            let [init, step, rest @ ..] = args else {
                return Err("missing fold arguments".to_string().into());
            };
            let fold = Fold { step, each, projection: rest.first() };
            let general = general_source(each, values, pat, init, step, env);
            eval(init, input, env, &mut |seed| {
                let mut carry = seed.clone();
                let mut consume = |row: &Value| {
                    if let Pattern::Var(name) = pat {
                        let ctx = env.push(Binding::Variable(name, row));
                        if in_place(step, &mut carry, &ctx)? {
                            return fold.project(&carry, &ctx, emit);
                        }
                    }
                    let state = std::mem::replace(&mut carry, Value::Null);
                    carry = direct(&fold, Ok(Some(row.clone())), pat, state, env, emit)?;
                    Ok(())
                };
                let done = if general {
                    eval(values, input, env, &mut consume)
                } else {
                    while let Some(row) = env.next_input()? { consume(&row)?; }
                    Ok(())
                };
                direct(&fold, done.map(|_| None), pat, carry, env, emit).map(|_| ())
            })
        """)), "jq.reduce must evaluate the seed before its source")
        carry = """
                let mut next = Some(state.clone());
                bind(pat, v, env, &mut |ctx| {
                    let previous = next.take().unwrap_or(Value::Null);
                    eval(fold.step, &previous, ctx, &mut |x| {
        """
        old_carry = """
                let mut next = None;
                bind(pat, v, env, &mut |ctx| {
                    eval(fold.step, state, ctx, &mut |x| {
        """
        callback = """
            let progress = reduce_turn(row, state, &mut |(v, state)| {
                CARRY
                        next = Some(x.clone());
                        fold.project(x, ctx, emit)
                    })
                })?;
                Ok(next)
            })?;
            match progress {
                Progress::Tail(x) => Ok(x),
                Progress::Complete => Ok(Value::Null),
                Progress::Exhausted(x) => {
                    if !fold.each { emit(Ok(&x))?; }
                    Ok(x)
                }
            }
        """
        require(direct[1:-1] == tuple(rt.tokens(callback.replace("CARRY", carry))) or
                previous and direct[1:-1] == tuple(rt.tokens(callback.replace("CARRY", old_carry))),
                "jq.reduce must carry the last result of every step")

    form = definition(model, "reduceFilter", r" .*: .+")
    require(equation.splitlines() == [
        "reduce step [] acc = identity acc",
        "reduce step (emit x ∷ xs) acc = pipe (step x acc) (λ next. reduce step xs next)",
        "reduce step (fault e ∷ xs) acc = fault e ∷ []",
        "reduce step (jump k ∷ xs) acc = jump k ∷ []",
    ] and form[1] == "reduceFilter initial source update env input = pipe (initial env input) "
                       "(reduce (λ x acc. update (x ∷ env) acc) (source env input))",
            "jq.reduce needs explicit seed, binding and successor equations")
    observation, _, conclusion = proof.rpartition(" in ")
    require("g.F-FnMut.post h (record { now = pair.0 }, record { now = pair.1 })" in observation
            and "(A S : Type 0) (item prior successor : g.T.Value → A)" in observation
            and "(before after : S)" in observation
            and "UpdateRun post successor (jaq_reduce step xs) (step (item x) (prior it.args.state)) "
                "response before r after" in observation
            and "Run post (jaq_reduce step (emit (item x) ∷ xs) (prior it.args.state)) "
                "before (FinishTurn response r) after" in observation
            and "observe-turn send x it.args.state it.args.visit.old it.args.visit.new" in observation
            and conclusion.count("read-turn send x it.args.state it.args.visit.old it.args.visit.new") == 3
            and all(f"(observed x ({result}) (grind_qf))" in conclusion
                    for result in ("Ok none", "Ok (some y)", "Err e")),
            "jq.reduce needs the callback observation in each production result")
    # Even when an empty update advances the captured cursor, the
    # consumer state is unchanged. A suffix may independently emit.
    require(any("run-update post successor (jaq_reduce step xs) (step (item x) (prior acc)) "
                "response r (visits request)" in b for b in bridge)
            and "AdvanceVisit expected at pair response next = next ≡ at + 1 × response ≡ expected" in bridge,
            "jq.reduce needs separate cursor and consumer states")
    for name, response, step, rows, end in [
        ("fold-empty-turn", "Ok none", "(λ _ _. [])", "fault 17", "[]"),
        ("fold-tail-turn", "Ok (some tt)", "sum-step", "emit 3", "12 ∷ []"),
    ]:
        goal, value = witness(bridge, name)
        call = f"AdvanceVisit ({response}) 0 (tt, tt) ({response}) 1"
        require(goal == f"{call} × Run FoldLog (jaq_reduce {step} (emit 2 ∷ {rows} ∷ []) 7) "
                        f"(11 ∷ []) (Ok tt) (11 ∷ {end})"
                and f"observe-turn (AdvanceVisit ({response})) tt tt 0 1 ({response}) visit" in value
                and "ℕ (List ℕ) (λ _. 2) (λ _. 7) (λ _. 9)" in value,
                f"jq.reduce missing changed-cursor witness {name}")
    for name, statement, term in [
        ("fold-fault", "(observe (reduceFilter example-seed example-source example-update [] 3)) "
                        "[] (Err 17) (4 ∷ 5 ∷ 6 ∷ [])", "reduce-prefix"),
        ("fold-stop", "(reduceFilter example-seed example-source example-update [] 3) "
                       "[] (Err 29) (4 ∷ [])", "run-reduce"),
    ]:
        goal, value = witness(bridge, name)
        require(goal == "Run FoldLog " + statement and value.startswith(term + " FoldLog "),
                f"jq.reduce missing checked prefix witness {name}")
    if legacy:
        require(test.module + "::" + test.test == "rjaq::eval::fold::tests::reduce_advances_the_current_branch"
                and calls(test.body, "uses_cursor") and calls(test.body, "run_cli")
                and ('reduce (2,error("unused")) as $x (7; if $x==2 then empty else ((.+$x,.-$x)|.) end)',
                     b"null\n", b"") in examples
                and ('reduce (2,3) as $x (7; if $x==2 then .+$x else ((.+$x,empty)|.) end)',
                     b"null\n", b"12\n") in examples
                and ("reduce (1,2) as $x (0; if $x==1 then .+$x else ((.+$x,.-$x)|.) end)",
                     b"null\n", b"3\n-1\n") in examples
                and ('reduce (1,2) as $x (0; ((.+$x, error($x))|.))',
                     b"null\n", b"3\n", "-c", 5, b"jq: error (at <stdin>:1) (not a string): 2\n") in examples
                and ('first(reduce (1,2) as $x (0; ((.+$x, error($x))|.)))', b"null\n", b"3\n") in examples
                and ('reduce (1,error("source")) as $x (0; ((.+$x, .-$x)|.))',
                     b"null\n", b"", "-c", 5, b'jq: error (at <stdin>:1): source\n') in examples,
                "jq.reduce needs real replay, stale accumulator, fault and stop checks")
    else:
        require(test.module + "::" + test.test == "rjaq::eval::fold::tests::reduce_advances_the_current_branch"
                and calls(test.body, "uses_cursor") and calls(test.body, "run_cli"),
                "jq.reduce needs native cursor and accumulator observations")
        check_oracle("jq.reduce", examples)
    return (form,)


def check_protected_jump(declarations, bridge, native, examples):
    path = "src/eval/product.rt"
    dispatch(declarations, path, "each", """
        Expr::Try(body, catch) => {
            let mut downstream = false;
            let result = each(body, input, env, &mut |item| match item {
                Ok(v) => try_emit(v, &mut downstream, &mut |x| emit(Ok(x))),
                Err(s) => try_signal(s, &mut downstream, &mut |id| emit(Err(Signal::Break(id)))),
            });
            catch_step(result, downstream, &mut |v| each(catch, &catch_value(v, &mut catch_message), env, emit))
        }
    """)
    require((path, "try_signal") in declarations, "missing protected jump dispatch")
    header, body = declarations[path, "try_signal"]
    require(header == rt.tokens("""
        fn try_signal<T: Drop, F: FnMut(usize) -> Result<(), Signal<T>> + std::marker::Unconditional>(
            signal: Signal<T>, downstream: &mut bool, jump: &mut F,
        ) -> Result<(), Signal<T>>
            ensures dispatch {
                ((id : ℕ) → signal ≡ types.eval-Signal.Break id →
                    F-FnMut.post jump.old id result jump.new × (downstream.new ≡ true ↔ result ≢ Ok tt)) ×
                (((id : ℕ) → signal ≢ types.eval-Signal.Break id) →
                    result ≡ Err signal × downstream.new ≡ downstream.old × jump.new ≡ jump.old)
            }
    """) and body == rt.tokens("""{
        match signal {
            Signal::Break(id) => try_emit(id, downstream, jump),
            other => Err(other),
        }
    }""")[0], "jq.catch needs the original label and the consumer's state")
    target = "eval-product-try_signal-returns-clause-dispatch"
    _, proof = definition(bridge, target, r" \{𝓁\} : .*" + target + r"-goal \{𝓁\}")
    require("JumpSent g.F-FnMut.post it.args.jump.old i it.match-signal.value "
            "it.args.downstream.new it.args.jump.new" in proof
            and "((sent i hit).0, (sent i hit).1.lower)" in proof
            and "JumpSent send h i r flag k = send h i r k × Lift {0, ℓ} (flag ≡ true ↔ r ≢ Ok tt)" in bridge
            and "JumpRecord reply h (jump i) r k = r ≡ reply × k ≡ h ++ (i ∷ [])" in bridge
            and "JumpRecord reply h x r k = CatchRecord h x r k" in bridge
            and any("JumpSent (λ s j. post s (jump j)) h i (Ok tt) false next × BodyRun xs next body flag k" in b
                    and "JumpSent (λ s j. post s (jump j)) h i (Err e) flag k" in b for b in bridge)
            and any("run-catch (jump i ∷ xs) h (inr (inl step)) = "
                    "inl (step.0, inl step.1.0, run-catch xs step.0 step.2)" in b
                    and "run-catch (jump i ∷ xs) h (inr (inr stop))" in b
                    and "inr (stop.0, inl stop.1.0" in b for b in bridge),
            "jq.catch needs the checked jump transition and both continuations")
    for name, reply, state in [("catch-continue", "(Ok tt)", "(31 ∷ 73 ∷ [])"),
                               ("catch-reject", "(Err (Break {0} ℕ 47))", "(31 ∷ [])")]:
        statement, term = witness(bridge, name)
        require(statement == f"Run (Escaped (JumpRecord {reply})) "
                f"(tryCatch (jump 31 ∷ emit (Ok 73) ∷ []) handler-example) [] {reply} {state}"
                and "run-catch (JumpHandler" in term and "(jump 31 ∷ emit (Ok 73) ∷ []) []" in term,
                f"jq.catch needs {name} with the reviewed consumer state")
    trace = native.get(("rjaq::eval::product", "protected_jump_keeps_the_label_and_consumer_state"))
    checks = native_loss.checks(rt.tokens("""
        assert_eq!(trace, vec![1, -31, 73]);
        assert_eq!(trace, vec![1, -31]);
        assert!(matches!(runtime.next_input(), Ok(Some(Value::Int(75)))));
        assert!(matches!(runtime.next_input(), Ok(Some(Value::Int(73)))));
    """))
    require(trace and calls(trace.body, "each") and set(checks) <= trace.calls.keys()
            and ("label $o | ((try (input,break $o,input) catch 9) + empty),input",
                 b"1\n2\n3\n", b"1\n", "-nc", 0, b"") in examples
            and ('label $out | (((if (error("E"),true) then . else empty end) | try break $out catch empty) + empty),42',
                 b"10\n", b"42\n", "-ec", 0, b"") in examples,
            "jq.catch needs the native jump traces and protected product replays")


def check_catch(binding, declarations, test, clause, equation, proof, examples, bridge, model, native, sources,
                *, previous=False):
    path = "src/eval/product.rt"
    guarantee = """
        { ((v : _) → downstream ≡ false →
            (((x : _) × body ≡ Err (types.eval-Signal.Error x) × v ≡ Ok x) ⊎
                ((d : _) × (origin : _) × body ≡ Err (types.eval-Signal.Diagnostic d origin) × v ≡ Err d.1)) →
            F-FnMut.post handle.old v result handle.new) ×
          ((downstream ≡ true ⊎ body ≡ Ok tt ⊎
            ((k : _) × body ≡ Err (types.eval-Signal.Break k)) ⊎
            ((k : _) × body ≡ Err (types.eval-Signal.Stop k)) ⊎
            ((e : _) × body ≡ Err (types.eval-Signal.Output e)) ⊎
            ((code : _) × body ≡ Err (types.eval-Signal.Halt code))) →
            result ≡ body × handle.new ≡ handle.old) }
    """
    step, _ = declarations[path, "catch_step"]
    signature = rt.tokens("fn catch_step<T: Drop, F: FnMut(Result<T, String>) -> Result<(), Signal<T>>")
    require(step[:len(signature)] == signature
            and binding["file"] == path and binding["function"] == "catch_step"
            and binding["clause"] == "dispatch" and binding["model"]["name"] == "tryCatch"
            and clause == rt.tokens(guarantee)[0], "jq.catch needs its own production guarantee")
    dispatch(declarations, "src/eval.rt", "eval", """
        Expr::Try(..) | Expr::Label(..) | Expr::Call(..) => {
            product::each(expr, input, env, &mut |v| emit(v?))
        }
    """)
    legacy = previous and (path, "try_signal") not in declarations
    if legacy:
        # Compare the pre-fix parent with its own checked terminal jump.
        dispatch(declarations, path, "each", """
            Expr::Try(body, catch) => {
                let mut downstream = false;
                let result = eval(body, input, env, &mut |v| {
                    try_emit(v, &mut downstream, &mut |x| emit(Ok(x)))
                });
                catch_step(result, downstream, &mut |v| each(catch, &catch_value(v, &mut catch_message), env, emit))
            }
        """)
    else:
        check_protected_jump(declarations, bridge, native, examples)
    for name, obligation, spec in [
        ("try_emit", "sent", """{ F-FnMut.post emit.old value result emit.new ×
                                  (downstream.new ≡ true ↔ result ≢ Ok tt) }"""),
        ("catch_value", "payload", """{ ((v : T) → event ≡ Ok v → result ≡ v × make.new ≡ make.old) ×
                                        ((s : _) → event ≡ Err s → F-FnMut.post make.old s result make.new) }"""),
        ("catch_message", "message", "{ result ≡ (7, s) }"),
    ]:
        header, _ = declarations[path, name]
        require([header[i + 2] for i, token in enumerate(header)
                 if token == "ensures" and header[i + 1] == obligation] == rt.tokens(spec),
                f"jq.catch needs {name}.{obligation}")
    # A concrete Signal<Value> result can hide a changed integer payload.
    sender, send = declarations[path, "try_emit"]
    opaque = rt.tokens("fn try_emit<T: Drop, E: Drop, F: FnMut(T) -> Result<(), E>")
    require(sender[:len(opaque)] == opaque and send == rt.tokens("""
        { let result = emit(value); *downstream = result.is_err(); result }
    """)[0], "jq.catch needs the exact signal from the consumer")
    # Require the parametric move all the way to each. The concrete Value
    # model keeps string bytes but collapses all integers to the same tag.
    adapter, convert = declarations[path, "catch_value"]
    generic = rt.tokens("fn catch_value<T: Drop, F: FnMut(String) -> T")
    _, message = declarations[path, "catch_message"]
    ops = rt.tokens(sources["src/ops.rt"].decode())
    impl = rt.tokens("impl std::marker::Model for Value")
    models = [ops[i + len(impl)] for i in range(len(ops)) if ops[i:i + len(impl)] == impl]
    string = tuple(rt.tokens("ghost Str = { λ s. (7, s) };"))
    require(len(models) == 1 and any(models[0][i:i + len(string)] == string for i in range(len(models[0])))
            and adapter[:len(generic)] == generic
            and convert == rt.tokens("{ match event { Ok(v) => v, Err(s) => make(s), } }")[0]
            and message == rt.tokens("{ Value::Str(s) }")[0],
            "jq.catch must pass the same value or the exact diagnostic string")

    require(equation.splitlines() == [
        "tryCatch [] g = []",
        "tryCatch (emit x ∷ xs) g = emit x ∷ tryCatch xs g",
        "tryCatch (fault e ∷ xs) g = g e",
        "tryCatch (jump k ∷ xs) g = jump k ∷ tryCatch xs g",
    ] and any("lowered (fault e ∷ xs) g = mark (g e) ++ (none ∷ lowered xs g)" in b
              and "lowered (jump k ∷ xs) g = some (jump k) ∷ lowered xs g" in b
              and "scope (none ∷ _) = []" in b and "scope (some x ∷ xs) = x ∷ scope xs" in b
              and "pub try-lowering : (xs : Stream A) (g : A → Stream A) → "
                  "scope (lowered xs g) ≡ tryCatch xs g" in b for b in model),
            "jq.catch needs the private break after the first handler")
    observation, _, conclusion = proof.rpartition(" in ")
    require("BodyRun consume xs start it.args.body it.args.downstream it.args.handle.old → "
            "Run (Escaped consume) (tryCatch xs handler) start it.after-match-body.value it.args.handle.new" in observation
            and "Cause {𝓁} it.args.body it.args.downstream (some v) →" in observation
            and "run-catch g.F-FnMut.post handler consume" in observation
            and "runs step" in observation and "(observed jaq_identity (Token g.F-FnMut.post)" in conclusion
            and conclusion.endswith("λ pass. (step none pass).lower)")
            and has_local_theorem(bridge, "run-catch : (xs : Stream (CatchInput V)) (start : H) → "
                "BodyRun post xs start body flag middle → Run (Escaped post) (tryCatch xs handler) start result last")
            and any("Sent h v r flag k = post h (emit v) r k × Lift {0, ℓ} (flag ≡ true ↔ r ≢ Ok tt)" in b
                    and "Sent h v (Ok tt) false next × BodyRun xs next body flag k" in b
                    and "Sent h v (Err e) flag k × Lift {0, ℓ} (body ≡ Err e)" in b
                    and "Cause {ℓ} body flag (some e) × k ≡ h" in b
                    and "post h (jump i) r k ⊎ Lift {0, ℓ} (r ≡ Err (Break {ℓ} V i) × k ≡ h)" in b for b in bridge)
            and any("visit middle v result last → Run post (handler v) middle result last" in b
                    and "run-catch (fault e ∷ xs)" in b and "handler-run post (handler e)" in b
                    and "run-catch (jump i ∷ xs)" in b and "inr (Break {ℓ} V i, inr record" in b for b in bridge),
            "jq.catch needs the actual consumer, the handler run and a body break without a callback")

    # CatchRecord has no callback transition for a jump. JumpRecord adds
    # that transition and retains the same observations for other events.
    require("CatchRecord h (emit (Ok n)) r k = r ≡ Ok tt × k ≡ h ++ (n ∷ [])" in bridge
            and "CatchRecord _ (jump _) _ _ = ⊥" in bridge
            and "handler-example v = emit v ∷ emit (Ok 18) ∷ fault (Ok 19) ∷ emit (Ok 20) ∷ []" in bridge,
            "jq.catch needs the recording consumer and failing handler")
    check_catch_witnesses(bridge)

    concrete = native.get(("rjaq::eval::product", "catch_preserves_concrete_payloads_and_handler_failure"))
    origins = native.get(("rjaq::eval::product", "catch_distinguishes_body_input_from_consumer_diagnostics"))
    signal_checks = set(native_loss.checks(rt.tokens("""
        assert!(matches!(result, Err(Signal::Error(Value::Int(17)))));
        assert!(matches!(result, Err(Signal::Error(Value::Int(23)))));
    """)))
    break_checks = set(native_loss.checks(rt.tokens("""
        assert_eq!(values, vec![1]);
        assert!(matches!(flow, Err(Signal::Break(31))));
    """)))
    require(test.module == "rjaq::eval::product" and test.test == "catch_preserves_prefix_handler_input_and_stop"
            and signal_checks <= test.calls.keys()
            and calls(test.body, "each") and concrete and calls(concrete.body, "each")
            and (legacy or calls(concrete.body, "eval"))
            and break_checks <= concrete.calls.keys() and calls(concrete.body, "next_input")
            and origins and calls(origins.body, "each")
            and calls(origins.body, "track_input"), "jq.catch needs native callback and diagnostic checks")
    require(("try empty catch 9", b"", b"", "-nc", 0, b"") in examples
            and ("label $out | ((try (1,break $out,2) catch 9),3)", b"", b"1\n", "-nc", 0, b"") in examples
            and ('try (1,error("body"),3) catch (2,error("handler"))',
                 b"", b"1\n2\n", "-nc", 5, b'jq: error (at <unknown>): handler\n') in examples
            and ("try ((try . catch 9) | error(.)) catch .", b"17\n23\n", b"17\n23\n") in examples
            and ("try (1,error(.),2) catch .", b'17\n23\n{"n":7}\n{"n":8}\n[1,2]\n[2,1]\n',
                 b'1\n17\n1\n23\n1\n{"n":7}\n1\n{"n":8}\n1\n[1,2]\n1\n[2,1]\n') in examples,
            "jq.catch needs exact payloads, a failing handler and an escaping break")


def check_recursion_witnesses(bridge):
    closure = [b for b in bridge if b.startswith("recursion-closure ")]
    require(len(closure) == 2 and closure[0].startswith("recursion-closure : ")
            and "Captured key name defs outer selected scope parent → "
            "FrameTrace (body selected) (finish scope parent) (prefix scope parent) n out → " in closure[0]
            and closure[0].endswith("out ≡ recursion (body selected) "
                "(λ d. finish (before ++ (selected ∷ [])) outer d []) "
                "(λ k d. prefix (before ++ (selected ∷ [])) outer k d []) n")
            and "frame-unfold (body selected)" in closure[1],
            "jq.recursion needs unfolding in the original definition environment")
    statement, term = witness(bridge, "recursion-capture")
    require(statement ==
            "FrameTrace (1 ∷ []) lexical-base silent-call 2 (emit 1 ∷ []) × "
            "recursion (1 ∷ []) (λ d. lexical-base d []) (λ k d. silent-call k d []) 2 ≡ emit 1 ∷ [] × "
            "lexical-base (1 ∷ []) (2 ∷ []) ≡ emit 2 ∷ [] × lexical-base (3 ∷ []) [] ≡ emit 3 ∷ []"
            and term.startswith("(frame-fold (1 ∷ []) lexical-base silent-call 2 ")
            and "lexical-base captured locals = readSlot 0 (locals ++ captured) 0" in bridge,
            "jq.recursion needs distinct lexical, stale and dynamic bindings")
    statement, term = witness(bridge, "recursion-order")
    require(statement ==
            "FrameTrace (7 ∷ []) lexical-base counted-call 2 (emit 2 ∷ emit 1 ∷ emit 7 ∷ []) × "
            "recursion (7 ∷ []) (λ d. lexical-base d []) (λ k d. counted-call k d []) 0 ≡ emit 7 ∷ []"
            and term.startswith("(frame-fold (7 ∷ []) lexical-base counted-call 2 "),
            "jq.recursion needs ordered nonempty prefixes and rank zero")


def check_recursion_dispatch(declarations, *, previous=False):
    # Follow the actual definition frame through the two evaluator entries.
    for path, fn in (("src/eval.rt", "eval"), ("src/eval/product.rt", "each")):
        dispatch(declarations, path, fn,
                 f"Expr::Def(defs, body) => {fn}(body, input, &env.push(Binding::Functions(defs)), emit),")
    dispatch(declarations, "src/eval.rt", "eval", """
        Expr::Call(..) => { product::each(expr, input, env, &mut |v| emit(v?)) }
    """)
    branch = dispatch(declarations, "src/eval/product.rt", "each", "Expr::Call(name, args) =>")[0]
    entry = tuple(rt.tokens("""
        match calls::resolve(name, args.len(), env) {
            Some(calls::Resolved::Argument(body, ctx)) => return each(body, input, ctx, emit),
            Some(calls::Resolved::Function(def, ctx)) => {
                return calls::bind_args(&def.args, args, input, env, &ctx, &mut |context| {
                    let bound = match context {
                        Ok(scope) => scope,
                        Err(signal) => return emit(Err(signal)),
                    };
                    if def.args.iter().all(|a| a.starts_with('$')) {
                        return machine::run(def, input, bound, emit);
                    }
                    each(&def.body, input, bound, emit)
                });
            }
            None => {}
        }
    """))
    require(branch[1:1 + len(entry)] == entry, "jq.recursion must enter the definition environment")
    bind = declarations["src/eval/calls.rt", "bind_args"][1]
    frame = "src/eval/calls.rt", "bind_frame"
    if not previous or frame in declarations:
        require(frame in declarations and bind == rt.tokens("""
            { descend(caller, &mut || bind_frame(names, args, input, caller, ctx, body)) }
        """)[0], "jq.recursion must guard the same lexical scope")
        bind = declarations[frame][1]
    nullary = tuple(rt.tokens("let Some((param, more)) = names.split_first() else { return body(Ok(ctx)); };"))
    require(bind[1:1 + len(nullary)] == nullary, "jq.recursion must preserve the nullary lexical scope")
    resolve = declarations["src/eval/calls.rt", "resolve"][1]
    require(resolve == rt.tokens("""
        {
            let mut scope = Some(env);
            while let Some(frame) = scope {
                match &frame.binding {
                    Binding::Argument(n, body, ctx) if name == *n && arity == 0 => {
                        return Some(Resolved::Argument(body, ctx));
                    }
                    Binding::Functions(defs) => {
                        if let Some((def, prefix, parent)) = definition(defs, name, arity, frame.parent) {
                            let ctx = parent?.push(Binding::Functions(prefix));
                            return Some(Resolved::Function(def, ctx));
                        }
                    }
                    _ => {}
                }
                scope = frame.parent;
            }
            None
        }
    """)[0], "jq.recursion needs the exact prefix and parent from lexical lookup")
    # Restrict the check to the loop entry and the self-call branch. Other
    # expressions and the general interpreter fallback are outside the proof.
    run = declarations["src/eval/machine.rt", "run"][1]
    start = tuple(rt.tokens("""
        let pure = if single(&def.body, Some(def)) { Some(def) } else { None };
        let mut stack = vec![(&def.body, None::<Value>, Vec::new())];
        while let Some((mut e, mut owned, mut locals)) = stack.pop()
    """))
    require(run[1:1 + len(start)] == start, "jq.recursion needs an initial empty frame")
    loop = run[1 + len(start)]
    require(loop[1:-2] == ("loop",) and loop[-2][1:-2] ==
            tuple(rt.tokens("let v = owned.as_ref().unwrap_or(input); match e")),
            "jq.recursion needs direct machine dispatch")
    arms = loop[-2][-2]
    require(arms.count("Call") == 1 and "_" in arms and arms.index("Call") < arms.index("_"),
            "jq.recursion needs a unique machine call")
    index = arms.index("Call")
    require(arms[index - 2:index + 3] == tuple(rt.tokens("Expr::Call(name, args) =>")),
            "jq.recursion needs an unguarded call")
    call = arms[index + 3]
    restart = tuple(rt.tokens("""
        let mut inner = None;
        for (i, scope) in locals.iter().enumerate().rev() {
            if let Local::Functions(ds) = scope {
                if let Some((d, prefix, depth)) = calls::definition(ds, name.as_str(), args.len(), i) {
                    inner = Some((depth, prefix, d));
                    break;
                }
            }
        }
        if let Some((i, ds, d)) = inner {
            if args.is_empty() {
                locals.truncate(i);
                locals.push(Local::Functions(ds));
                e = &d.body;
                continue;
            }
        } else if calls::signature_matches(def, name.as_str(), args.len())
            && args.iter().all(|x| single(x, if locals.is_empty() { pure } else { None }))
        {
            let mut bound = Vec::new();
            for (arg, param) in args.iter().zip(def.args.iter()) {
                let var = param.strip_prefix('$').ok_or_else(|| "expected value parameter".to_string())?;
                bound.push(Local::Variable(var, one(arg, v, &locals, env)?));
            }
            e = restart(&mut locals, bound, &def.body);
            continue;
        }
    """))
    require(call[1:1 + len(restart)] == restart,
            "jq.recursion must replace locals on the resolved self-call")


def check_recursion(binding, declarations, test, clause, equation, proof, examples, bridge, model, specs,
                    *, previous=False):
    guarantee = """
        { result ≡ body × locals.new ≡ bound ×
          ((A : Type 0) (finish : D → List T → List A) (prefix : ℕ → D → List T → List A)
            (n : ℕ) (tail : List A) → bound ≡ [] →
            specs.FrameTrace body finish prefix 0 (finish result locals.new) ×
            (specs.FrameTrace body finish prefix n tail →
                specs.FrameTrace body finish prefix (n + 1) (prefix n result locals.new ++ tail))) }
    """
    require(binding["file"] == "src/eval/machine.rt" and binding["function"] == "restart"
            and binding["clause"] == "lexical" and binding["model"]["name"] == "recursion"
            and clause == rt.tokens(guarantee)[0], "jq.recursion needs its decreasing frame contract")
    require(test.module == "rjaq::eval::machine" and test.test == "recursive_calls_restore_definition_scope"
            and calls(test.body, "run_cli"), "jq.recursion needs direct and CLI regressions")
    check_recursion_dispatch(declarations, previous=previous)
    require(equation == "recursion lexical base step zero = base lexical\n"
            "recursion lexical base step (suc n) = step n lexical ++ recursion lexical base step n"
            and "frame-unfold it.args.body finish prefix n tail visits" in proof
            and "frame-fold it.args.body finish prefix (natSucc n)" in proof
            and "reset ∙ empty" in proof, "jq.recursion needs both directions of the unfolding at the reset")
    _, lookup = definition(bridge, "eval-calls-definition-returns-clause-lexical", r" .*: .+")
    require("Captured defSymbol want it.args.defs.now it.args.parent entry.0.now entry.1.now entry.2" in lookup
            and "no-shadow want later absent" in lookup and "no-export want after clear" in lookup,
            "jq.recursion must exclude later declarations")
    check_recursion_witnesses(bridge)
    require(("1 as $x | def f: if . == 0 then $x else 2 as $x | . - 1 | f end; 3 as $x | f",
             b"2\n", b"1\n") in examples
            and ("7 as $x | def f: if . == 0 then $x else ., (9 as $x | . - 1 | f) end; 8 as $x | f",
                 b"2\n0\n", b"2\n1\n7\n7\n") in examples
            and ("def k: 1; def f: if . == 0 then k else . - 1 | f end; def k: 2; f", b"2\n", b"1\n") in examples,
            "jq.recursion needs capture, shadowing and ordered CLI witnesses")
    return (tuple(definition(model, name, r" .*: .+", equations=True)
                  for name in ("Captured", "Shadows", "readSlot", "lookup"))
            + tuple(definition(specs, name, r" .*: .+", equations=True)
                    for name in ("defSymbol", "DefinitionHit", "FrameTrace", "exports", "Visible")))


def check_map(binding, declarations, test, clause, equation, proof, examples, bridge, model, specs):
    path = "src/eval/calls.rt"
    guarantee = """
        {
            (trace : List (specs.MapVisit T E)) × (out : List T) × (status : Result ⊤ E) ×
            specs.MapVisits (λ f x a r b g.
                F-FnMut.post f (record { now = x }, record { old = a; new = b }) r g)
                items.now visit.old [] status visit.new out trace ×
            ((V : Type 0) (view : V → T) (label : ℕ → E) (meaning : V → List (Result V (E ⊎ ℕ)))
                (xs : List V) → items.now ≡ specs.mapView view xs →
                specs.MapRealizes view label meaning xs [] trace →
                (ys : List V) × out ≡ specs.mapView view ys ×
                    specs.collect label (specs.mapEvents meaning xs) [] ≡ specs.mapResult status ys) ×
            specs.MapPublished G-FnMut.post publish.old out status result publish.new
        }
    """
    require(binding["file"] == path and binding["function"] == "map_array"
            and binding["clause"] == "collection" and binding["model"]["name"] == "mapArray"
            and clause == rt.tokens(guarantee)[0], "jq.map needs its ordered collection contract")
    require(test.module == "rjaq::eval::calls" and test.test == "map_collects_whole_values_before_publication"
            and calls(test.body, "run_cli"), "jq.map needs a native regression through the resolved builtin")

    # The specialization starts after lexical resolution and array shortcuts.
    # Preserve the actual operand, clone, callback and publication at this boundary.
    dispatch(declarations, "src/eval.rt", "eval", """
        Expr::Call(..) => { product::each(expr, input, env, &mut |v| emit(v?)) }
    """)
    branch = dispatch(declarations, "src/eval/product.rt", "each", "Expr::Call(name, args) =>")[0]
    lookup = tuple(rt.tokens("match calls::resolve(name, args.len(), env)"))
    forward = tuple(rt.tokens("_ => forward(emit, &mut |out| calls::builtin(name, args, input, env, out)),"))
    require(branch[1:1 + len(lookup)] == lookup and calls(branch[1 + len(lookup)], "bind_args")
            and branch[-2][-len(forward)-1:-1] == forward
            and not any(isinstance(t, tuple) and '"map"' in t for t in branch[-2]),
            "jq.map needs lexical lookup before builtins")
    _, builtin = declarations[path, "builtin"]
    arm = tuple(rt.tokens('("map", 1) => map(argument(args, 0)?, input, env, emit),'))
    arms = builtin[3]
    places = [i for i, t in enumerate(arms) if isinstance(t, tuple) and '"map"' in t]
    require(builtin[1:3] == tuple(rt.tokens("match (name, args.len())")) and len(places) == 1
            and arms[places[0]:places[0] + len(arm)] == arm
            and all(isinstance(arms[i - 1], tuple) and arms[i - 1][1].startswith('"')
                    for i, t in enumerate(arms[:places[0]]) if t == "=>"),
            "expected the one-argument map builtin")
    _, body = declarations[path, "map"]
    array = tuple(rt.tokens("if let Value::Array(items) = input"))
    fallback = tuple(rt.tokens("""
        return map_array(items, &mut |(item, out)| {
            eval(filter, item, env, &mut |value| map_result(out, value.clone()))
        }, &mut |out| emit(&Value::array(out)));
    """))
    require(any(body[i - len(array):i] == array and isinstance(t, tuple)
                and t[-len(fallback)-1:-1] == fallback for i, t in enumerate(body)),
            "jq.map needs the array fallback and one publication")
    for name, contract, action in [
        ("map_push", "ensures whole { specs.Pushed out.old value out.new }", "{ out.push(value); }"),
        ("map_result", "ensures one { specs.Pushed out.old value out.new × result ≡ Ok tt }",
         "{ map_push(out, value); Ok(()) }"),
    ]:
        declaration, body = declarations[path, name]
        require(declaration[-3:] == rt.tokens(contract) and body == rt.tokens(action)[0],
                "jq.map needs one whole value per callback")
    require(equation == "mapArray f xs = gather (pipe (iterate xs) f) (λ tail. tail) ∷ []"
            and "Pushed before value after = after ≡ before ++ (value ∷ [])" in specs
            and "mapEvents meaning (x ∷ xs) = meaning x ++ mapEvents meaning xs" in specs,
            "expected the finite map expansion and whole-value append")
    require("mapArray (operand meaning) (mapItems number string xs noElements)" in proof
            and "map-denotes number string label meaning (operand meaning)" in proof
            and "let (trace, prefix) = it.rows.invariant" in proof
            and "map-exact post items it.args.visit.old it.args.visit.new" in proof
            and any(b.startswith("map-exact post ") and "replay-map post view label meaning xs" in b
                    and "answer-exact label observed" in b for b in bridge)
            and any(" replay-map : " in b and "continue-map label (meaning x)" in b
                    and "stop-map label (meaning x)" in b for b in bridge)
            and has_local_theorem(bridge,
                "map-denotes : (label : ℕ → E) (meaning : T → List (Result T (E ⊎ ℕ))) "
                "(f : Json N S → Stream (Json N S)) → ((x : T) → f (value x) ≡ mapStream (meaning x)) → "
                "(xs : List T) → MapAnswer label (mapArray f (mapItems xs noElements)) "
                "(collect label (mapEvents meaning xs) []) unfolding mapItems"),
            "jq.map must derive the observable result for the whole loop")
    require("int-tag _ = (3, [])" in bridge and "same-visitor f _ _ _ _ g = g ≡ f" in bridge
            and any(b.startswith("map-example xs ") and "map-exact same-visitor" in b for b in bridge),
            "jq.map needs checked occurrences with an unchanged visitor and equal model tags")
    check_map_witnesses(bridge)
    require(("map(if . == 1 then empty else ., [.] end)", b"[2,1,3]\n", b"[2,[2],3,[3]]\n") in examples
            and ("map(if . == 0 then empty else 4,5 end)", b"[0,1]\n", b"[4,5]\n") in examples
            and ("map(empty)", b"[]\n[1,2]\n", b"[]\n[]\n") in examples
            and ('def map(f): [17]; map(error("shadowed"))', b"[1,2]\n", b"[17]\n") in examples
            and any(row[0].startswith("map(") and row[2:] == (b"", "-c", 5, b'jq: error (at <stdin>:1): first\n')
                    for row in examples)
            and any("break $l" in row[0] and row[2:] == (b"", "-ec", 4, b"") for row in examples),
            "jq.map needs whole nested values, empty collection and both first signals")
    return (tuple(definition(model, name, r" .*: .+", equations=True) for name in ("iterate", "gather"))
            + tuple(definition(specs, name, r" .*: .+", equations=True)
                    for name in ("Pushed", "Contributes", "mapEvents", "collect", "MapVisit", "MapVisits",
                                 "mapView", "MapRealizes", "mapResult", "MapPublished")))


UPDATE_PATH = "src/eval/update.rt"
UPDATE_WITNESSES = (
    ("edit-forward", "0 ∷ 1", "erase-slot", "20 ∷ 40", 10, 30),
    ("edit-reverse", "1 ∷ 0", "erase-slot", "30 ∷ 40", 20, 10),
    ("edit-repeat", "0 ∷ 0", "erase-slot", "30 ∷ 40", 10, 20),
    ("edit-replace", "0 ∷ 0", "increment-slot", "12 ∷ 20 ∷ 30 ∷ 40", 10, 11),
)


def check_update_witnesses(bridge):
    require("edit-input = 10 ∷ 20 ∷ 30 ∷ 40 ∷ []" in bridge
            and "erase-slot _ = firstChoice []" in bridge
            and "increment-slot x = firstChoice (natSucc x ∷ 0 ∷ [])" in bridge
            and "EditExample keys choose final = EditTrace edit-input keys choose final × "
                "update edit-input keys choose ≡ some final" in bridge,
            "jq.update needs concrete indexed edits and their model results")
    erasure, term = witness(bridge, "edit-erasure")
    require(erasure == "int-tag 0 ≡ int-tag 1 × editView int-tag (choose-edit 0) ≡ none × "
            "editView int-tag (choose-edit 1) ≡ some (int-tag 2) × "
            "EditTrace (0 ∷ 1 ∷ 2 ∷ []) (0 ∷ 0 ∷ []) choose-edit (2 ∷ 2 ∷ []) × "
            "update (0 ∷ 1 ∷ 2 ∷ []) (0 ∷ 0 ∷ []) choose-edit ≡ some (2 ∷ 2 ∷ [])"
            and "(0, refl, (1, refl, refl))" in term and "trace-update" in term,
            "jq.update needs distinct choices for identical projected values")
    for name, keys, operation, result, left, right in UPDATE_WITNESSES:
        args = f"({keys} ∷ []) {operation} ({result} ∷ [])"
        require(witness(bridge, name) == (
            f"EditExample {args}",
            f"edit-example {args} ({left}, refl, ({right}, refl, refl))",
        ), f"jq.update needs the visits and exact final array for {name}")


@cache
def jq_transition():
    """Account for the one switch from archived rjaq output to the jq oracle.

    Freeze full commands and both observations. A later case cannot broaden
    the exception or turn a jq regression into a change of expectation.
    """
    data = ROOT / "tests/jq"
    cases = b"".join((data / "cases.jsonl").read_bytes().splitlines(keepends=True)[:1190])
    audit = (data / "audit.json").read_bytes()
    require(hashlib.sha256(cases).hexdigest() == "d8d6f1d52ada8ad14a64f5a24d542ff2b91ee79247740be1522ccc8e0496c359"
            and hashlib.sha256(audit).hexdigest() == "6117bd4fc5ea0678ca1dcec61ec95e4ee5f3bf287d8312358bea1d508031f88a",
            "changed jq compatibility transition evidence")
    history = json.loads(audit)["model"]
    oracles, changes = {}, {}
    for name, flags, query, raw, target in map(json.loads, cases.splitlines()):
        key, _, _ = name.partition("/")
        if key.startswith("rjaq.") or name not in history:
            continue

        def example(observation):
            status, out, err = observation
            return query, raw.encode(), out.encode(), flags, status, err.encode()

        # jqlang/jq#3633 fixes the 1.8.2 initializer backtracking bug.
        # jqlang/jq#3888 keeps break out of the exception handler.
        fixed = {"jq.reduce/17": [0, "0\n1\n", ""], "jq.catch/9": [4, "", ""]}
        new = example(fixed.get(name, target))
        oracles.setdefault(key, set()).add(new)
        old = example(history[name]["rjaq"])
        if old != new:
            changes[key, old] = new
            if name in ("jq.reduce/8", "jq.reduce/13", "jq.reduce/16"):
                # Before the carry fix, these cases gained the jq header
                # while still returning the wrong accumulator.
                framed = (*old[:-1], b"jq: error (at <stdin>:1) (not a string): " + old[-1][7:])
                changes[key, old] = framed
                changes[key, framed] = new
    return oracles, changes


def full_case(case):
    return case if len(case) == 6 else (*case, "-c", 0, b"")


def check_oracle(key, examples):
    require(jq_transition()[0][key] <= set(map(full_case, examples)),
            f"{key} needs all pinned jq counterexamples")


def retained_examples(key, old, new):
    missing = set(old) - set(new)
    if not missing:
        return True
    changes = jq_transition()[1]
    present = set(map(full_case, new))
    # These two extension replays now include the next input error,
    # following the evaluation error. Freeze both complete observations.
    structured = {
        "rjaq.stream": "7b862df682869e082660c58ed73b17795426fc47e1783f9e37f2627f07376b9e",
        "rjaq.planner": "24384de96404368dd0d0b9b75c24b55f3fb94599ea20d54589f3c05ef539d0ea",
    }
    for case in missing:
        if key in structured and any(
            hashlib.sha256(repr((case, candidate)).encode()).hexdigest() == structured[key] for candidate in new
        ):
            continue
        next_case = changes.get((key, full_case(case)))
        if next_case not in present and changes.get((key, next_case)) not in present:
            return False
    return True


def diagnostic_examples(key, examples, previous):
    # Historical witnesses keep their original bytes in the inventory.
    # Match their corresponding jq diagnostics when checking old sources.
    if not previous:
        return examples
    changes = jq_transition()[1]
    return tuple(changes.get((key, full_case(case)), case) if len(case) == 6 and (
        case[5].startswith(b"Error: ") or
        (key == "jq.catch" and case[0] == "label $o | ((try (input,break $o,input) catch 9) + empty),input")
    ) else case for case in examples)


def check_update_route(declarations, *, pathless=False, previous=False):
    # Bind the fixed-index arm to the checked step, including its continuation.
    path = UPDATE_PATH
    dispatch(declarations, "src/eval.rt", "eval",
             "Expr::Update(kind, place, rhs) => update::assign(*kind, place, rhs, input, env, emit),")
    edit = declarations[path, "edit_slot"][0]
    capture = declarations[path, "first_result"][0]
    require(edit.count("requires") == 1 and edit[-5:-3] == rt.tokens("requires { index < length items }")
            and "requires" not in capture and capture[-3:] ==
                rt.tokens("ensures capture { slot.new ≡ Some value × result ≡ Err stop }"),
            "jq.update needs all in-bounds slots and an exact first-result capture")
    assign = declarations[path, "assign"][1]
    update = tuple(rt.tokens("if matches!(kind, Assign::Update)"))
    special = tuple(rt.tokens('if let Expr::Call(name, args) = place && name == "getpath" &&'))
    fallback = tuple(rt.tokens("return apply(place, input, env, &mut |v, out| eval(rhs, v, env, out), emit, );"))
    # The old comma route applied deletions to a shrinking root. Only a
    # historical snapshot may use it as evidence for the sequence model.
    direct = tuple(rt.tokens("""
        if let Expr::Path(base, steps) = place && matches!(base.as_ref(), Expr::Id)
            && let [Step { lookup: Lookup::Index(Expr::Literal(key @ Value::Int(i))), .. }] = steps.as_slice()
            && let Value::Array(xs) = input && paths::offset(xs.len(), *i).is_some()
        {
            return indexed(input, key, false, env, &|v, out| eval(rhs, v, env, out), emit);
        }
        if matches!(place, Expr::Id | Expr::Comma(_, _) | Expr::Path(_, _))
    """))
    arm = assign[5]
    require(assign[1:5] == update and arm[1:1 + len(special)] == special
            and arm[-1 - len(fallback):-1] == fallback and arm.count(";") == 1,
            "jq.update needs the actual |= assignment and its RHS")
    before = arm[1:-1 - len(fallback)]
    if not pathless:
        body = before[-1]
        if calls(body, "modify"):
            require(body == rt.tokens("{ return modify(place, input, env, &|v, out| eval(rhs, v, env, out), emit); }")[0],
                    "jq.update must forward the unchanged target and replacement")
            _, body = declarations[path, "modify"]
        require(before[-1 - len(direct):-1] == direct and calls(body, "trace")
                and calls(body, "remove"), "jq.update needs a single-slot route and deferred deletions")
        before = before[:-1 - len(direct)]
    require(before[-1][0] == "{" and sum(isinstance(t, tuple) and t[0] == "{" for t in before) == 1,
            "unexpected dispatch before the indexed update")
    dispatch(declarations, path, "apply", "Expr::Id => change(input, emit),", subject="place")
    dispatch(declarations, path, "apply", """
        Expr::Comma(l, r) => apply(l, input, env, change, &mut |v| {
            pipe_step(r.as_ref(), Ok(v), &mut |request: Result<(&Expr, &Value), Signal>| {
                let (right, current) = request?;
                apply(right, current, env, change, emit)
            })
        }),
    """, subject="place")
    dispatch(declarations, path, "apply", """
        Expr::Path(base, path) => {
            let fixed = paths::prepare(base, path, input, env)?;
            apply(base, input, env, &mut |child, out| {
                let mut current = None;
                paths::bind_indices(path, input, env, &fixed, &mut |keys| {
                    let old = current.take();
                    steps(path, keys, old.as_ref().unwrap_or(child), env, change, &mut |y| {
                        current = Some(y.clone());
                        Ok(())
                    })
                })?;
                out(current.as_ref().unwrap_or(child))
            }, emit)
        }
    """, subject="place")
    steps = declarations[path, "steps"][1]
    prefix = """{
        let Some((step, rest)) = path.split_first() else { return change(v, emit); };
        let (key, tail) = paths::next_key(keys)?;
        let mut descend = |x: &Value, out: &mut Emit<'_>| steps(rest, tail, x, env, change, out);
    """
    # Only a historical snapshot may reject a null slice before indexed().
    guard = """
        if step.range && !paths::sequence(v) {
            return if step.optional { emit(v) } else { Err("expected string or array".to_string().into()) };
        }
    """
    suffix = """
        if matches!(step.lookup, Lookup::Each) { each(v, step.optional, env, &mut descend, emit) }
        else { indexed(v, key, step.optional, env, &mut descend, emit) }
    }"""
    require(steps == rt.tokens(prefix + suffix)[0] or
            (previous and steps == rt.tokens(prefix + guard + suffix)[0]),
            "jq.update needs indexed descent into the current value")
    indexed = declarations[path, "indexed"][1]
    slot = tuple(rt.tokens("""
        (Value::Array(xs), Value::Int(i)) => {
            if let Some(j) = paths::offset(xs.len(), *i) {
                let out = xs.to_vec();
                if j >= out.len() { return Err("index out of bounds".to_string().into()); }
                let out = edit_slot(out, j, &mut |v| first(v, env, change))?;
                return emit(&Value::array(out));
            }
        }
    """))
    require(indexed[1:3] == tuple(rt.tokens("match (v, k)")) and indexed[3][1:1 + len(slot)] == slot,
            "jq.update must publish exactly the checked edit or propagate the signal")
    require(declarations[path, "first"][1] == rt.tokens("""{
        let mut value = None;
        let id = env.id()?;
        let r = change(v, &mut |x| first_result(&mut value, x.clone(), Signal::Stop(id)));
        calls::stopped(r, id)?;
        Ok(value)
    }""")[0] and declarations["src/eval/calls.rt", "stopped"][1] == rt.tokens("""{
        match result { Err(Signal::Stop(n)) if id == n => Ok(()), other => other, }
    }""")[0], "jq.update must stop on the first result and preserve unrelated signals")


def check_update(binding, declarations, test, clause, proof, examples, bridge, model, specs, *, pathless, previous):
    guarantee = """{
        (current : T) × (choice : Result (Option T) E) × HasAt items index current ×
        F-FnMut.post visit.old (record { now = current }) choice visit.new ×
        result ≡ specs.slotResult items index choice ×
        ((V : Type 0) (view : V → T) (xs : List V) (x : V) (choose : V → Option V) →
            items ≡ specs.mapView view xs → HasAt xs index x →
            choice ≡ Ok (specs.editView view (choose x)) →
            current ≡ view x ×
            (next : List V) × next ≡ specs.applySlot xs index (choose x) ×
            result ≡ Ok (specs.mapView view next) ×
            ((rest : List ℕ) (final : List V) → specs.EditTrace next rest choose final →
                specs.EditTrace xs (index ∷ rest) choose final))
    }"""
    require(binding["file"] == UPDATE_PATH and binding["function"] == "edit_slot"
            and binding["clause"] == "pathless" and binding["model"]["name"] == "update"
            and clause == rt.tokens(guarantee)[0], "jq.update needs the pathless edit contract")
    require(test.module == "rjaq::eval::update" and test.test == "fixed_edits_compose_on_the_current_array"
            and calls(test.body, "run_cli"), "jq.update needs a native regression through the evaluator")
    check_update_route(declarations, pathless=pathless, previous=previous)
    check_update_witnesses(bridge)
    require("let complete : update xs (i ∷ rest) choose ≡ some final" in proof
            and "trace-update next rest choose final tail" in proof
            and proof.endswith("update-trace xs (i ∷ rest) choose final complete))")
            and "view-at view xs i x selected" in proof and "view-slot view xs i x (choose x) selected" in proof
            and has_local_theorem(bridge, "trace-update : (xs : List T) (keys : List ℕ) "
                                  "(choose : T → Option T) (final : List T) → "
                                  "EditTrace xs keys choose final → update xs keys choose ≡ some final")
            and has_local_theorem(bridge, "update-trace : (xs : List T) (keys : List ℕ) "
                                  "(choose : T → Option T) (final : List T) → "
                                  "update xs keys choose ≡ some final → EditTrace xs keys choose final")
            and any(b.startswith("eval-update-first_result-returns-clause-capture g it = ")
                    and "it.args.slot.new ≡ firstChoice (it.args.value ∷ [])" in b for b in bridge),
            "jq.update needs both directions of the trace proof and first-result capture")
    if not pathless:
        check_oracle("jq.update", examples)
    return (tuple(definition(model, name, r" .*: .+", equations=True)
                  for name in ("editAt", "replaceHead", "firstChoice"))
            + tuple(definition(specs, name, r" .*: .+", equations=True)
                    for name in ("mapView", "editView", "applySlot", "slotResult", "EditTrace")))


def check_stream(binding, declarations, test, clause, equation, proof, examples, bridge, specs, native):
    guarantee = """
        {
            specs.Trace (λ r x s. R-FnMut.post r tt x s)
                (λ h v y k. F-FnMut.post h (record { now = v }) y k)
                read.old apply.old result read.new apply.new
        }
    """
    require(binding["file"] == "src/main.rt" and binding["function"] == "serial_records"
            and binding["clause"] == "stream" and binding["model"]["name"] == "serial"
            and clause == rt.tokens(guarantee)[0], "rjaq.stream needs the serial production contract")
    require(test.module == "rjaq::tests" and test.test == "serial_records_preserve_prefix_and_first_failure"
            and calls(test.body, "process"), "rjaq.stream needs a native regression through Program")
    # The contract covers the whole loop. Check the surrounding CLI dispatch
    # separately, including error propagation and the returned status.
    _, body = declarations["src/main.rt", "impl Program::execute_stream"]
    dispatch = tuple(rt.tokens("""
        let mut run = |sink: &mut dyn Write| {
            if opts.null_input {
                self.apply(&self.expr, &runtime, &Value::Null, sink, status, batch)?;
            } else {
                serial_records(&mut |()| runtime.next_input(), &mut |value| {
                    let mut expr = &self.expr;
                    if let Some((test, tail)) = &predicate {
                        match test.accepts(value) {
                            Ok(false) => return Ok(()),
                            Ok(true) => expr = tail,
                            Err(_) => {}
                        }
                    }
                    self.apply(expr, &runtime, value, sink, status, batch).map(|_| ())
                })?;
            }
            Ok(status.last)
        };
        if batch { run(&mut io::BufWriter::new(out)) } else { run(out) }
    """))
    require(body[-len(dispatch)-1:-1] == dispatch, "expected serial_records between next_input and apply")
    require(equation.splitlines() == [
        "serial expand [] = []",
        "serial expand (x ∷ xs) = expand x ++ serial expand xs",
    ], "expected ordered expansion of all input events")
    preservation = definition(bridge, "serial_records-records-preserved",
                              r" .*: serial_records-records-preserved-goal .*")[1]
    require("prefix-step" in preservation and "done v prefix" in preservation
            and "it.records.invariant" in proof and "let complete = trace-complete" in proof
            and all("complete " + stop in proof for stop in ("eof", "(read-error", "(visit-error"))
            and any("serial-result score (events meaning rows)" in b
                    and "serial-observed meaning score done stop rows placed seen" in b for b in bridge)
            and any("SerialRun score (serialTrace (expand meaning) rows)" in b
                    and "serial-resume meaning score (Ok v ∷ []) rest" in b for b in bridge)
            and has_local_theorem(bridge,
                "serial-result : (score : A → ℕ) → (xs : List (Result A E)) → "
                "{before after : List A × ℕ} {result : Result ⊤ E} → "
                "SerialRun score (emissions xs) before result after → Replies score xs before result after"),
            "expected the actual loop, successful prefix, continuation and first failure")
    # A cursor predicate on the logical closure alone could rule out every
    # nonempty run. Demand checked successive reads and visits even when
    # neither callback changes its logical state.
    shared = native.get(("rjaq::tests", "serial_records_with_shared_state"))
    require(shared and calls(shared.body, "serial_records") and calls(shared.body, "next_input"),
            "expected a shared reader regression")
    witness = next((b for b in bridge if b.startswith("hidden-eof : ")), "")
    require("hidden-read r _ s = s ≡ r" in bridge and "hidden-visit h _ _ k = k ≡ h" in bridge
            and witness == (
                "hidden-eof : (trace : Trace hidden-read hidden-visit tt tt (Ok tt) tt tt) × "
                "trace.0 ≡ true ∷ false ∷ [] × trace.1 ≡ eof × "
                "((v : Bool) → emissions (duplicate v) ≡ "
                "jaq_pipe (jaq_comma (jaq_identity (Ok v)) (jaq_identity (Ok v))) jaq_identity) × "
                "Replies truth-score (events duplicate (Ok true ∷ Ok false ∷ [])) "
                "([], 4) (Ok tt) (true ∷ true ∷ false ∷ false ∷ [], 1)")
            and any(b.startswith("hidden-eof = ") and "trace-complete hidden-read hidden-visit" in b
                    and "trace.7 Bool duplicate truth-score" in b for b in bridge),
            "expected a checked two-record instance on unchanged read and visit states")
    # These two independent lemmas are not dependencies of the EOF witness.
    # Check the statements themselves even after refreshing the inventory.
    require("hidden-failure : (trace : Trace hidden-read hidden-visit tt tt (Err 37) tt tt) × "
            "trace.0 ≡ true ∷ [] × trace.1 ≡ visit-error false 37 × "
            "Replies truth-score (events partial (Ok true ∷ Ok false ∷ Ok true ∷ Err 53 ∷ [])) "
            "([], 4) (Err 37) (true ∷ true ∷ false ∷ [], 1)" in bridge
            and any(b.startswith("hidden-failure = ") and "trace-complete hidden-read hidden-visit" in b
                    and "trace.7 Bool partial truth-score" in b for b in bridge),
            "expected the prefix and first error of a failed visit")
    require(has_local_theorem(bridge,
            "fresh-suffix : (done rest : List (Result T E)) → {before middle tail : List A × ℕ} "
            "{combined : ℕ} → SerialRun score (serialTrace (expand meaning) done) before (Ok tt) middle → "
            "SerialRun score (serialTrace (expand meaning) rest) ([], 4) (Ok tt) tail → "
            "(tail.1 ≡ 4 → combined ≡ middle.1) → (tail.1 ≢ 4 → combined ≡ tail.1) → "
            "SerialRun score (serialTrace (expand meaning) (done ++ rest)) before (Ok tt) "
            "(middle.0 ++ tail.0, combined)"),
            "expected status preservation across a fresh suffix")
    require(("(., .) | .", b"true\nfalse\n", b"true\ntrue\nfalse\nfalse\n", "-ec", 1, b"") in examples
            and ("if . == 0 then empty else . end", b"2\nfalse\n0\n0\n", b"2\nfalse\n", "-ec", 1, b"")
            in examples, "expected successive visits and last status across an empty tail")
    require(("(., .) | .", b"1\n2\n3\n", b"1\n1\n2\n2\n3\n3\n", "-ec", 0, b"") in examples
            and any(r[0] == ".v, .v[]" and len(r) == 6 and r[4] == 5 and b'"category":"input"' in r[5]
                    for r in examples)
            and any(r[0] == ".v, .v[]" and len(r) == 6 and r[4] == 5 and b'"category":"evaluation"' in r[5]
                    for r in examples), "rjaq.stream needs ordered bytes and both first-failure cases")
    # These definitions are part of the generated postcondition. Include
    # every equation in the same parent comparison as the independent model.
    require("Delivers score xs before result after = result ≡ first xs × "
            "after.0 ≡ before.0 ++ output xs × after.1 ≡ status score before.1 xs" in specs,
            "missing observable serial result")
    stop = [b for b in specs if b.startswith("pub data Stop ")]
    trace = [b for b in specs if b.startswith("mod _ ") and "abbrev pub Trace :" in b]
    require(len(stop) == len(trace) == 1
            and "read r (Ok (Some v)) u × visit h v (Ok tt) j × Prefix vs u j s k" in trace[0]
            and "read r (Ok (Some v)) s × visit h v (Err e) k" in trace[0]
            and "Prefix done r h u j × Last stop u j s k × result ≡ answer stop × Refines done stop result"
            in trace[0]
            and "Positioned done stop rows → Observed meaning score done stop before after → "
                "Delivers score (events meaning rows) before result after" in " ".join(specs),
            "expected ordered read and visit occurrences through EOF or first failure")
    return (stop[0], trace[0], witness) + tuple(
        definition(specs, name, r" .*: .+", equations=True)
        for name in ("events", "first", "output", "status", "Delivers", "answer", "Positioned", "Observed", "Refines")
    )


def check_planner(binding, declarations, test, clause, equation, proof, examples, bridge, model, sources, replay):
    """The default classifier alone cannot establish a reader refinement."""
    path = "src/planner.rt"
    guarantee = """{ result ≡ true ↔ (right.now ≡ types.parser-Expr.Empty ⊎
        ((v : _) × right.now ≡ types.parser-Expr.Literal v × v.0 < 10)) }"""
    require(binding["file"] == path and binding["function"] == "constant_default"
            and binding["clause"] == "independent" and clause == rt.tokens(guarantee)[0]
            and binding["model"]["name"] == "constantDefault"
            and equation == "constantDefault nil literal scalar right = "
                "right ≡ nil ⊎ ((v : _) × right ≡ literal v × scalar v)"
            and "constantDefault PathExpr.Empty PathExpr.Literal (λ v. v.0 < 10) it.args.right.now" in proof,
            "rjaq.planner needs the exact constant-default classification")

    def contains(items, code):
        needle = tuple(rt.tokens(code))

        def visit(group):
            return (any(group[i:i+len(needle)] == needle for i in range(len(group) - len(needle) + 1))
                    or any(visit(t) for t in group if isinstance(t, tuple)))
        return visit(tuple(items))

    # Keep the generated contract at choose itself, the mandatory path
    # restriction and the dispatch to the already checked serial loop.
    decision, choose = declarations[path, "choose"]
    _, project = declarations[path, "projection"]
    require(contains(decision, """ensures path_default {
        (left right : _) → (input : _) → (keys : _) → (batch : _) →
        expr.now ≡ types.parser-Expr.Alt left right →
        result ≡ Ok (types.planner-Plan.Regular input batch) →
        input ≡ types.planner-Input.Path keys →
        format.now ≡ [ 106, 115, 111, 110 ] × opts.now.seq ≡ false × opts.now.stream ≡ false ×
        opts.now.null_input ≡ false × opts.now.slurp ≡ false × opts.now.max_groups ≡ None ×
        opts.now.max_group_bytes ≡ None × (right ≡ types.parser-Expr.Empty ⊎
        ((v : _) × right ≡ types.parser-Expr.Literal v × v.0 < 10)) }""")
            and contains(choose, """None => match projection(expr) {
                Some(keys) => Input::Path(keys), None => Input::Records, }""")
            and contains(project, """if let Expr::Alt(left, right) = expr {
                if !constant_default(right) { return None; } return mandatory_path(left); }""")
            and calls(declarations[path, "mandatory_path"][1], "single_keys")
            and contains(declarations["src/planner/view.rt", "single_keys"][1],
                         "if steps.iter().any(|step| step.optional) { return None; }"),
            "expected only mandatory paths and independent defaults in JSON projection")
    _, execute = declarations["src/main.rt", "impl Program::execute_stream"]
    _, read = declarations["src/main.rt", "impl < R : Read + Drop + 'static > Records < R >::read"]
    _, child = declarations["src/json.rt", "impl < 'a > Keep < 'a >::child"]
    _, obj = declarations["src/json.rt", "impl < S : Source > Reader < S >::object"]
    require(contains(execute, "Input::Path(keys) => (RecordMode::Records(keys), None),")
            and contains(read, "RecordMode::Records(path) => self.reader.read_path(path),")
            and contains(declarations["src/json.rt", "impl < R : Read + Drop > Stream < R >::read_path"][1],
                         "self.read_selected(Keep::path(path, None))")
            and contains(child, """Self::Path(Value::Str(name), rest, sink) => {
                if retain_path_key(key, name, matched) { Keep::path(rest, sink.as_deref_mut()) }
                else { Keep::Skip } }""")
            and contains(obj, """let child = keep.child(&key, matched);
                let retain = !matches!(child, Keep::Skip); let value = self.value(depth, child)?;"""),
            "expected the path reader to apply its proved key decision and validate skipped fields")

    # A proof of hits alone allows the reader to retain unrelated keys.
    # Check the scan premise as well, including plain misses and decoded names.
    key_contract = declarations["src/json.rt", "retain_path_key"][0]
    require("requires" not in key_contract and key_contract[-3:] == rt.tokens("""ensures selected {
        (decoded : _) →
        ((key.now ≡ (7, decoded) × (matched ≡ true → decoded ≡ name.now)) ⊎
         (key.now ≡ (0, []) × decoded ≢ name.now)) →
        (result ≡ true ↔ decoded ≡ name.now)
    }"""), "expected the exact path-key decision for matches, misses and decoded names")
    selected = definition(bridge, "json-retain_path_key-returns-clause-selected",
                          r" .*: .+json-retain_path_key-returns-clause-selected-goal .*")[1]
    statement, term = witness(bridge, "path-failure")
    require("Chosen name decoded it.if-matches.value" in selected and "same_if_list_eq" in selected
            and any("trace-complete viewed-read viewed-visit" in b and "lifted.7" in b for b in bridge)
            and any("project-default wanted matches exact" in b and "viewed-refines view read visit trace" in b
                    and "path-events rows (gate.0 accepted) masks" in b
                    and "refines A path-eval score (projected-rows rows) before after placed seen" in b
                    for b in bridge)
            and "trace.0 ≡ true ∷ true ∷ [] × trace.1 ≡ read-error 37" in statement
            and "Replies truth-score (events path-example path-source) ([], 4) (Err 37) (true ∷ false ∷ [], 1)"
                in statement and "path-refines true" in term and "path-source masks truth-score" in term,
            "expected projection through a nonempty, occurrence-indexed serial trace")
    reference = tuple(definition(model, name, r" .*: .+", equations=True)
                      for name in ("Chosen", "Members", "Mask", "retain", "fieldValue", "withDefault", "fieldDefault"))
    require("Chosen wanted key retained = retained ≡ true ↔ key ≡ wanted" in reference[0]
            and any("retained-field wanted matches exact row mask" in b
                    and "fallback-stable accepted row" in b for b in model), "expected independent field lookup")
    native = rt.tokens(sources["src/planner/tests/reference.rt"].decode())
    require(test.module == "rjaq::planner::tests::reference" and test.test == "field_default_preserves_records"
            and calls(test.body, "plan_file") and calls(test.body, "check")
            and contains(native, "plan: Plan::Regular { input: Input::Records, batch: false },")
            and contains(native, "let control = execute(&program, ordinary, data);"),
            "expected native plan checks against the same program forced to records")
    runs = [n for n in ast.parse(replay).body if isinstance(n, ast.FunctionDef) and n.name == "planner_runs"]
    require(len(runs) == 1 and sum(isinstance(n, ast.YieldFrom) for n in ast.walk(runs[0])) == 2
            and b'def ordinary: .; ordinary | ({query})' in replay
            and b'stream_runs(program, option, control, data, "records")' in replay
            and b'results = planner_runs(program, option, query, source)' in replay
            and b'json.loads(explain.stdout)["plan"] != plan' in replay
            and (".k // .", b'{"k":false,"sibling":42}\n', b'{"k":false,"sibling":42}\n',
                 "-ec", 0, b"") in examples
            and {r[4] for r in examples if r[0] == ".k // empty" and len(r) == 6} >= {0, 4, 5}
            and any(r[0] == ".k // false" and r[2:] == (b"0\nfalse\n", "-ec", 1, b"") for r in examples)
            and any(r[2:5] == (b"17\n", "-ec", 5) and b'"line":2,"byte":14' in r[5] for r in examples),
            "expected planned and forced-serial replays including fallback, empty output, prefix and first fault")
    return reference

def proof_binding(key, binding, declarations, native, model, bridge, examples, data, sources,
                  *, previous=False, full=False):
    require(isinstance(binding, dict) and set(binding) ==
            {"file", "function", "clause", "model", "test", "counterexample"}, "invalid proof binding")
    path, name, clause = (binding[k] for k in ("file", "function", "clause"))
    require((path, name) in declarations, f"missing production function {path}:{name}")
    declaration, _ = declarations[path, name]
    matches = [declaration[i + 2] for i, word in enumerate(declaration)
               if word == "ensures" and declaration[i + 1] == clause]
    # The composition clauses refer to the result inside nested branches.
    # Check their complete token trees against the reviewed guarantees below.
    require(len(matches) == 1 and (key in COMPOSITIONS or key in ("jq.map", "jq.catch", "jq.reduce") or
            ("result" in matches[0] and matches[0][1:-1] != ("result", "≡", "result"))),
            f"missing named production postcondition {name}.{clause}")
    require(any(calls(body, name) for key, (_, body) in declarations.items()
                if key[0] == path and key[1] != name), f"no production call to {name}")

    require(isinstance(binding["test"], str), f"invalid native test for {name}")
    test = binding["test"].removeprefix("rjaq::")
    item = native.get(tuple(("rjaq::" + test).rsplit("::", 1)))
    require(item and item.calls and calls(item.body, name), f"missing native check of {name} in {test}")

    spec = binding["model"]
    require(isinstance(spec, dict) and set(spec) == {"file", "name"} and spec["file"] == MODEL
            and isinstance(spec["name"], str) and spec["name"].isidentifier(), "invalid independent model binding")
    symbol = spec["name"]
    reference = definition(model, symbol, r" .*: .+", equations=True)
    # The crate prefix is implicit. The generated goal and its public proof
    # must name this production function and this specific postcondition.
    module = path.removeprefix("src/").removesuffix(".rt").replace("/", "-")
    target = ("" if module == "main" else module + "-") + name + "-returns-clause-" + clause
    _, proof = definition(bridge, target, r" (?:\{[^}]*\} )?: (?:⦃.+⦄ → )?" + re.escape(target) + r"-goal(?: .*)?")
    aliases = []
    for line in bridge:
        if re.fullmatch(r"from (?:Rattle\.rjaq\.crate\.(?:proofs\.)?)?[Ss]emantics use .+", line):
            for entry in line.split(" use ")[1].split(","):
                if match := re.fullmatch(re.escape(symbol) + r"(?: as (\w+))?", entry.strip()):
                    aliases.append(match[1] or symbol)
    require(any(b in ("pub mod Semantics", "mod Semantics") for b in bridge),
            f"{BRIDGE} must declare the independent Semantics module")
    require(any(b.startswith("from Rattle.rjaq.crate.needs use ") and target + "-goal" in
                b.split(" use ")[1].replace(",", " ").split() for b in bridge),
            f"{target} must import its generated obligation")
    # The loop uses the independent serial equation through trace-complete
    # and serial-observed. check_stream verifies those links below.
    require(len(aliases) == 1 and ((key == "rjaq.stream" and aliases[0] == "serialTrace")
            or re.search(r"(?<![\w-])" + re.escape(aliases[0]) + r"(?![\w-])", proof.split(" = ", 1)[1])),
            f"{target} must use the imported model {symbol}")
    require(name != "eval_leaf" or key in LEAVES, "cannot relabel the two leaf proofs")
    if key in LEAVES:
        check_leaf(key, binding, declarations, item, matches[0], reference[1], proof, examples)
    examples = diagnostic_examples(key, examples, previous)
    if key in COMPOSITIONS:
        check_composition(key, binding, declarations, item, matches[0], reference[1], proof, examples, bridge)
    if key == "jq.map":
        reference += check_map(binding, declarations, item, matches[0], reference[1],
                               proof, examples, bridge, model, blocks(data[SPECS]))
    if key == "jq.reduce":
        reference += check_reduce(binding, declarations, item, matches[0], reference[1], proof, examples, bridge, model,
                                  legacy=previous and full, previous=previous)
    if key == "jq.recursion":
        reference += check_recursion(binding, declarations, item, matches[0], reference[1],
                                     proof, examples, bridge, model, blocks(data[SPECS]), previous=previous)
    if key == "jq.catch":
        check_catch(binding, declarations, item, matches[0], reference[1], proof, examples,
                    bridge, model, native, sources, previous=previous)
    if key == "jq.update":
        reference += check_update(binding, declarations, item, matches[0], proof, examples,
                                  bridge, model, blocks(data[SPECS]), pathless=previous and full, previous=previous)
    if key == "rjaq.stream":
        reference += check_stream(binding, declarations, item, matches[0], reference[1],
                                  proof, examples, bridge, blocks(data[SPECS]), native)
    if key == "rjaq.planner":
        reference += check_planner(binding, declarations, item, matches[0], reference[1], proof, examples,
                                   bridge, model, sources, data[REPLAY])
    return matches[0], reference, item.calls


@dataclass
class Rule:
    reference: str
    binding: dict | None = None
    full: bool = False
    evidence: tuple = ()
    examples: tuple = ()


def inventory(data, sources, *, previous=False):
    doc = json.loads(data[RULES], object_pairs_hook=unique)
    require(isinstance(doc, dict) and set(doc) == {"schema", "source", "rules"}
            and type(doc["schema"]) is int and doc["schema"] == 1 and doc["source"] == SOURCE
            and isinstance(doc["rules"], list), f"invalid schema or source in {RULES}")
    rules = {}
    for row in doc["rules"]:
        require(isinstance(row, dict) and set(row) - {"id", "reference"} in (set(), {"proof"}, {"partial"}),
                f"unexpected semantic rule fields: {row!r}")
        key, ref = row["id"], row["reference"]
        require(re.fullmatch(r"(jq|rjaq)\.[a-z][a-z0-9._-]*", key) and key not in rules,
                f"duplicate or invalid rule ID {key!r}")
        require(isinstance(ref, str) and ref.strip(), f"{key} needs a source reference")
        rule = rules[key] = Rule(ref)
        if "proof" in row or "partial" in row:
            rule.full = "proof" in row
            rule.binding = row["proof" if rule.full else "partial"]
            require(isinstance(rule.binding, dict) and rule.binding.get("counterexample") == key,
                    f"{key} needs its own counterexample")
    require(REQUIRED <= rules.keys(), f"missing initial rules {sorted(REQUIRED - rules.keys())}")

    require(data.get(MUTATIONS, b"").strip(), f"missing {MUTATIONS}")
    examples = cases(data[REPLAY])
    require(examples and examples.keys() <= rules.keys(), "missing or unregistered semantic cases")
    declarations = {}
    rt.inventory_sources(sources, declarations=declarations)
    native = native_loss.inventory(sources)
    model, bridge = blocks(data[MODEL]), blocks(data[BRIDGE])
    require(not any("Rattle.rjaq" in line or "RattleGenerated" in line for line in model),
            "model must be independent of production definitions")
    targets = set()
    for key, rule in rules.items():
        rule.examples = tuple(examples.get(key, ()))
        if rule.binding is None:
            continue
        binding = rule.binding
        require(rule.examples, f"{key} missing CLI counterexample")
        if key == "jq.reduce":
            require(previous or not rule.full, "jq.reduce proves one callback, not the jq carry semantics")
        if key == "jq.update":
            require(previous or not rule.full, "jq.update proves an isolated slot, not deferred deletions")
        rule.evidence = proof_binding(key, binding, declarations, native, model, bridge, rule.examples, data, sources,
                                      previous=previous, full=rule.full)
        target = (binding["file"], binding["function"], binding["clause"])
        require(target not in targets, f"{key} reuses the same production postcondition")
        targets.add(target)
    if rules["rjaq.planner"].full:
        require(rules["rjaq.stream"].full, "rjaq.planner requires the checked serial loop")
    return rules


def count(rules):
    return sum(rule.full for rule in rules.values())


def compare(before, after):
    if before is None and after is None:
        return
    require(after is not None, f"removed {RULES}")
    previous = before or {}
    old_total = len(previous) or len(after)
    old_count, new_count = count(previous), count(after)
    old_share, new_share = old_count / old_total, new_count / len(after)
    change = (f"{old_count}/{old_total} -> {new_count}/{len(after)} "
              f"({old_share:.2%} -> {new_share:.2%}, {new_count - old_count:+d} rules, "
              f"{(new_share - old_share) * 100:+.2f} percentage points)")
    print("Semantic candidates: " + change, flush=True)
    if before is None:
        return change
    retained = old_count
    for key, old in before.items():
        require(key in after, f"removed semantic rule {key}")
        new = after[key]
        require(old.reference == new.reference, f"{key} changed source reference")
        if old.binding:
            narrowed = key in ("jq.update", "jq.reduce") and old.full and not new.full
            if narrowed:
                check_oracle(key, new.examples)
                retained -= 1
            require(new.binding == old.binding and (new.full or not old.full or narrowed),
                    f"{key} lost proof binding")
            require(new.evidence[:2] == old.evidence[:2], f"{key} changed clause or model")
            require(old.evidence[2] <= new.evidence[2] and retained_examples(key, old.examples, new.examples),
                    f"{key} lost regression evidence")
    require(new_count * len(before) >= retained * len(after), "semantic coverage decreased")
    return change


def read_checkout(root, paths):
    def read(name):
        path = root / name
        require(path.resolve() == path and path.is_file(), f"expected regular file {name}")
        return path.read_bytes()

    data = {name: read(name) for name in paths}
    sources = {path.relative_to(root).as_posix(): read(path.relative_to(root))
               for path in (root / "src").rglob("*.rt")}
    return data, sources


def checkout(root):
    return inventory(*read_checkout(root, INPUTS))


def verdict(binary):
    data = binary.read_bytes()
    require(data and data == binary.with_suffix(".verdict").read_bytes(), f"{binary} verdict mismatch")
    return data


def replay(root, program, rules, *, extra_tests=(), extra_cases=()):
    # setup.sh and bazel test build both proof-checked verdicts. --check-native
    # has already matched every inventory entry to this run's complete test log.
    require(program.absolute() == root / "bazel-bin/rjaq", "expected the built CLI")
    expected = verdict(program)
    harness = verdict(root / "bazel-bin/rjaq_test_harness")
    tests = (root / "bazel-bin/rjaq.tests.test-list").read_text().splitlines()
    passed = (root / "bazel-testlogs/rjaq_test/test.log").read_text().splitlines()
    required = [r.binding["test"] for r in rules.values() if r.binding]
    for name in [*required, *extra_tests]:
        test = "rjaq::" + name.removeprefix("rjaq::")
        require(sum(bool(re.fullmatch("[0-9a-f]{16} " + re.escape(test), line)) for line in tests) == 1
                and sum(line.split() == ["ok", test] for line in passed) == 1,
                f"missing or duplicate passed native test {test}")
    ids = [key for key, rule in rules.items() if rule.examples] + list(extra_cases)
    if ids:
        run = subprocess.run([sys.executable, root / REPLAY, program, *ids], check=True, stdout=subprocess.PIPE)
        require(run.stdout.decode().splitlines() == ["Semantic replay passed: " + ", ".join(ids)],
                "incomplete semantic replay")
    require(verdict(program) == expected, "CLI changed during semantic replay")
    return expected, harness


def main():
    import printed_rules

    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="check candidate declarations without Git")
    mode.add_argument("--json", action="store_true", help="list candidate rules and their scope")
    mode.add_argument("--core", type=Path, metavar="PROGRAM", help="final stage of ci.sh core or verify")
    args = parser.parse_args()
    try:
        rules, printed = printed_rules.checkout(ROOT)
        candidates = [k for k, r in rules.items() if r.full]
        partial = [k for k, r in rules.items() if r.binding and not r.full]
        if args.json:
            print(json.dumps(dict(source=SOURCE, rules=list(rules), candidates=candidates, partial=partial,
                                  printed_candidates=printed.index())))
            return
        label = "Semantic candidates"
        if args.core:
            cli, harness = replay(ROOT, args.core, rules, **printed.additional_replays())
            controls = subprocess.run([sys.executable, ROOT / MUTATIONS], check=True,
                                      text=True, stdout=subprocess.PIPE)
            rejected = controls.stdout.splitlines()
            # Partial bindings still promise their local postconditions.
            # Keep their compiling counterexamples out of the coverage numerator.
            bound = candidates + partial
            require(all(CONTROLS.get(rule) for rule in bound), "missing AnTT control specification")
            expected = [f"{rule}/{case}" for rule in bound for case in CONTROLS[rule]]
            expected.extend(LOCAL_CONTROLS)
            require(sorted(rejected) == sorted(expected),
                    "missing, duplicate or unexpected AnTT negative control")
            require(verdict(args.core) == cli and verdict(ROOT / "bazel-bin/rjaq_test_harness") == harness,
                    "executable changed during semantic controls")
            print("Rejected AnTT controls: " + ", ".join(rejected), file=sys.stderr)
            label = "Verified semantic rules"
        print(f"{label}: {len(candidates)}/{len(rules)} ({len(candidates) / len(rules):.2%}). "
              f"Partial evidence excluded: {len(partial)}.")
        print(printed.report(verified=bool(args.core)))
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError,
            RecursionError, subprocess.CalledProcessError) as error:
        sys.exit(f"Semantic coverage failed: {error}")


if __name__ == "__main__":
    main()
