"""Review printed obligations independently of the initial semantic inventory."""
import ast
from dataclasses import dataclass
from hashlib import sha256
import json

import contract_coverage as rt
import native_loss
import semantic_coverage as sc
from semantic_coverage import require

MANIFEST = "scripts/printed-rules.json"
CHECKER = "scripts/printed_rules.py"
PAGES = ("docs/semantics.md",)
INPUTS = (MANIFEST, CHECKER, *PAGES)

# Pin only the bibliographic source and the ordered (ID, meaning, issue)
# projection. Progress on an obligation cannot change that projection.
SOURCES = {
    "lemma": (9, "2971e2a30c40ff2bfe2aec9f543e1fee360d99c9a37ff7ed64064345cdd8e8bf"),
    "eval": (25, "28646ec0f14c7772b821d9377259544e77183fdd37185066378d0a92818bfbe1"),
    "law": (7, "1fc60f937225ec174ae8bc252cb7572b158467e9b0bfb0bd90b5880dcfa3429c"),
    "update": (14, "d7a14b7b4d0a561e6055cacb275aefef46f0102fe5d1199214c8ee2129938d28"),
}

# Only these correspondences have production checks. Derived filters,
# helpers and restricted first-error lowering cannot supply another row.
DIRECT = {
    "lemma.index": "computedIndex",
    "eval.identity": "jq.identity",
    "eval.comma": "jq.comma",
    "eval.pipe": "jq.pipe",
    "eval.bind": "bindAs",
}
BIND_TESTS = ("eval::binding_preserves_input_and_cancels_source",
              "eval::binding_product_can_resume_or_stop_at_a_fault")
BIND_CONTROL = "local.binding2/bound-as-input"
INDEX_TESTS = ("eval::paths::computed_indices_preserve_scope_and_cancel_later_keys",
               "eval::paths::computed_indices_forward_faults_and_jumps_in_order")
INDEX_CONTROL = "local.computed/key-as-input"


