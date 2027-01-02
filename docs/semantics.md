# Checking jq semantics with AnTT

English | [简体中文](semantics.zh-CN.md)

What should `empty, .` produce for the input `null`? The first filter emits nothing.
The second emits the original value once. A single null result and no results are observably different.

```sh
printf 'null\n' | rjaq -c '[empty, .]'
# [null]
```

## Scope and sources

[Workstream #812](https://github.com/Constantine3/rjaq/issues/812) checks rjaq against
[Michael Färber’s specification](https://arxiv.org/pdf/2403.20132v2).
It describes a subset of jq. Sections 3 and 4 lower filters and define evaluation,
section 5 covers updates, and section 6 distinguishes the small executable reference
ujq from the optimized jaq interpreter. We use
[the corresponding source](https://github.com/01mf02/jq-lang-spec/tree/3fb46fd9803f924efae5fb1c37a1853edb2cc861)
and [the earlier formalization](https://arxiv.org/pdf/2302.10576v1) to locate derived rules.
The AnTT proofs here concern rjaq. No verification of the complete jq or jaq implementation follows.

We start after parsing and name resolution. The reference observes an input, a lexical environment
and an ordered stream of successes, errors or control transfers. A terminal consumer can stop early.
The rjaq CLI exposes the prefix before its first unhandled failure. Keep that boundary separate from
intermediate streams. Extended binary values, module loading, text formatting, external I/O
and operating system scheduling are outside these language rules.

## Checking the target

[100% jq feature and syntax compatibility](compatibility.md#jq-compatibility-policy)
takes priority over a model. Begin with the same program, options and input on
official jq and rjaq. Record syntax rejection, output order, reads, diagnostics,
control flow, exit status and file effects. Only then state the law. Keep a proof
whose assumptions hold in a restricted domain and name its limits. When jq
contradicts a law, preserve the witness and investigate [upstream bugs](compatibility.md#upstream-bugs).
Resolve the discrepancy before choosing a proof target. A negative control
must distinguish a violation of the intended law.

The 12/13 count describes bindings to the current model. On
[`43548f8`](https://github.com/Constantine3/rjaq/commit/43548f8156a33e3f6aeb2f5c0246f36a741450a5),
we ran the 133 rule and 30 printed-rule [examples](../tests/semantic_replay.py)
as common CLI queries with their input bytes and flags. Of these, 111 matched
on all three channels, 24 differed only on stderr and 28 differed on stdout
or exit status. A caught diagnostic can become output data. This comparison
uses stdin, without the separate rjaq dispatch checks for files, plans or workers.
In 27 of the 28 cases rjaq matched jaq on both stdout and exit status.
The [remaining observation](../tests/jq/audit.json), `jq.catch/16`, caught a parse
error whose text differed across all three interpreters.

| Area | Different stdout or status | What the [jq observations](../tests/jq/cases.jsonl) require us to revisit |
| --- | --- | --- |
| `jq.reduce` | 12/18 | `reduce (1,2) as $x (0; .+$x, .-$x)` on `null` gives only `-3` in jq. The branching model emits `3,-1,1,-3`. |
| `jq.update` | 8/15 | jq [collects deletions](https://github.com/jqlang/jq/blob/34f7186b86743a083a589741b6cea95293524108/src/builtin.jq#L15-L33). Sequential deletion can visit a different slot. |
| `jq.catch` | 4/20 | Check a jump across `try`, a read in a product and two caught messages. |
| `jq.comma` and `jq.pipe` | 2/9 and 2/11 | The four witnesses cross an input boundary after an error. Compare the outer record loop before revising the single-input laws. |
| Other groups | 0/90 | This includes the 24 computed-index and 6 binding examples. Matching this sample cannot establish the general laws. |

The [additional checks](../tests/jq_compatibility.py) separate selector and
product probes, pending proof tasks and the outer record loop.

- [#819](https://github.com/Constantine3/rjaq/issues/819) uses [jq's definition](https://github.com/jqlang/jq/blob/34f7186b86743a083a589741b6cea95293524108/src/builtin.jq#L4).
  With `-nc` and records `1`, `2`, `3`, `(select(error("E"),true) + (input|empty)), input`
  and the conditional expansion both print `2` in jq. rjaq prints `2` and `3`.
  Preserve the builtin read and fix the expansion. Check malformed reads and halts too.
- [#849](https://github.com/Constantine3/rjaq/issues/849) needs an order premise.
  jq gives `[11,12,21,22]` for `[(1,2)+(10,20)]` and `[11,21,12,22]` for
  `[(1,2) as $x | $x+(10,20)]`. Treat unrestricted left extraction as refuted.
  Test the right operand, effects and early stops before proposing a replacement.

The 28 `probe.effect/` cases distinguish **whether a read is attempted** from
**how its failure propagates**. With `-nc` and records `1`, `2`, `3`,
`(input - input),input` prints `1,3` in jq and `-1,3` in rjaq. Even
`(select(true,true) + (input|empty)),input` and its expansion agree with each
other while both print `3` in rjaq and `2` in jq. Review the
[binary operands](../src/eval/product.rt) before changing the predicate.

On an unfinished `{` with `-nc`, jq skips the read in `(input + empty),42`
and prints `42` with status 0. It reads and fails with status 5 for
`(empty + input),42`. Main does the reverse. With `-ce` and bytes `{}\n{`,
the outer loop can reach the malformed input too. Both tools now exit 5
in both cases but disagree on the output prefix. Keep the local failure
contracts for attempted reads. Check objects and indices separately.
For `({a:input,b:empty}),42` on the latter input and `empty[input],42`
with `-nce` on `[1,]`, both tools exit 5 without output.
The [existing rjaq tests](../tests/flags.py) describe the current behavior.
Revise conflicting expectations with the implementation and retain the file checks.

In 63 examples from 14 other proof tasks, 41 matched, 6 differed only on
stderr and 16 differed on stdout or status. All 16 agreed with jaq on those
two channels. The [queue rows](../tests/jq/audit.json) use
`probe.issue/NUMBER/CASE`. In particular, three proposed rejection tests
would reject jq itself.

- [#839](https://github.com/Constantine3/rjaq/issues/839) cannot require children
  to be updated first in general. On `[1]`, `.. |= {a: .}` yields
  `{"a":[{"a":1}]}` in rjaq. jq reports a path error and exits 5.
- [#855](https://github.com/Constantine3/rjaq/issues/855) must allow jq to take
  only the first updater result. On `0`, `. |= (17,23)` yields just `17` in jq.
  Repeated targets still matter. Both tools give `2` for `(.,.) |= .+1`.
- [#857](https://github.com/Constantine3/rjaq/issues/857) must keep the paths
  selected by `//`. On `{"a":false,"b":true,"c":0}`, `((.a,.b)//.c) |= 1`
  changes only `b` in jq. rjaq also changes `a`.

For each of the four comma and pipe counterexamples above, running each
record alone matched jq on stdout and status. With both records,
[`serial_records`](../src/main.rt) exits on the first application error.
The [jq input loop](https://github.com/jqlang/jq/blob/34f7186b86743a083a589741b6cea95293524108/src/main.c#L675-L730)
can process the next value. Run `.n` with `-c` on `{"n":1}`, `42`, `{"n":3}`
on separate lines. Both diagnose the middle value. Only jq emits `3` and
exits 0. The 28 `probe.record/` checks include the eight isolated inputs
and distinguish evaluation errors, invalid JSON, explicit halts and `-e`.
Recheck the serial policy before using it to validate worker behavior.

## Choosing evidence

| Source | How to use it |
| --- | --- |
| [Formal specification](https://arxiv.org/pdf/2403.20132v2) and [first draft](https://arxiv.org/pdf/2403.20132v1) | Use the revised definitions for the inventory. Compare older lowering and update rules when tracking a change. Count each obligation once. |
| [Earlier denotational semantics](https://arxiv.org/pdf/2302.10576v1) | Check capture avoidance in Table 2, filter equations in Table 3, binding elimination in Lemma 3.2 and the earlier update model in Table 4. Recheck every assumption against the revised semantics. |
| [ujq](https://github.com/01mf02/jq-lang-spec/tree/3fb46fd9803f924efae5fb1c37a1853edb2cc861/ujq) | Trace lowering, evaluation and library definitions on the supported subset. Its front end shares jaq’s parser. Agreement cannot independently validate parsing. |
| [jaq manual](https://gedenkt.at/jaq/manual/), [implementation and tests](https://github.com/01mf02/jaq/tree/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc/jaq-core) | Check the optimized interpreter’s documented differences, operation order, folds and paths. Keep the [upstream replay](../tests/upstream/README.md) tied to its pinned source. |
| [jq manual](https://jqlang.org/manual/v1.8/) and [test corpus](https://github.com/jqlang/jq/blob/34f7186b86743a083a589741b6cea95293524108/tests/jq.test) | Compare compatibility against the C implementation. Use the [pinned binaries](../scripts/test-stable.sh) for executable checks. Record disagreements explicitly. |

For example, on `[10,20]`, `7 as $x | .[(0,1)] | . + $x` yields `17,27`.
The expansion `7 as $x | (0,1) as $i | .[$i] | . + $x` preserves both results.
Reusing `$x` for the index captures the outer reference and yields `10,21`.
rjaq, jaq and jq exhibited this difference. The [index proof](#extracting-a-computed-index)
explains the freshness requirement and the limits of the transformation.

## Printed rules and laws

Candidates for direct correspondence cover 1/9 contexts in Lemma 3.2, 4/25 evaluation rules in Table 5, 0/7 properties in Table 6 and 0/14 update rules in Table 7. The groups overlap.

The [source register](../scripts/printed-rules.json) follows the nine contexts in
[Lemma 3.2](https://arxiv.org/pdf/2302.10576v1#page=6), each evaluation row of
[Table 5](https://arxiv.org/pdf/2403.20132v2#page=11), and the update properties
and rules in [Tables 6 and 7](https://arxiv.org/pdf/2403.20132v2#page=17).
Continue onto pages 12 and 18 for the last rows of Tables 5 and 7. A group of
operators on one line counts once. The last update row covers all other targets.
The [checker](../scripts/printed_rules.py) pins each source and the ordered
triples of stable ID, meaning and issue. A proof change keeps that projection intact.

The four Table 5 candidates are identity, comma, pipe and single-variable binding.
The latter three assume finite, faithful child visits. A product can continue
past a fault or jump. Truncating the observed stream at the first such event
requires a consumer that rejects it. The first-error lowering of `try` leaves
the per-error rule open. A fresh name alone also cannot justify extracting an
optional operand. On `0`, `(1,error("x"),2)?` and `(1,error("x"),2) as $x | $x?`
both print `1` but exit 0 and 5 respectively.

Run `python3 scripts/semantic_coverage.py --json` to inspect the candidate
counts and evidence. `checks` compares Git trees for the base, each independently
merged queue member and the test merge, or the first parent and main.
Only `core` verifies the correspondences after checking the AnTT verdicts,
native traces, CLI examples and compiling negative controls. Partial rows
record the remaining gap. Open rows, derived filters and isolated helper proofs
add no credit. The initial inventory and function contracts remain separate.

## Fixed rule inventory

The [inventory](../scripts/semantic-rules.json) counts 10 language rules and 3 implementation
refinements. A refinement compares an execution strategy with the specified evaluation on
its stated domain. The paper makes no claims about rjaq’s scheduler.

| Rule | Observable obligation | Work |
| --- | --- | --- |
| `jq.identity` | Emit the original input exactly once. | [#815](https://github.com/Constantine3/rjaq/issues/815) |
| `jq.empty` | Emit nothing, including on null input. | [#816](https://github.com/Constantine3/rjaq/issues/816) |
| `jq.comma` | Concatenate left then right on the same input. | [#817](https://github.com/Constantine3/rjaq/issues/817) |
| `jq.pipe` | Feed only successes to the next filter and flatten in order. | [#818](https://github.com/Constantine3/rjaq/issues/818) |
| `jq.select` | Keep the input for each truthy outcome of the predicate. | [#819](https://github.com/Constantine3/rjaq/issues/819) |
| `jq.map` | Iterate, apply the filter and collect the result stream. | [#820](https://github.com/Constantine3/rjaq/issues/820) |
| `jq.reduce` | Check binding order and accumulator changes. The current branching model differs from jq. | [#821](https://github.com/Constantine3/rjaq/issues/821) |
| `jq.update` | Distinguish path-based and pathless updates, deletion and overlap. | [#825](https://github.com/Constantine3/rjaq/issues/825) |
| `jq.recursion` | Preserve lexical bindings under a stated termination or finite-prefix condition. | [#826](https://github.com/Constantine3/rjaq/issues/826) |
| `jq.catch` | Preserve the successful prefix and distinguish evaluation errors from control transfers. | [#827](https://github.com/Constantine3/rjaq/issues/827) |
| `rjaq.stream` | Track reads and applications. The current first-failure policy differs from jq. | [#822](https://github.com/Constantine3/rjaq/issues/822) |
| `rjaq.planner` | Prove eligibility and equivalence of the selected fast path. | [#823](https://github.com/Constantine3/rjaq/issues/823) |
| `rjaq.parallel` | Preserve ordered commits and resume exactly once after fallback. | [#824](https://github.com/Constantine3/rjaq/issues/824) |

The [reference definitions](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/ujq/defs.jq)
derive `empty`, `select` and `map`. rjaq has direct evaluator cases and optimized calls.
An implementation of an update can visit values in a different order from a path collector.
A proof for ordinary evaluation gives no credit for updates, a planner shortcut or a worker.

## Static scope before input

[Section 3.4 and Appendix B](https://arxiv.org/pdf/2403.20132v2) describe
[free symbols](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/wf.md).
After module-free resolution, [`check`](../src/validate.rt) starts with the supplied variables.
The [CLI](../src/cli.rt) supplies `$ARGS`, `$ENV` and names from `--arg`, `--argjson`,
`--rawfile` and `--slurpfile`. For filters the initial context includes the signatures
accepted by [`eval::accepts`](../src/eval/calls.rt), including [value, math and external format
filters](../src/builtins.rt). We take the registry response as given.

[`Closed`](../specs/Lib.antt) checks variables and label targets in distinct namespaces.
For identity, empty, literals, variables, breaks, labels, single-variable bindings, comma and
pipe, `check` and `visit` succeed exactly when no symbol is free. In `f as $x | g`,
`f` sees the old context and `g` sees the extension. Every successful `visit` restores
the entire entry stack, including order and duplicates. An early error need not restore it.

Separate [proofs](../proofs/Lib.antt) cover local filters. Each definition sees its own
signature and parameters. Only the signatures reach the continuation. `check_call` compares
both name and argument count and consults the registry on a miss. For a local match,
`visit` checks arguments in the caller's context when they belong to the fragment above.
These obligations exclude module loading, destructuring semantics, runtime lookup and recursion.

On `null`, `1 as $x | label $x | $x, break $x, 3` emits `1` and
`def f(g): g; def f: 42; f(f)` emits `42`. The [CLI tests](../tests/flags.py) keep stdin open
without sending bytes. `1 as $x | break $x` and `def f: .; f(1)` exit 3 with empty stdout.
Accepting a variable as a label or ignoring arity compiles but violates `same_symbol`'s
`symbol` obligation. [#836](https://github.com/Constantine3/rjaq/issues/836) adds 17 clauses
on 10 functions, including 5 new helpers. It adds no rule credit.

## First production proofs

The production proofs cover `.`, `empty`, ordered concatenation, pipes, `map` on finite arrays,
branching replay of finite `reduce`, updates at fixed nonnegative array indices,
terminating nullary self-calls in tail position and ordinary `try … catch`.
The execution proofs cover serial evaluation on finite JSON input, single-field projection
with a constant default and ordered worker publication with serial fallback.

Proof coverage of the model is 12/13 (92.31%). The [AnTT model](../proofs/Semantics.antt) defines finite JSON trees
with abstract numbers and strings, ordered fields, a stack of bindings and ordered results. It assumes unique keys.
The two leaf rules work for any payload. This includes a borrowed value with nested data.
No proof of parsing, numeric precision or the semantics of rjaq’s binary extensions follows.

In the [evaluator](../src/eval.rt), the first arm sends already resolved `Expr::Id` and `Expr::Empty`
to `eval_leaf`. The [proofs](../proofs/Lib.antt) interpret the reference stream with `Delivers`.
For `.`, a singleton success corresponds to one consumer transition on the entire original input,
including its return signal and final state. For `empty`, the empty stream corresponds to success
and unchanged consumer state. Both rules ignore the lexical environment.
The proof boundary is the leaf function. Native tests count actual calls, check input identity
and exercise the outer dispatch. External effects hidden from the consumer contract remain outside the proof.

Some related operations differ across interpreters. For example, on a null input
`(1,2) + (10,20)` produced `11,21,12,22` in both rjaq and jaq. The order in jq was `11,12,21,22`.
For `[1,2] | .[] |= (.,.)`, rjaq and jaq produced `[1,1,2,2]` and jq produced `[1,2]`.
These observations cannot certify the corresponding rules.

## Combining finite streams

For a fixed input and lexical environment, let each operand denote a finite stream of values,
errors and jumps. Table 5 gives `f, g` the stream for `f` followed by the stream for `g`,
both evaluated on the original input. Either stream can be empty. On input `2`,
`. + 1, . + 2` emits `3` then `4`. With `(., error("left")), 99` the CLI emits `2`
and reports the error before it reaches `99`.

`Run` relates a stream to a consumer's initial state, return signal and final state.
A consumer can continue after an intermediate fault or stop even on a value.
For a consumer that stops on faults and jumps, `run-observe` equates a run on the full stream
with one on the prefix through the first such signal. `record-prefix` gives the exact ordered
trace and signal for a recording consumer.

Both `eval` and [`product::each`](../src/eval/product.rt) call `eval_comma`.
To interpret the generated obligation we assume each recursive visit realizes its operand's
stream in the same environment. The proof composes those runs at the state left by the first visit. A stop there
preserves the signal and state and skips the second visit. Specializing each operand to a
single visit recovers the exact callback contract.

For `f | g`, replace each success of `f` with the entire stream of `g` on that value.
Forward errors and jumps in place. On input `2`, `(.+1, .+2) | (., . * 10)` emits
`3, 30, 4, 40` in that order. A stop within the first expansion suppresses the rest.

In the ordinary pipe arms, `pipe_step` forwards the actual value with the right filter or
passes on the signal. Its proof relates one dispatch and an arbitrary remaining stream to
the model, then recovers the exact request. `run-pipe` composes these steps by induction.
It assumes that the left stream follows the dispatch relation in order, the right filter realizes
each expansion and the consumer handles signals as specified. `product::each` passes both
values and signals to the callback. In `eval` only values reach it. The left call returns an
unhandled signal directly. `run-pipe-prefix` shows why truncating the left stream through that
signal preserves the observed run when the consumer stops on errors and jumps.

These proofs cover the composition steps. They assume the recursive calls satisfy their
stream interpretations. The surrounding match arms are checked by source inspection and
native regressions. The separate comma and pipe branches in [`machine::run`](../src/eval/machine.rt)
are outside these proofs, as are the `codepoints` shortcut, planner paths, nonterminating filters
and effects outside the consumer state.

## Looking up and binding one variable

For [#837](https://github.com/Constantine3/rjaq/issues/837), the
[Table 5 rules](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/semantics.md#L61-L72)
use a lexical binding. The [model](../proofs/Semantics.antt) numbers variable frames from the
newest. On `null`, `1 as $x | $x as $y | ((2 as $x | [$x,$y]),$x)` produces `[2,1]` and `1`.
The inner name shadows the outer one, while the sibling sees the original environment.

[`Env::variable`](../src/eval.rt) supplies variable frames to `local_lookup` in parent order.
Its `nearest` clause records each read through the first matching name or exhaustion.
[`nearest-index`](../proofs/Lib.antt) shows that the hit agrees with `lookup` at the resolved
slot for any unread suffix. This includes another binding of the same name.
`Expr::Var` in `eval` and the `atom` shortcut in [`product::each`](../src/eval/product.rt)
both use that lookup.

For `f as $x | g`, both `Expr::Bind` branches run the source in the outer scope.
The `scoped` clause of `bind_step` keeps the original input separate from the bound value
and passes producer signals through. On success, `bind_in` pushes one `Pattern::Var`
frame for the body. `run-bind` composes the steps into `bindAs` for finite streams.
For `eval`, `run-bind-eval` allows the source to return its first unhandled signal
directly. The prefix through that signal suffices when the consumer stops on faults and jumps.
On input `10`, `((1,error("E"),2) as $x | . + $x) + 0` takes the product path.
A continuing native consumer observes `11`, the fault and `12`. The CLI writes `11`
and exits with status `5`. A consumer stop skips the remaining events.

The proof assumes well-scoped names, a faithful frame reader and recursive calls that realize
their operand streams. [Source checks](../tests/semantic_coverage_checks.py) pin the adapters.
[CLI regressions](../tests/flags.py) and native tests check concrete payloads that can share
a model tag. Losing a hit or substituting the bound value for the original input must compile
and fail the corresponding clause. This adds two production contracts outside the initial
13 rules. Imports, host variables, patterns beyond a single name, filter arguments, recursive
execution, folds and updates remain separate.

## Extracting a computed index

For [#838](https://github.com/Constantine3/rjaq/issues/838), take an ordinary `.[f]` with one
computed key and the identity base. [Lemma 3.2](https://arxiv.org/pdf/2302.10576v1#page=6)
requires one outer traversal of the key stream, in order. The [revised lowering](https://arxiv.org/pdf/2403.20132v2#page=9)
saves the original input, runs the key there and uses a fresh variable in the position.
Here the saved input is also the value being indexed. We observe values, errors and
jumps, erasing paths. We assume the same access operator on both sides.

In the [model](../proofs/Semantics.antt), `computedIndex` applies that operator to the
original input and each successful key. In `f as $i | .[$i]`, reading slot zero gives
one key. The left identity of `pipe` removes this singleton traversal in `index-extract`.
Both forms run `f` once in the outer environment. To move a continuation under the
binding, `index-context` requires the same stream for every selected value in the
extended environment. In `index-outer`, each old slot shifts by one.

Both [eval](../src/eval.rt) and [product::each](../src/eval/product.rt) call
[`computed`](../src/eval/paths.rt). After `key_result` handles read failures,
`index_step` uses the checked pipe dispatch to pass the original input and key to
`select` or forward the signal without indexing. Its `indexed` proof recovers the
exact callback from the expansion. [`run-index` and `run-bind`](../proofs/Lib.antt)
assume faithful finite child visits, lexical lookup and access. A product consumer
can accept a fault or jump and continue. For ordinary binding, `run-bind-eval`
allows truncation only when the consumer rejects both. With a deterministic consumer,
`index-agrees` gives the same return signal and final state, including early stop.

On `[10,20]`, a missing offset yields `null`. Both `.[(0,true,1)]` and
`(0,true,1) as $i | .[$i]` emit `10` before the invalid key fails.
The [compiling mutation](../tests/semantic_mutations.py) replaces the input with its key.
It fails `indexed` and tries to index `0` with `0` in the example yielding `17,27`.
The [replays](../tests/semantic_replay.py) also bound the context. `[(0,1)]` emits
one array, while `(0,1) as $x | [$x]` emits two. An empty product partner suppresses
the error in `(.[(0,error("K"),1)] + empty),42` and the expansion with the binding
inside the left operand. Moving `+ empty` inside the binding exposes `"K"` first.

In the 2027-01-01 replay, rjaq, jaq and jq agreed on output and status for all
24 cases. With [ujq](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/ujq/IR.hs#L46-L59)
we prepended the single JSON input as a literal followed by a pipe and grouped the filter.
Every direct and expanded pair still agreed within ujq. On `[10,20]` the
[access operator](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/ujq/Val.hs#L92-L98)
returns `null` for index `-1`, where the other three return `20`. Its
[arithmetic lowering](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/ujq/IR.hs#L98-L102)
binds the left operand first, so the empty-partner pair reports `"K"` instead of
printing `42`. Its [driver](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/ujq/Main.hs#L22-L31)
prints errors on stdout and exits 1. rjaq sends these errors to stderr and exits 5.
The shared jaq parser limits this comparison to evaluation.

This adds one Lemma 3.2 context. One of the two new functions adds one postcondition.
The initial 13 rules and Tables 5–7 keep their counts. The claim excludes effectful
sources, optional access, ranges, longer paths, updates and planner shortcuts.

## Constructing values

[Local obligations #846](https://github.com/Constantine3/rjaq/issues/846) cover section 2.2, Table 5
and Appendix A. In the [evaluator](../src/eval.rt), `constructor` passes one opaque token to the
consumer and returns its signal. The [model](../proofs/Semantics.antt) gives `fresh` no input location.
With `-ce` on `13`, `empty` yields nothing and exits 4, `null` yields one null and exits 1,
and `[]`, `[empty]` and `{}` each yield one container and exit 0. The [path evaluator](../src/eval/paths.rt)
accepts `path(.)` with the empty path. It rejects `path([.][0])` even when the value equals the input.
Native and [CLI tests](../tests/flags.py) check path dispatch and actual payloads after model erasure.

For `[f]`, `array_collect` starts with an empty buffer. Each `array_push` appends a whole value.
Assume a finite ordered callback trace satisfying `Contributes`. Induction relates its exact result
to `gather`, including the first error or jump. The producer owns enumeration. For
`[(1,error("bad"),2)]` the CLI exits 5 without publishing an array. The derived `map(f)` has its own proof.

For `{("a","b"):(1,2)}`, `fieldProduct` orders the four outputs by key first, then value.
Given the outer key and inner value callbacks of [`product::each`](../src/eval/product.rt),
`field_pair` supplies the next pair or prefers a partnered key error. Tests cover enumeration,
early stop and the single-field shortcut. With `{("x",7):1}`, jq emits the first object then exits 5.
The JSON rule `obj1` rejects a non-string key. rjaq and jaq accept both keys.
The [storage code](../src/json.rt) uses `object_key` to route non-text keys to the map extension.
Given the correct match position or a miss, `write_slot` replaces the value in place or appends.
Thus `{z:1,a:2,z:3}` keeps the first position of `z` and its last value.
Lookup, map equality and serialization remain outside the proof.

Six additional [controls](../tests/semantic_mutations.py) omit a result, keep only the last value,
publish a partial array, reverse a pair, coerce a large integer key to text or keep a stale value.
Each must compile and fail its own obligation. They leave the 13-rule inventory unchanged.

## Unfolding a lexical self-call

For `jq.recursion` the [definition and call rules in Table 5](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/semantics.md#L80-L81)
use the bindings at the definition. The example decrements the input from `2` to `0`.

```sh
echo 2 | rjaq -c '1 as $x | def f: if . == 0 then $x else 2 as $x | . - 1 | f end; 3 as $x | f'
```

rjaq, jaq and jq print `1` and exit `0`. Keeping the previous call’s local would print `2`.
Reading the caller’s binding would print `3`.

The [model](../proofs/Semantics.antt) restricts `recursion` to a resolved nullary filter.
Rank `0` evaluates a finite terminal stream. At rank `n + 1` the body produces a finite,
possibly empty prefix of successes, then calls itself once at rank `n` in the same lexical environment.
The prefix precedes every result of that call. This assumes a decreasing rank for the given input.

[Definition lookup](../src/eval/calls.rt) searches a block from the end by name and arity.
`Captured` keeps its parent and the prefix through the selected definition, excluding later matches.
The [machine](../src/eval/machine.rt) checks nested definitions before a self-call.
`restart` selects the original body and replaces the entire local stack with the fresh arguments.
For no arguments the stack is empty. Induction on rank relates `FrameTrace` in both directions to
the independent stream equation. The [`recursion-closure` theorem](../proofs/Lib.antt) combines
lookup and unfolding under the original parent and the prefix through the selected declaration.
The proof assumes the prefix and terminal computations realize their streams in that environment.

The [source checks](../scripts/semantic_coverage.py) follow the parent chain, [dispatch](../src/eval/product.rt)
and argument binding into the machine. These adapters and the actual input decrease are tested separately.
The proof excludes general argument evaluation, mutual or branching recursion, divergence and fallback evaluation.

## Collecting a finite array

On `[2,1,3]`, let `f` be `if . == 1 then empty else ., [.] end`. The
[definition of map](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/ujq/defs.jq#L45)
gives `map(f) = [.[] | f]`. Both return `[2,[2],3,[3]]`. Flattening each emitted
array one level further gives `[2,2,3,3]` with the same length and exit status.

The [builtin](../src/eval/calls.rt) receives the call after lexical lookup.
For an array that misses the shortcuts, `map_array` visits the slice in order.
The proof records each visit's argument, buffer before and after, and status
in an ordered trace. It needs no runtime log. The loop invariant appends a visit
on success. The first error or jump ends the trace without calling the publisher.
Only exhaustion calls it once, even for `[]`, and returns its signal.

Assume each recursive `eval` in this trace realizes its finite stream in the same
environment through the first signal. [`Contributes`](../specs/Lib.antt) applies
to that occurrence. Each success calls `map_result`, whose `Pushed` clause requires
one whole element after the old buffer. Generic `map_push` moves it unchanged.
[`map-denotes`](../proofs/Lib.antt) composes `iterate`, `pipe` and `gather` for
arbitrary JSON trees. Replaying the trace preserves this singleton answer.
We use the model’s number and string parameters as disjoint tags for opaque
values and failures to recover the exact semantic result. The semantic stream keeps each jump label `k`.
The production interpretation maps it to `Break(k)`.

The [logical model](../src/ops.rt) maps all machine integers to `(3, [])`.
`MapRealizes` relates each semantic input and buffer to its projection, even
when successive calls have identical tags and the closure state stays fixed.
The checked example visits 0 and 1 with unchanged unit state. The first visit
emits nothing and the second emits twice. The semantic result is `[4,5]`.
The publication trace records one array of two integer tags. Native and CLI
tests check the concrete order, which the tags alone cannot distinguish.
Two other instances append 6 and stop without publishing a partial array.
In these examples a fault and a jump carrying the same number project to the
same status. Before projection, `map-first-error` requires the singleton
`fault (string 17)` and `map-first-jump` requires the singleton `jump 23`.
Swapping either constructor while keeping its number fails the proof.

Native and CLI regressions check shadowing, object traversal and array `map(.)`.
The proof assumes that the callback wiring, cloning and final JSON wrapping
preserve payloads hidden by the model.
It excludes name resolution, object and mixed-key traversal, `map_simple`, projections
(including array `map(.)`), membership, optimized selection, planner paths and effects
outside the modeled state. General array construction and path provenance are separate rules.

## Reducing a finite stream

[Section 4.4 and Table 5](https://arxiv.org/pdf/2403.20132v2#page=15) use the input itself
as the seed. In the [model](../proofs/Semantics.antt), `reduceFilter` also admits an explicit
initializer. Both the initializer and the generator see the same original input and environment.
Each step gets the current accumulator as `.` and binds its row to the nearest variable slot.
An empty generator emits the seed. An empty update drops only that branch. When a step emits
several successors, each consumes the same suffix in depth-first order.

The [production path](../src/eval/fold.rt) is `Expr::Fold(false, …)` through `run` and
the branching replay arm of `direct`. On exhaustion `reduce_turn` returns the final state.
A generator error bypasses the callback. A single next value becomes the new accumulator.
Otherwise the callback finishes the subtree, returns empty or propagates a stop.
[AnTT](../proofs/Lib.antt) connects the callback request and each return to the ordered run.
`FoldTrace` describes recursive calls independently of the result of `reduce`.
`run-fold` and `run-reduce` prove correspondence for finite rows and seeds.
`reduce-prefix` retains the prefix through the first fault or jump for a stopping consumer.

The visitor advances its cursor even on a silent update. The consumer then stays unchanged.
`fold-empty-turn` checks that case with an unread fault. In `fold-tail-turn` the cursor also
advances from 0 to 1, but the suffix appends 12 to the consumer’s earlier 11. The row 2,
prior 7 and successor 9 use distinct occurrence interpretations of the same erased token.
These interpretations are premises. The CLI checks the concrete payloads.

The proof assumes a faithful replay cursor, a single variable pattern, correct step selection,
a truthful single-result classification and operand callbacks realizing their finite streams.
It excludes side effects, `foreach` and other schedulers. The `queued` fallback at depth 32
or on nonbranching steps, and the pending stack in `advance`, have regression coverage only.

On `null` the [CLI regression](../tests/semantic_replay.py)
`reduce (1,2) as $x (0; if $x==1 then .+$x else ((.+$x,.-$x)|.) end)`
prints `3` and `-1`. Keeping the old accumulator prints `2` and `-2` instead. Both exit 0.
The [native test](../src/eval/fold/tests.rt) checks cursor selection and every dispatch outcome.
The mutation must fail `advance`.

## Handling the first error

For ordinary `try f catch g`, [Table 3](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/syntax.md#L151)
uses a fresh label to end the body after the handler. The [per-result rule](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/semantics.md#L127-L134)
leaves successes and jumps alone. In [`try-lowering`](../proofs/Semantics.antt), a private marker
after the handler is distinct from every user label. Removing that marker and the suffix yields
`tryCatch`. Empty success skips the handler. The first body error preserves earlier output and
substitutes the handler stream, which may itself be empty or fail.

The [production branch](../src/eval/product.rt) evaluates the body with `each`.
`try_emit` records a rejected output and returns the consumer's signal.
The signal type is a parameter, so even two errors with identical integer
tags must remain distinct. `catch_step` passes an explicit error
value unchanged, or the message of a diagnostic, to the handler adapter. Generic `catch_value`
moves the explicit value to the handler and invokes `catch_message` only for a diagnostic.
The latter preserves all message bytes in a string.
Consumer failures, stops, output failures and halts pass through unchanged.
The handler runs through `each` and can deliver several results or a signal.

`try_signal` forwards a body jump to the consumer with its exact label ID.
Ordinary `eval` unwinds immediately. A product may accept the jump when
it finds no partner and resume the body after any reads used to look for
one. A consumer rejection ends the body with the consumer's own signal.
Neither case sends the jump to the handler.

[`run-catch`](../proofs/Lib.antt) assumes the recursive body and the selected handler
realize their finite streams in the same environment. It composes the successful prefix
with that invocation and preserves the final consumer state and signal.
The `JumpSent` premise uses the callback postcondition and rejection flag
from `try_signal`. On jump 31 followed by value 73, `catch-continue` records
both events. In `catch-reject` the consumer records only 31 and returns
jump 47. A direct unwind without a callback still preserves the old state.
The `catch-success` example accepts 1 and reaches the empty body tail with
`flag ≡ false`. Invoking the handler would add output and fail. The proof
requires success and a final state containing only 1. Inverting the flag
in the empty-tail equation breaks this witness. The generic proof keeps
the entire explicit payload through the last move to the handler. A concrete value
comparison alone would erase some payloads to tags. The source check pins both adapters,
and native and CLI tests distinguish objects and arrays with the same tag. The proof excludes
effects outside the observation, divergence, [lexical lookup and the optional rewrite](https://github.com/Constantine3/rjaq/issues/854).

For `label $out | ((try (1,break $out,2) catch 9),3)`, rjaq and the pinned jaq emit only
`1`. The pinned jq emits `1,9,3`. Swallowing the jump would emit `1,3` and still exit 0.

## Updating the current array

[Rule `jq.update`](https://github.com/Constantine3/rjaq/issues/825) covers a finite comma sequence of
fixed nonnegative array indices, each valid when visited. A path-based implementation can collect
locations on the original input. Section 5.3, Table 7 instead applies each selector to the preceding
result. The [index operation](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/json.md#L86-L96)
keeps the first replacement or deletes the slot for an empty stream. Repeated indices are allowed.

On `[10,20,30,40]`, the [CLI replays](../tests/semantic_replay.py) give the following results.
These four cases all exit 0 without diagnostics. The peer runs are observations.

| Filter | Visited by rjaq | rjaq and jaq | jq |
| --- | --- | --- | --- |
| `(.[0],.[1]) \|= empty` | `10,30` | `[20,40]` | `[30,40]` |
| `(.[1],.[0]) \|= empty` | `20,10` | `[30,40]` | `[30,40]` |
| `(.[0],.[0]) \|= empty` | `10,20` | `[30,40]` | `[20,30,40]` |
| `(.[0],.[0]) \|= .+1` | `10,11` | `[12,20,30,40]` | `[12,20,30,40]` |

[`eval`](../src/eval.rt) dispatches `|=` to [`assign`](../src/eval/update.rt). In `apply`,
`pipe_step` forwards each new root to the right side. `steps` reaches `indexed`, which
resolves the current offset and calls `edit_slot`. Its callback runs `first`.
`first_result` saves one value and issues the matching stop. The slot contract binds the selected
value and callback states, the exact vector edit or propagated signal, and the remaining edits.
The [proof](../proofs/Lib.antt) relates the vector [`EditTrace`](../specs/Lib.antt) in both directions
to the independent structural [`update`](../proofs/Semantics.antt). The second edit sees the first
result even when the first deletion moved every later element. The four witnesses check the
visited values before projection. `edit-erasure` uses `[0,1,2]` with the repeated index `0`.
The tags for `0` and `1` coincide. The first decision deletes and the second replaces, yielding
`[2,2]`. Each supplied decision must match the corresponding semantic input under projection.
Native and CLI tests check actual integers and nested payloads.

The sequence proof assumes a successful updater determined by the current value, with a first result
or a finite empty stream, and a producer that obeys a stop. Tests and source checks cover dispatch,
the surrounding callback plumbing, failure and output. Parsing, out-of-bounds behavior, arbitrary
selector expressions, slices, objects, external state and recursive updates remain outside this rule.

## Serial execution and continuation

For `rjaq.stream` we consider one finite JSON source on the regular `records` path
without `--slurp`, `--null-input` or planner shortcuts.
Each input event supplies one record or an input diagnostic. The [reference](../proofs/Semantics.antt)
expands each record to its ordered, finite result stream and a failed read to a single fault.
Observation stops at the first fault. The output consists of all preceding values, including
those from a failing record. A record with no results leaves the last status unchanged.
Under `-e` the initial status is 4, a final false or null gives 1 and any other last value gives 0.

[`Program::execute_stream`](../src/main.rt) passes `Runtime::next_input` and a visitor calling
`Program::apply` to `serial_records`. Its [loop invariant](../proofs/Invariants.antt) records
each successful read and visit of that same value. The [contract](../specs/Lib.antt) adds
a final read at EOF or failure, including the final visit if evaluation failed.
The [proof](../proofs/Lib.antt) indexes the source position and output boundaries by call.
This allows successive calls to have identical logical closure states, as with a shared
`RefCell`. Given a positioned source and successful writes realizing each record-local
filter, `serial-resume` composes the `Run Record` observations. `record-prefix` recovers
the emitted prefix and original error. Filters that read additional input are out of scope.

The checked `hidden-eof` instance keeps both states at unit. On `true`, `false` and EOF,
`(., .) | .` produces `true true false false` and changes the status from 4 to 0 to 1.
`hidden-failure` retains a value emitted by the second visit before its error.
The CLI tests check bytes, status and diagnostic coordinates on stdin and a file.
`fresh-suffix` accounts for the separate status 4 used when starting the suffix and the
merge by `file_exit_status`.

For `.v, .v[]` on `{"v":[6,1]}`, `{"v":4}` and `[1,]`, the CLI emits `[6,1]`, `6`, `1` and `4` before
the evaluation error. Swapping the last two inputs leaves just the first three outputs and
reports invalid input on line 2 at byte 3. Both commands exit 5. File and stdin regressions
check exact bytes, diagnostic context and exit status.

The theorem concerns the returning loop. It assumes the callbacks' behavior and excludes
parsing, formatting, external effects, unhandled jumps, explicit halts and nontermination.
[Planner eligibility](https://github.com/Constantine3/rjaq/issues/823) is a separate obligation.
The serial theorem assumes that the reader starts at the first uncommitted record.

## Ordered publication and fallback

For [`rjaq.parallel`](https://github.com/Constantine3/rjaq/issues/824), consider one finite regular
JSON Lines file accepted by [public dispatch](../src/parallel/dispatch.rt). Assume ordered framing,
representable counters, a valid retained window and faithful mailboxes. Each successful worker record
must match serial evaluation with zero or one result, including the encoded bytes and internal status.
We assume successful writes and flushes. The proof excludes parsing, encoding, thread progress,
kernel I/O and the implementation of synchronization.

In the [coordinator](../src/parallel.rt), `reserve_slot` appends a batch. The `order` clause of
`take_oldest` removes only the front slot from the live sequence. The coordinator waits for it
before calling `drain`. Each successful write precedes the numbered release. An empty result
releases its row and preserves the prior status. On an incomplete reply, `retire` clears the
speculative tail. A framing stop can still drain earlier complete replies.

The [range contracts](../src/json/ranges.rt) advance the retained head by the difference of
successive committed byte ends, including intervening separators. Buffered reads precede a
pending transport error. `into_serial` restores that window, line and byte position. After the
workers join, `finish` passes ownership once to the serial continuation on fallback.
In the [proof](../proofs/Lib.antt), `parallel-handoff` derives the reader cut from one local
framing step per release. It uses `fresh-suffix` and `serial-resume` to preserve the last status
on success and any output before the first failure. With unchanged callback states,
`short-handoff` checks an empty suffix and a suffix emitting once before error 37 beats error 53.
That partial failing visit is a serial model instance. Public worker queries exclude expansion.

The [native regression](../src/parallel/tests.rt) holds the first worker until the next one fails.
The [CLI replay](../tests/semantic_replay.py) compares `--threads 1` and `--threads 2` on each file.
It checks 1 and 3 live tasks in Linux procfs before draining a 4096-byte pipe. The 2110 prefix rows
produce 4220 bytes, keeping the coordinator and workers alive. Cases include a silent tail,
competing errors, invalid input, reply exhaustion and input-window exhaustion. Full verification
requires at least 2 available CPUs, worker startup and unlimited address-space and data limits.
Offline checks need none of these host conditions.

## Projecting one field with a default

`rjaq.planner` covers one existing [planner](../src/planner.rt) and [execution](../src/main.rt) path.
Take one finite stream of ordinary JSON objects with unique string keys. The resolved left operand
reads a single mandatory fixed field of the root. The `path_default` clause of `choose` requires
JSON without sequences, stream events, null input, slurping or group limits when it selects
`Input::Path` for a default expression. Here `constant_default` accepts only resolved `empty` or a
scalar literal. Both `.k // empty` and `.k // false` use `path`. The fallback in `.k // .` may need
siblings and the field in `.k? // empty` is optional. Both use `records`.

The [reader](../src/json.rt) calls `retain_path_key` for matched, rejected and decoded keys.
Assuming accurate scanning and decoding, the reader retains exactly the requested key and reads
its entire value. The [reference](../proofs/Semantics.antt) looks up the key in the full object
independently of the reader's retention bits. `project-default` proves that discarding the other
fields preserves the lookup and the fallback on a missing, null or false value.
In the [proof](../proofs/Lib.antt), `path-refines` relates serial reads and visits by occurrence,
even when distinct records share a logical tag. Given equally positioned readers with the same
read errors, record-local evaluation and successful writes, both executions preserve order, first
failure, committed prefix and last-result status. In `path-failure` the prefix `true false` leaves
last-result status 1 at the failed read. Parsing, fixed-path extraction, other shortcuts and
parallel execution are outside the theorem.

The [native control](../src/planner/tests/reference.rt) forces whole records on the same program.
[CLI replays](../tests/semantic_replay.py) confirm both plans with `--explain` and check bytes,
status and diagnostics on stdin and files. Malformed syntax in a skipped sibling leaves `17`,
reports line 2 at byte 14 and exits 5. A separate evaluation error on a non-object record
exercises a case outside the object-stream theorem.

## Verification boundary

A rule earns one point only when a checked AnTT proof relates its real production path
to the whole reference rule, with a native test, a CLI regression and a faulty implementation
rejected at the intended obligation. Review each assumption and the counterexample.
A model alone, a clause count, passing examples and partial results earn no points.
The [function contract inventory](https://github.com/Constantine3/rjaq/issues/547) has its own denominator.

```sh
python3 scripts/semantic_coverage.py --check
python3 tests/semantic_coverage_checks.py
python3 tests/semantic_replay.py ./bazel-bin/rjaq
```

`checks` reports candidates. It compares the actual test merge with its base and each independent
queue member, or a push with its first parent. Review inventory changes in both languages.
Keep existing IDs, source references, guarantees, bindings, counterexamples and the coverage floor.
A new rule needs a precise scope, a reference and an issue before it joins the denominator.

`core` checks both Rattle verdicts, native results and [real CLI examples](../tests/semantic_replay.py).
[Negative controls](../tests/semantic_mutations.py) compile faulty variants in a temporary copy.
Skipping the input and swallowing a consumer error must each fail the identity proof.
An extra emission must fail the empty proof. Swapping branches must fail the comma proof.
Dropping a result or a signal must each fail the pipe dispatch proof.
Flattening array values one level too far must fail the map callback’s append clause.
Keeping stale locals must fail `eval-machine-restart-returns-clause-lexical`. The faulty CLI emits `2`.
Swallowing a jump must fail the catch dispatch proof. The CLI also checks the extra output.
Bypassing the consumer in `local.protected/bypassed-product` must fail
`try_signal` at `dispatch`. This local control adds no rule.
For `(., .) | .` on inputs `1`, `2` and `3`, the replay mutant reads the second record and applies
the first again. Both executions exit 0 with six lines. The bytes distinguish `1 1 2 2 3 3`
from `1 1 1 1 3 3`. The mutant must fail `serial_records-records-preserved`.
A separate local control, `local.prepared/deferred-key-read`, stores an input
failure instead of returning it from [`key_result`](../src/eval/paths.rt).
It must fail `dispatch` and earns no semantic rule credit.
Accepting a sibling-dependent default must fail `independent`. Dropping a matched key must fail `selected`.
Returning the next slot early must fail the `order` clause of `take_oldest`.
The `shifted-deletion` control removes the preceding slot when possible and must fail `pathless`.
The CLI comparisons use unverified temporary binaries for the rejected accumulator, stale locals,
swallowed jump, bypassed product, record replay, unsafe default and shifted deletion.
A compiler error or an unrelated rejection fails CI.
The final semantic count requires all controls. Release verification repeats these checks.
After [setup](development.md#build), run the same local stages with the following commands.

```sh
./scripts/ci.sh check
./scripts/ci.sh core
```

## Maintain the working paper

The [working paper](../paper/paper.md) distinguishes results on the model from checked production
rules and empirical observations. When adding a rule, discuss the exact rule ID, hypotheses and
remaining gaps outside the generated blocks. For an experiment, pin the inputs and executable,
include all relevant outcomes and link the raw data. Revisit the abstract and conclusions.
The [index](../paper/claims.json) binds the text to proof sources, replay cases, controls,
the experiment archive and any active stable measurements. Changing these inputs requires
regeneration. The offline check alone cannot establish a theorem or interpret a measurement.

Run `python3 scripts/paper.py --write` from the repository root. Compare the two texts, tables,
figures and [references](../paper/references.bib). After review, run
`python3 scripts/check-readmes.py --refresh paper/paper.md paper/paper.zh-CN.md`.
Run `./scripts/ci.sh check` for offline validation. Only a successful `core` run with both Rattle
verdicts, native tests, CLI replays and negative controls certifies the reported rules.

For a Linux x86-64 preview, run `python3 scripts/paper_pdf.py`. The [builder](../scripts/paper_pdf.py)
downloads pinned [Pandoc](https://github.com/jgm/pandoc/releases), [Typst](https://github.com/typst/typst/releases)
and [Noto Serif SC](https://github.com/notofonts/noto-cjk) files into `out/paper-tools`.
It verifies their SHA-256 digests on every use. With this cache, pass `--offline` to prohibit downloads.
The [template](../scripts/paper.typ) uses a single-column arXiv-style preprint layout.
Keep numbered `math` blocks and inline formulas identical in both languages. Leave a space
before inline math so GitHub recognizes the opening delimiter. Check the in-text citations against
the BibTeX editions and review the table captions above each table and the figure caption below
the plot. When pagination changes, inspect every page in both languages before updating the
page count in the template.

Inspect both PDFs in `out/paper`. The builder targets PDF/A-2u and uses the latest measurement
day in UTC for reproducible file metadata. Hosted `core` builds each twice and compares the bytes.
The [release guide](releasing.md) covers the tagged copies. Release builds do not submit to arXiv.