def source_digest(section):
    rows = [[row[k] for k in ("id", "meaning", "issue")] for row in section["rows"]]
    payload = json.dumps({**section, "rows": rows}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256(payload.encode()).hexdigest()


def parse(raw):
    doc = json.loads(raw, object_pairs_hook=sc.unique)
    require(isinstance(doc, dict) and set(doc) == {"schema", "sections"}
            and type(doc["schema"]) is int and doc["schema"] == 1
            and isinstance(doc["sections"], list) and all(isinstance(s, dict) for s in doc["sections"])
            and [s.get("id") for s in doc["sections"]] == list(SOURCES), f"invalid sections in {MANIFEST}")
    seen = set()
    for section in doc["sections"]:
        key = section["id"]
        size, digest = SOURCES[key]
        rows = section.get("rows")
        require(isinstance(rows, list) and len(rows) == size, f"{key} needs {size} printed rows")
        for row in rows:
            fields = {"id", "meaning", "issue", "status"}
            require(isinstance(row, dict) and fields <= row.keys(), f"invalid {key} row")
            name, state = row["id"], row["status"]
            require(isinstance(name, str) and name not in seen, f"duplicate or invalid printed ID {name!r}")
            seen.add(name)
            require(state in ("open", "partial", "direct"), f"invalid status for {name}")
            if state == "direct":
                fields.update(("proof", "premises", "signals"))
                require(name in DIRECT and row.get("proof") == DIRECT[name], f"unsupported binding for {name}")
            elif state == "partial":
                fields.add("limit")
            require(set(row) == fields and type(row["issue"]) is int
                    and all(isinstance(row[k], str) and row[k].strip() for k in fields - {"issue"}),
                    f"unexpected or incomplete evidence for {name}")
        require(source_digest(section) == digest, f"{key} changed source, order, meaning or issue")
    return doc["sections"]


def counts(sections):
    return {s["id"]: (sum(r["status"] == "direct" for r in s["rows"]), len(s["rows"])) for s in sections}


def summary(sections):
    lemma, evaluation, law, update = (f"{n}/{total}" for n, total in counts(sections).values())
    return (f"Candidates for direct correspondence cover {lemma} contexts in Lemma 3.2, "
            f"{evaluation} evaluation rules in Table 5, {law} properties in Table 6 and "
            f"{update} update rules in Table 7. The groups overlap.")


@dataclass
class Review:
    sections: list
    evidence: dict
    examples: tuple

    def additional_replays(self):
        extra = [self.evidence[k] for k in ("eval.bind", "lemma.index") if k in self.evidence]
        return dict(extra_tests=[t for item in extra for t in item["tests"]],
                    extra_cases=[item["replay"] for item in extra])

    def report(self, *, verified=False):
        label = "Verified printed correspondences" if verified else "Printed candidates"
        lines = [f"{label} for {s['name']}: {n}/{total}."
                 for s, (n, total) in zip(self.sections, counts(self.sections).values(), strict=True)]
        lines.append("These counts measure correspondence to the model. "
                     "See the separate jq CLI checks for compatibility.")
        return "\n".join(lines)

    def index(self):
        return {"counts": {key: dict(direct=n, total=total) for key, (n, total) in counts(self.sections).items()},
                "bindings": self.evidence}


def controls(raw, evidence):
    # Read IDs and destinations as data. Run the actual edits only in core.
    try:
        tree = ast.parse(raw)
    except SyntaxError as error:
        raise ValueError(f"invalid mutation source: {error}") from error

    def assignment(name):
        nodes = [n.value for n in tree.body if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
        require(len(nodes) == 1, f"expected one mutation {name}")
        return nodes[0]

    targets = assignment("TARGETS")
    require(isinstance(targets, ast.Dict), "expected literal mutation targets")
    paths = sc.unique((ast.literal_eval(k), ast.literal_eval(v)) for k, v in zip(targets.keys, targets.values))
    local = ast.literal_eval(assignment("LOCAL"))
    variants = assignment("MUTANTS")
    require(isinstance(variants, ast.List) and all(isinstance(t, ast.Tuple) and len(t.elts) == 4
                                                 for t in variants.elts), "expected literal mutation rows")
    labels = [(ast.literal_eval(t.elts[0]), ast.literal_eval(t.elts[1])) for t in variants.elts]
    for row, item in evidence.items():
        module = item["file"].removeprefix("src/").removesuffix(".rt").replace("/", "-")
        for control in item["controls"]:
            key, _, label = control.partition("/")
            namespace, _, kind = key.partition(".")
            require((kind in local) == (namespace == "local") and labels.count((kind, label)) == 1
                    and paths.get(kind) == (item["file"], module + "-" + item["function"],
                                            "returns-clause-" + item["clause"]),
                    f"{row} missing or misdirected control {control}")


def binding(declarations, native, model, bridge, examples, *, previous=False):
    # The printed binding row is independent of the 13 initial IDs. Inspect
    # the whole route, including the original input and the lexical frame.
    path = "src/eval.rt"
    header, body = declarations[path, "bind_step"]
    required = rt.tokens("""
        ensures scoped {
            ((v : _) → item ≡ Ok v → F-FnMut.post next.old (Ok ((context, input), v)) result next.new) ×
            ((s : _) → item ≡ Err s → F-FnMut.post next.old (Err s) result next.new)
        }
    """)
    require(header[-len(required):] == required and body == rt.tokens("""
        { match item {
            Ok(value) => next(Ok(((context, input), value))),
            Err(signal) => next(Err(signal)),
        } }
    """)[0], "eval.bind must preserve the exact packet and consumer result")
    sc.dispatch(declarations, path, "eval", """
        Expr::Bind(values, pat, body) => eval(values, input, env, &mut |v| {
            bind_step((pat, env, body.as_ref()), input, Ok(v), &mut |request: Result<_, Signal>| {
                let (((pattern, outer, filter), original), value) = request?;
                bind(pattern, value, outer, &mut |ctx| eval(filter, original, ctx, emit))
            })
        }),
    """)
    # Older snapshots predate the optional key environment used to
    # distinguish ordinary patterns from ?// alternatives. Current
    # candidates must retain both guards and the lexical variable route.
    product = "src/eval/product.rt"
    legacy = previous and declarations[path, "bind"][1] == rt.tokens(
        "{ bind_in(pat, v, env, env, body) }")[0]
    choices = "" if legacy else """
                Ok((((pattern, outer, filter), original), value))
                    if matches!(pattern, Pattern::Choices(..)) =>
                    forward(emit, &mut |out| {
                        bind(pattern, value, outer, &mut |ctx| eval(filter, original, ctx, out))
                    }),
    """
    parts = """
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
    """ if not previous or (product, "finish_binding") in declarations else ""
    sc.dispatch(declarations, product, "each", """
        Expr::Bind(values, pat, body) => each(values, input, env, &mut |item| {
            bind_step((pat, env, body.as_ref()), input, item, &mut |request| match request {
    """ + choices + parts + """
                Ok((((pattern, outer, filter), original), value)) =>
                    bind(pattern, value, outer, &mut |ctx| each(filter, original, ctx, emit)),
                Err(signal) => emit(Err(signal)),
            })
        }),
    """)
    sc.dispatch(declarations, path, "bind_in",
                "Pattern::Var(name) => body(&env.push(Binding::Variable(name, v))),", subject="pat")
    require((legacy or declarations[path, "bind"][1] == rt.tokens(
                "{ bind_in(pat, v, Some(env), env, body) }")[0])
            and declarations[path, "impl < 'a > Env < 'a >::push"][1] == rt.tokens(
                "{ Env { runtime: self.runtime, parent: Some(self), binding, } }")[0],
            "eval.bind must install one fresh frame in the outer environment")

    _, equation = sc.definition(model, "bindAs", r" : \{A : Type 0\} → Filter A → Filter A → Filter A")
    target = "eval-bind_step-returns-clause-scoped"
    _, proof = sc.definition(bridge, target, r" \{𝓁\} : " + target + r"-goal \{𝓁\}")
    require(equation == "bindAs f g env input = pipe (f env input) (λ x. g (x ∷ env) input)"
            and any(line.startswith("from Rattle.rjaq.crate.proofs.Semantics use ")
                    and "bindAs" in line.split(" use ")[1].replace(",", " ").split() for line in bridge)
            and any(line.startswith("from Rattle.rjaq.crate.needs use ")
                    and target + "-goal" in line.split(" use ")[1].replace(",", " ").split() for line in bridge)
            and "Run consume (bindAs (λ _ _. Request value signal it.args.item ∷ xs) "
                "(body it.args.context) env (input it.args.input)) it.args.next.old answer last" in proof
            and "route-pipe g.F-FnMut.post right it.args.item it.args.next.old it.args.next.new" in proof
            and "in read-route g.F-FnMut.post right it.args.item" in proof
            and "(observed (Result ((g.C.Value × g.T.Value) × g.T.Value) g.S.Value)" in proof
            and "(λ _. readSlot 0) (Packet g.F-FnMut.post)" in proof,
            "eval.bind needs the original input, independent equation and checked production obligation")
    require(any("run-bind : " in b and "Run post (bindAs source body env input) start answer last" in b
                and "run-bind = run-pipe (context, input) raised label send post "
                    "(λ v. body (v ∷ env) input) success failure transfer (source env input)" in b
                for b in bridge)
            and any("run-bind-eval : " in b and "run-pipe-prefix post failed broke (source env input)" in b
                    and "(run-bind context input env (λ _ _. observe (source env input)) body" in b
                    and "(failed : (h k : H) (e : A) → post h (fault e) (Ok tt) k → ⊥)" in b
                    and "(broke : (h k : H) (n : ℕ) → post h (jump n) (Ok tt) k → ⊥)" in b
                    for b in bridge), "eval.bind needs the continuing stream and the terminal prefix")
    statement, term = sc.witness(bridge, "bind-continues")
    require(statement.endswith("(emit 10 ∷ emit 1 ∷ fault 17 ∷ jump 31 ∷ emit 10 ∷ emit 2 ∷ [])")
            and "run-bind " in term, "eval.bind needs its fault and jump witness")
    for name, call, checks in [
        (BIND_TESTS[0], "eval", """
            assert_eq!(outputs, vec![10, 1, 10, 2, 1]);
            assert!(matches!(stopped, Err(Signal::Stop(37))));
            assert!(matches!(runtime.next_input(), Ok(Some(Value::Int(73)))));
        """),
        (BIND_TESTS[1], "each", """
            assert_eq!(output, vec![11, -1, 12]);
            assert_eq!(output, vec![11, -1]);
            assert!(matches!(flow, Err(Signal::Stop(37))));
        """),
    ]:
        test = native.get(tuple(("rjaq::" + name).rsplit("::", 1)))
        require(test and sc.calls(test.body, call) and set(native_loss.checks(rt.tokens(checks))) <= test.calls.keys(),
                f"eval.bind missing concrete native trace {name}")
    require({("(1,2) as $x | [.,$x]", b"10\n", b"[10,1]\n[10,2]\n"),
             ('((1,error("E"),2) as $x | . + $x) + 0', b"10\n", b"11\n", "-c", 5, b'jq: error (at <stdin>:1): E\n'),
             ("label $o | (1,break $o,2) as $x | . + $x", b"10\n", b"11\n"),
             ('first((1, error("late")) as $x | . + $x)', b"10\n", b"11\n")} <= set(examples),
            "eval.bind needs CLI input, fault, jump and cancellation regressions")
    require(BIND_CONTROL in sc.LOCAL_CONTROLS, "eval.bind missing bound-as-input control")
    return dict(file=path, function="bind_step", clause="scoped", model="bindAs", tests=list(BIND_TESTS),
                replay="eval.bind", cases=len(examples), controls=[BIND_CONTROL])


def computed_index(declarations, native, model, bridge, examples, *, previous=False):
    path = "src/eval/paths.rt"
    header, body = declarations[path, "index_step"]
    contract = rt.tokens("""
        ensures indexed {
            ((k : _) → item ≡ Ok k → F-FnMut.post next.old (Ok (input, k)) result next.new) ×
            ((s : _) → item ≡ Err s → F-FnMut.post next.old (Err s) result next.new)
        }
    """)
    require(header[-len(contract):] == contract and body == rt.tokens("{ pipe_step(input, item, next) }")[0]
            and declarations[path, "computed"][1] == rt.tokens("""
                { product::each(key, input, env, &mut |item| {
                    index_step(input, key_result(item)?, &mut |request| next(request))
                }) }
            """)[0], "lemma.index needs a single key traversal on the original input")

    # Check the first branch of each live arm. The remaining path walker
    # handles ranges, optional access, other bases and longer paths.
    guard = """
        if matches!(base.as_ref(), Expr::Id)
            && let [Step { lookup: Lookup::Index(key), range: false, optional: false }] = steps.as_slice()
    """
    for module, function, condition, branch in [
        ("src/eval.rt", "eval", "", """
            { return paths::computed(key, input, env, &mut |request| {
                let (original, index) = request?;
                paths::select(original, index, false, emit)
            }); }
        """),
        ("src/eval/product.rt", "each", "if steps.iter().any(|s| matches!(s.lookup, Lookup::Index(_)))", """
            { return paths::computed(key, input, env, &mut |request| match request {
                Ok((original, index)) => forward(emit, &mut |out| paths::select(original, index, false, out)),
                Err(signal) => emit(Err(signal)),
            }); }
        """),
    ]:
        tail = sc.dispatch(declarations, module, function, f"Expr::Path(base, steps) {condition} =>")
        prefix = tuple(rt.tokens(guard + branch))
        require(tail and tail[0][0] == "{" and tail[0][1:1 + len(prefix)] == prefix,
                f"lemma.index needs the identity-base index in {function}")
        if function == "each":
            fallback = tuple(rt.tokens("_ => forward(emit, &mut |out| eval(expr, input, env, out)),"))
            require(tail[1:] == fallback and "Var" not in declarations[module, function][1][3][1:-1],
                    "lemma.index needs product variable keys to reach eval")

    # eval.bind checks frame installation. A variable key takes the ordinary
    # lookup through the fallback of product::each.
    variable = sc.dispatch(declarations, "src/eval.rt", "eval", "Expr::Var(name) => match env.variable(name)")
    hit = tuple(rt.tokens("Some(v) => emit(v),"))
    lookup = tuple(rt.tokens("""
        let mut scope = Some(self);
        let mut imports = None;
        let found = local_lookup(name, &mut |()| next_variable(&mut scope, name, &mut imports));
        if found.is_some() { return found; }
    """))
    require(variable[0][1:1 + len(hit)] == hit
            and declarations["src/eval.rt", "impl < 'a > Env < 'a >::variable"][1][1:1 + len(lookup)] == lookup,
            "lemma.index needs the bound key from the nearest frame")

    _, equation = sc.definition(model, "computedIndex",
                                r" : \{A : Type 0\} → \(A → A → Stream A\) → Filter A → Filter A")
    target = "eval-paths-index_step-returns-clause-indexed"
    _, proof = sc.definition(bridge, target, r" \{𝓁\} : " + target + r"-goal \{𝓁\}")
    require(equation == "computedIndex access keys env input = pipe (keys env input) (access input)"
            and any("pub index-extract : " in b and "bindAs keys (computedIndex access (readSlot 0))" in b
                    and "pub index-context : " in b and "under (key ∷ env) selected ≡ after env selected" in b
                    and "pipe-assoc (keys env input) (access input)" in b for b in model)
            and any("index-runs : " in b and "index-extract access keys env input" in b
                    and "run-index : " in b and "run-pipe input raised label send post (access input)" in b
                    for b in bridge)
            and any("index-agrees : " in b and "run-unique (computedIndex access keys env input)" in b
                    and "r ≡ s × u ≡ v" in b for b in bridge)
            and "Run post (bindAs (λ _ _. Request value signal it.args.item ∷ xs) "
                "(computedIndex access (readSlot 0)) env (base it.args.input))" in proof
            and "route-pipe g.F-FnMut.post it.args.input it.args.item" in proof
            and "in read-route g.F-FnMut.post it.args.input it.args.item" in proof
            and "(observed (Result (g.T.Value × g.T.Value) g.S.Value)" in proof
            and "(index-runs access (λ _ _. Request value signal it.args.item ∷ xs)" in proof,
            "lemma.index needs the fresh binding law, ordered dispatch and exact callback")
    for name, output, step in [
        ("index-ordered", "emit jsonNull ∷ fault (string 17) ∷ jump 31 ∷ emit (number 20)", "index-extract "),
        ("index-scope", "(readSlot 1)) (number 7 ∷ [])", "index-outer "),
        ("index-prefix", "(Err (fault (string 17)))", "run-index "),
    ]:
        statement, term = sc.witness(bridge, name)
        require(output in statement and step in term, f"lemma.index needs {name}")

    for name, call, checks in [
        (INDEX_TESTS[0], "eval", """
            assert_eq!(results, vec![17, 27]);
            assert!(matches!(stopped, Err(Signal::Stop(37))));
            assert!(matches!(runtime.next_input(), Ok(Some(Value::Int(73)))));
        """),
        (INDEX_TESTS[1], "each", """
            assert_eq!(events, vec![10, 0, -17, 31, -5, 20]);
            assert!(matches!(flow, Err(Signal::Stop(37))));
            assert_eq!(Some(events.as_slice()), expected.get(..stop));
        """),
    ]:
        test = native.get(tuple(("rjaq::" + name).rsplit("::", 1)))
        require(test and sc.calls(test.body, call) and set(native_loss.checks(rt.tokens(checks))) <= test.calls.keys(),
                f"lemma.index missing concrete native trace {name}")
    data = b"[10,20]\n"
    require({("7 as $x | .[(0,1)] | . + $x", data, b"17\n27\n"),
             ("7 as $x | (0,1) as $i | .[$i] | . + $x", data, b"17\n27\n"),
             ("7 as $x | (0,1) as $x | .[$x] | . + $x", data, b"10\n21\n"),
             ("[(0,1)]", data, b"[0,1]\n"), ("(0,1) as $x | [$x]", data, b"[0]\n[1]\n"),
             ('.[(0,error("K"),1)]', data, b"10\n", "-c", 5, b'jq: error (at <stdin>:1): K\n'),
             ('(0,error("K"),1) as $i | .[$i]', data, b"10\n", "-c", 5, b'jq: error (at <stdin>:1): K\n')} <= set(examples),
            "lemma.index needs both spellings, capture, failure and collection boundaries")
    require(INDEX_CONTROL in sc.LOCAL_CONTROLS, "lemma.index missing key-as-input control")
    return dict(file=path, function="index_step", clause="indexed", model="computedIndex", tests=list(INDEX_TESTS),
                replay="lemma.index", cases=len(examples), controls=[INDEX_CONTROL])


def review(data, sources, rules, *, previous=False):
    sections = parse(data[MANIFEST])
    for page in PAGES:
        lines = data[page].decode().splitlines()
        prefix = "Candidates for direct correspondence"
        require([line for line in lines if line.startswith(prefix)] == [summary(sections)],
                f"stale printed counts in {page}")
    direct = {r["id"]: r for s in sections for r in s["rows"] if r["status"] == "direct"}
    # The original register predates the first Lemma 3.2 proof. Require
    # the new row on every current tree and retain old evidence by ID.
    expected = set(DIRECT)
    declarations = {}
    rt.inventory_sources(sources, declarations=declarations)
    if previous and ("src/eval/paths.rt", "index_step") not in declarations and b"computedIndex" not in data[sc.MODEL]:
        expected.remove("lemma.index")
    require(direct.keys() == expected, "missing reviewed printed correspondence")
    extra = sc.cases(data[sc.REPLAY], "PRINTED_CASES")
    separate = {"eval.bind": binding, "lemma.index": computed_index}
    require(set(extra) == separate.keys() & expected, "missing or unregistered printed replays")
    native = native_loss.inventory(sources)
    model, bridge = sc.blocks(data[sc.MODEL]), sc.blocks(data[sc.BRIDGE])
    evidence = {}
    for key, row in direct.items():
        if key in separate:
            examples = sc.diagnostic_examples(key, extra[key], previous)
            item = separate[key](declarations, native, model, bridge, examples, previous=previous)
        else:
            # The initial checker has already validated the precise equation,
            # live arm, generated proof and concrete witnesses for these IDs.
            reference = row["proof"]
            rule = rules.get(reference)
            require(rule and rule.full and rule.binding and rule.evidence and rule.examples and sc.CONTROLS[reference],
                    f"{key} requires a complete {reference} correspondence")
            b = rule.binding
            item = dict(file=b["file"], function=b["function"], clause=b["clause"], model=b["model"]["name"],
                        tests=[b["test"]], replay=reference, cases=len(rule.examples),
                        controls=[f"{reference}/{label}" for label in sc.CONTROLS[reference]])
        evidence[key] = dict(**item, premises=row["premises"], signals=row["signals"])
    controls(data[sc.MUTATIONS], evidence)
    return Review(sections, evidence, tuple((key, case) for key, cases in extra.items() for case in cases))


def checkout(root):
    data, sources = sc.read_checkout(root, sc.INPUTS + INPUTS)
    rules = sc.inventory(data, sources)
    return rules, review(data, sources, rules)


def compare(before, after):
    if after is None:
        require(before is None, f"removed {MANIFEST}")
        return []
    previous = {}
    if before:
        for old_section, section in zip(before.sections, after.sections, strict=True):
            require(source_digest(old_section) == source_digest(section), "changed printed source or row identity")
            for old, new in zip(old_section["rows"], section["rows"], strict=True):
                name = old["id"]
                if old["status"] == "direct":
                    require(old == new, f"{name} lost its reviewed premises or binding")
                    prior, current = before.evidence[name], after.evidence[name]
                    require(all(current[k] == v for k, v in prior.items() if k not in ("cases", "tests", "controls"))
                            and set(prior["tests"]) <= set(current["tests"])
                            and set(prior["controls"]) <= set(current["controls"]),
                            f"{name} changed production evidence")
                if old["status"] == "partial":
                    require(new["status"] != "open", f"{name} lost partial evidence")
        for key in {k for k, _ in before.examples}:
            require(sc.retained_examples(key, [v for k, v in before.examples if k == key],
                                         [v for k, v in after.examples if k == key]),
                    "printed correspondence lost CLI evidence")
        previous = counts(before.sections)
    changes = []
    for s, (n, total) in zip(after.sections, counts(after.sections).values(), strict=True):
        key = s["id"]
        old, size = previous.get(key, (0, total))
        require(n >= old and total == size, f"{key} reduced printed coverage")
        base = f"{old}/{size}" if before else "untracked"
        changes.append(f"Printed candidates for {s['name']}: {base} -> {n}/{total}.")
    return changes
