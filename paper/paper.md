# Checking jq semantics with AnTT and measuring ordered parallelism in rjaq

English | [简体中文](paper.zh-CN.md)

**Abstract.** A jq filter can produce no value, many values or a failure after a useful
prefix. An implementation that streams results to a callback must also respect the point
at which the callback stops. We give a relational account of this boundary in rjaq,
a jq interpreter written in Rattle. With AnTT we connect finite streams to production
callbacks and show how a check of output values alone can miss a lost error.
The model differs from jq on branching folds and repeated deletion.
For a finite source, we show when serial execution can resume at the first uncommitted
record while preserving all output through the first error.
We then study ordered workers on JSON Lines files. In a controlled comparison,
workers shorten elapsed time for field extraction and lengthen it for sparse selection.
The two workloads read identical bytes. Time to first result and peak memory increase in both.

**Keywords.** jq, AnTT, stream semantics, ordered parallelism

## Introduction

Consider a consumer that writes each result immediately. An error in a later record
cannot retract earlier writes. Even an empty output can hide a difference in behavior.
Both commands below leave stdout empty. In the first, `empty` gives the right filter
nothing to process, so the command succeeds. In the second, the error passes through
`empty`. The command reports `"left"` on stderr and exits with status `5`.

```sh
printf '0\n' | rjaq -c 'empty | error("unreachable")'
printf '0\n' | rjaq -c '(7, error("left"), 8) | empty'
```

This motivates two questions. **Q1.** Under what assumptions does callback execution
preserve the ordered stream, the stop signal and the state at that stop?
**Q2.** Given the same ordered output on valid inputs, what happens to completion time,
first-result latency and memory when a user requests workers?

We study the jq subset in Färber’s revised specification [[1]](https://arxiv.org/pdf/2403.20132v2).
The small reference interpreter ujq shares a parser with jaq. Agreement with either has
limits as an independent check. We start with an already resolved filter. Our evidence
concerns rjaq. The proof argument addresses Q1 at evaluator boundaries and across records.
The experiment addresses Q2 on an archived development build. Scheduler equivalence
remains a separate obligation.

### Related work

The earlier denotational account [[2]](https://arxiv.org/pdf/2302.10576v1) lists `empty`
explicitly in Table 3. In the revised account it is a derived filter. We count it
because rjaq has a distinct evaluator branch whose observable behavior is easy to
confuse with a single null result. This difference in granularity matters when
comparing a theorem inventory with a language specification.

## From streams to callbacks

Fix a lexical environment and an input. A filter denotes a finite list of events.
An event carries a value (`emit`), a raised value (`fault`) or a label transfer (`jump`).
The [model](../proofs/Semantics.antt) represents bindings as a stack. JSON objects
have ordered fields and unique keys. Numbers and strings are abstract. We omit path provenance.
Equation (1) uses `++` to concatenate streams and `::` to prepend an event.
The letters $s$ and $t$ denote streams, and $g$ maps a value to a stream.

```math
\begin{aligned}
\operatorname{identity}(v)&=[\operatorname{emit}(v)], \qquad \operatorname{empty}(v)=[] \\
\operatorname{comma}(s,t)&=s\mathbin{+\!+}t,\qquad \operatorname{pipe}([],g)=[] \\
\operatorname{pipe}(\operatorname{emit}(v)::s,g)&=g(v)\mathbin{+\!+}\operatorname{pipe}(s,g) \\
\operatorname{pipe}(\operatorname{fault}(e)::s,g)&=\operatorname{fault}(e)::\operatorname{pipe}(s,g) \\
\operatorname{pipe}(\operatorname{jump}(\ell)::s,g)&=\operatorname{jump}(\ell)::\operatorname{pipe}(s,g)
\end{aligned}
\tag{1}
```

The consumer decides whether to continue after each event. Let $P(h,x,r,k)$ relate
initial state $h$, event $x$, return signal $r$ and final state $k$. Equation (2)
defines `Run` by quantifying over the intermediate state $m$ or the stop reason $e$.

```math
\begin{aligned}
\operatorname{Run}(P,[],h,r,k)&\iff r=\operatorname{Ok}\land h=k \\
\operatorname{Run}(P,x::s,h,r,k)&\iff (\exists m.\ P(h,x,\operatorname{Ok},m)\land\operatorname{Run}(P,s,m,r,k))\\
&\quad\lor (\exists e.\ P(h,x,\operatorname{Err}(e),k)\land r=\operatorname{Err}(e))
\end{aligned}
\tag{2}
```

### Conditional refinement

Suppose recursive visits realize the streams of their operands. For comma, split
on the left visit’s decision. A stop fixes both the result and state. On success,
the right visit starts in the state left by the first, on the original input.
Concatenating the two runs gives a run on the concatenated stream.

For a pipe, assume ordered left dispatch, a right visit realizing $g(v)$ on each
value and unchanged forwarding of signals. Induct on the left stream. The value case
composes a run on the expansion with the induction hypothesis for the suffix.
A stopped expansion suppresses the suffix. Each signal case contributes a single
event. The [bridge](../proofs/Lib.antt) proves the implication in (3) via `run-pipe`.
Here $D$ encodes an event and routes either a value with its right filter or
the original signal to the next callback.

```math
\operatorname{Run}(D,s,h,r,k) \implies \operatorname{Run}(P,\operatorname{pipe}(s,g),h,r,k).
\tag{3}
```

For a consumer that stops on faults and jumps, `run-observe` permits truncation
through the first such event. `record-prefix` recovers the exact trace for a recording
consumer. A general consumer may stop on a value or continue past a fault.

## Proof obligations in the evaluator

The [evaluator](../src/eval.rt) shares a leaf helper for `jq.identity` and `jq.empty`.
The proof relates a singleton stream to one transition on the original input,
including the returned signal and state. An empty stream means success with
unchanged state. Native tests check actual call counts and input identity.
Both ordinary and [product](../src/eval/product.rt) paths share the helpers
for `jq.comma` and `jq.pipe`. The product path dispatches values and signals.
Ordinary evaluation dispatches values and returns unhandled signals directly.

For `jq.map` on a finite array, the [library definition](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/ujq/defs.jq#L45)
expands `map(f)` to `[.[] | f]`. Equation (4) gives the resulting singleton stream.
The second argument of `gather` prefixes already collected elements and starts as the identity.

```math
\operatorname{map}(f,xs)=\operatorname{gather}(\operatorname{pipe}(\operatorname{iterate}(xs),f),\operatorname{id})::[].
\tag{4}
```

The [array loop](../src/eval/calls.rt) yields an ordered trace of operand calls.
Assume each occurrence realizes its finite stream through the first signal.
A checked instance visits two integers with identical logical tags and unchanged
closure state. The first emits nothing and the second emits twice. The tags cannot
distinguish the integers. Native and CLI tests check their concrete order.
Each value occupies one slot, even a nested array. Exhaustion publishes one
possibly empty array. A fault or jump prevents publication. Two witnesses check
the signal kind before projection can erase it. The proof excludes objects
and shortcuts such as array `map(.)`. On `[2,1,3]`, `map(if . == 1 then empty else ., [.] end)` yields
`[2,[2],3,[3]]`. The rejected extra flattening yields `[2,2,3,3]` at the same length.

<!-- paper:proof -->
**Rules with complete proof bindings account for 12/13 (92.31%).** Each requires `core` verification. Partial bindings are excluded.

**Table 1.** Production proof bindings, replay cases and negative controls.

| Rule | Function | Postcondition | Cases | Controls |
| --- | --- | --- | ---: | ---: |
| `jq.identity` | `eval_leaf` | `identity` | 7 | 2 |
| `jq.empty` | `eval_leaf` | `empty` | 7 | 1 |
| `jq.comma` | `eval_comma` | `comma` | 9 | 1 |
| `jq.pipe` | `pipe_step` | `dispatch` | 11 | 2 |
| `jq.map` | `map_array` | `collection` | 11 | 1 |
| `jq.reduce` | `reduce_turn` | `advance` | 18 | 1 |
| `jq.update` | `edit_slot` | `pathless` | 15 | 1 |
| `jq.recursion` | `restart` | `lexical` | 15 | 1 |
| `jq.catch` | `catch_step` | `dispatch` | 20 | 1 |
| `rjaq.stream` | `serial_records` | `stream` | 8 | 1 |
| `rjaq.planner` | `constant_default` | `independent` | 7 | 2 |
| `rjaq.parallel` | `take_oldest` | `order` | 5 | 1 |
<!-- /paper:proof -->

[Main CI](https://github.com/Constantine3/rjaq/actions/runs/52970841733) verified the first four rules
at [`ec79a04`](https://github.com/Constantine3/rjaq/commit/ec79a04c5da094a73f9bac88837a9df3d0b0a1a0).
The [CLI replay](../tests/semantic_replay.py) checks bytes and status.
On input `2`, `(.+1, .+2) | (., . * 10)` yields `3, 30, 4, 40` in order.

A native test goes further. In a product traversal the consumer can observe
a fault, another fault and then a jump. With label `out` bound to `31`,
the following trace shows both a continuing consumer and one stopping at
`fault(17)`. The latter returns `Stop(37)` after exactly three callbacks.

```text
(1,error(17),break $out,2) | (.,error(19))
continue   emit(1) fault(19) fault(17) jump(31) emit(2) fault(19)
stop       emit(1) fault(19) fault(17)
```

The [negative controls](../tests/semantic_mutations.py) in Table 1
introduce compilable faults such as reversing branches and swallowing a signal.
Each must fail at the intended proof obligation.

### Single-variable binding

In Table 5 of [[1]](https://arxiv.org/pdf/2403.20132v2), `f as $x | g` keeps the original
input. Given lexical [frame reads](../src/eval.rt), [`nearest-index`](../proofs/Lib.antt)
finds the first match even with duplicates. For faithful finite visits, `run-bind`
extends the environment per success and forwards faults and jumps in order.
Native tests check the frame adapter and payloads. On `[10,20]`,
[`(0,1) as $x | [., $x]`](../tests/flags.py) emits `[[10,20],0]` and `[[10,20],1]`.
Using the bound value emits `[0,0]` and `[1,1]`, still exits 0 and fails `scoped`.

For fresh `$i`, [`index-extract`](../proofs/Semantics.antt) equates `.[f]` with `f as $i | .[$i]`
by Lemma 3.2 of [[2]](https://arxiv.org/pdf/2302.10576v1). Given one ordered traversal
of the finite keys and identical access, `index-agrees` preserves a deterministic
consumer’s stop and state. In the [replay](../tests/semantic_replay.py), adding an
outer `$x` of `7` yields `17,27`. Capturing it yields `10,21`. Indexing the key itself
fails `indexed`. Across [24 cases](../docs/semantics.md#extracting-a-computed-index),
ujq preserves each pair’s result but differs from rjaq on `-1` and unpaired errors.
Collection and updates lie outside this law.

### Reducing a finite stream

For `jq.reduce` we follow §4.4 of [[1]](https://arxiv.org/pdf/2403.20132v2).
Each initializer result starts on the same finite generator. The [trace](../proofs/Lib.antt)
passes a row as a fresh binding and the current accumulator as input. Induction on rows
and ordered successor streams proves that a branch emits its final state only on exhaustion.
An empty update drops that branch. A consumer stop skips the remaining siblings.
The [replay dispatcher](../src/eval/fold.rt) assumes faithful operand callbacks, a single
variable and correct cursor and single-result decisions. The pending and depth-limited
fallbacks are outside this proof. On the [mixed branch case](../tests/semantic_replay.py),
the wrong accumulator changes `3` and `-1` to `2` and `-2` without changing exit status 0.
AnTT rejects that change in `reduce_turn`. The branching premise differs from jq.
With `reduce (1,2) as $x (0; .+$x, .-$x)` on `null`, rjaq emits `3,-1,1,-3` and jq emits only `-3`.

### Terminating self-calls

For `jq.recursion`, specialize the fixed point in Table 5 to a resolved nullary filter.
[Lookup](../src/eval/calls.rt) selects the last matching name and arity, preserving the parent
and the visible prefix through that declaration. Assume a fixed lexical environment and
a decreasing rank. At rank `0` the body returns its terminal stream. At rank `n + 1`
it emits a finite successful prefix followed by the stream of its self-call at rank `n`.

The [machine](../src/eval/machine.rt) restores the original body and clears the locals on
each such call. Given the prefix and terminal streams, induction proves the trace equation
in both directions. On input `2`, the [replay](../tests/semantic_replay.py) distinguishes
the definition’s `1` from a stale local `2` and the caller’s `3`. The stale-local variant
compiles and emits `2` but fails `lexical`. The adapters and rank decrease are tested separately.
The theorem excludes mutual recursion, fallback evaluation and arbitrary termination.

### Catching a body error

The `jq.catch` rule composes the per-result semantics in Table 5 with the fresh
label of Table 3. The [model](../proofs/Semantics.antt) marks the end of the handler
with a private token. Cutting the stream there preserves the successful prefix and
skips the rest of the body. For `try (1,error({"n":7}),2) catch (.n,.n+1)`, this
gives `1,7,8`. An empty body never enters the handler.

Assuming finite body and handler runs, [`catch_step`](../src/eval/product.rt)
passes the original value or a diagnostic message to the handler. A polymorphic
adapter preserves the entire explicit value through the last move. The handler
continues from the prefix. A checked success emits only `1` and skips the handler.
The [proof](../proofs/Lib.antt) preserves any downstream failure or stop as an
opaque signal in `try_emit`. Replacing an unwinding jump by success compiles but fails `dispatch`. On
`label $out | ((try (1,break $out,2) catch 9),3)` it adds `3` after `1`.

For a jump offered by the body, `try_signal` preserves the label and the
consumer's state transition. Assuming that callback relation, accepting
jump 31 allows the next value 73. Rejecting it with jump 47 records only
31 and propagates 47. Neither invokes the handler. Bypassing the callback
compiles but fails its `dispatch` proof. It loses `42` in
`label $o | ((try break $o catch 9) + empty),42` and can leave an empty file.
Label lookup and optional filters remain outside this result.

### Repeated updates

For `jq.update`, Table 7 composes comma-separated updates on the current value.
Assume fixed array indices valid at each visit and a deterministic updater that
returns a first value or an empty stream. The [`edit_slot`](../src/eval/update.rt)
contract relates a callback on the selected element to replacement or deletion.
By induction, the [vector trace](../specs/Lib.antt) and the [structural model](../proofs/Semantics.antt)
agree on the final array. The right selector receives the previous result.
The proof matches each callback to its own projected semantic choice. In `edit-erasure`,
`0` and `1` have identical tags but trigger deletion and replacement respectively.
We check dispatch and stop propagation separately.

On `[10,20,30,40]`, `(.[0],.[1]) |= empty` visits `10` and `30` and returns `[20,40]`.
A [compiling mutant](../tests/semantic_mutations.py) deletes the preceding slot and returns `[30,40]`.
Both exit 0. Only the immediate edit satisfies `pathless`. jq defers deletion and
also returns `[30,40]` here. Agreement on this array cannot validate the mutant.
[Replays](../tests/semantic_replay.py) also cover reversed order, repeated deletion and replacement.
Dynamic selectors and general recursive updates remain open.

### Serial execution and continuation

The `rjaq.stream` refinement extends the stream model in §4 of [[1]](https://arxiv.org/pdf/2403.20132v2)
to one finite JSON source on the `records` path without `--slurp`, `--null-input` or shortcuts.
In (5), $M(x)$ expands an input event $x$ to a record’s finite result stream or, for a read failure $e$, to
$[\operatorname{fault}(e)]$. Observation stops at the first fault.

```math
\begin{aligned}
\operatorname{serial}([])&=[] \\
\operatorname{serial}(x::s)&=M(x)\mathbin{+\!+}\operatorname{serial}(s)
\end{aligned}
\tag{5}
```

The [production loop](../src/main.rt) `serial_records` calls `next_input` and `apply`.
The [contract](../specs/Lib.antt) pairs each read with a visit of that value up to EOF
or first failure. Source position and output boundaries are assumptions per occurrence.
Given record-local $M$ and successful writes, `serial-resume` composes the `Run Record`
prefix and suffix. A failing visit retains its earlier output. An empty suffix preserves
the last status. In `hidden-eof` both callbacks keep the same unit state. On `true`, `false`
and EOF, `(., .) | .` emits `true true false false` and ends with status 1.

For `.v, .v[]` on `{"v":[6,1]}`, `{"v":4}` and `[1,]`, the CLI emits `[6,1]`, `6`, `1`
and `4` before the evaluation error. Reversing the last two inputs gives an input
error on line 2 at byte 3, with no `4`. Both exits have status 5.

A mutant reads the second record and applies the first again. It fails the loop
preservation obligation `serial_records-records-preserved`. For `(., .) | .`
on `1`, `2` and `3`, both runs print six lines and exit 0. Byte comparisons on stdin
and a regular file distinguish `1 1 2 2 3 3` from `1 1 1 1 3 3`.
[Plan eligibility](https://github.com/Constantine3/rjaq/issues/823) is a separate obligation.

### Ordered publication

For [`rjaq.parallel`](https://github.com/Constantine3/rjaq/issues/824), each completed record must
agree with serial evaluation on zero or one output, its encoding and status. Assume valid framing,
bounded counters, faithful mailboxes and successful writes. In the [coordinator](../src/parallel.rt),
`take_oldest` removes the oldest live slot. Choosing its successor fails `order`.
The coordinator waits for that reply. `drain` releases consecutive records after publication,
including silent records. An incomplete reply discards all later speculation.

Each [release](../src/json/ranges.rt) advances the retained head by the difference between successive
end offsets. Given one local framing step per record, `parallel-handoff` derives the serial cut.
After the workers join, `finish` transfers the window once on fallback.
The checked `short-handoff` instance covers an empty suffix and a serial visit emitting before
error 37 suppresses error 53. [CLI controls](../tests/semantic_replay.py) observe 1 and 3 live tasks
under backpressure with `--threads 1` and `--threads 2`, then compare bytes, diagnostics and status.

### Projecting a field with a default

For `rjaq.planner`, specialize (5) to a finite stream of ordinary JSON objects with unique
string keys. The left operand reads one mandatory fixed field at the root. In the
[planner](../src/planner.rt), `choose` proves that selecting `Input::Path` for a default
expression requires a valid projection mode and a resolved `empty` or scalar literal on the
right. This includes `.k // empty` and `.k // false`. The [reader](../src/json.rt) makes one
retention decision per member. Given correct scanning and decoding, `retain_path_key` selects
exactly the requested key. The [model](../proofs/Semantics.antt) independently queries the full
object. By `project-default`, removing other members preserves both hits and fallback results.

The [proof](../proofs/Lib.antt) of `path-refines` indexes each read and visit by the projected
record, then recovers the whole-record result by (5). Given the same positions and read errors,
record-local evaluation and successful writes, order, original first failure, committed prefix
and last-result status agree. In `path-failure`, two records have the same logical tag yet
emit `true` then `false` before a read error, leaving last-result status 1. The theorem
excludes parsing, fixed-path extraction and other planning decisions.

On `{"k":false,"sibling":42}`, the filter `.k // .` needs the entire record.
Admitting identity on the right compiles but fails `independent`. The mutant emits only
`{"k":false}`. Both runs exit 0. Dropping a matched key fails `selected`.
[CLI replays](../tests/semantic_replay.py) verify the plans with `--explain` and compare
bytes against forced `records` execution.

### Destructuring before the body runs

In `((. as [$a] | $a) + empty),42` on `10`, the array pattern fails before
the body runs. Returning that error directly bypasses the product, which has
no partner for it. The [CLI test](../tests/flags.py) now gets `42`. With `1`
in place of `empty`, the error surfaces once.

Given the body’s return flag, AnTT checks that [`finish_binding`](../src/eval/product.rt)
delivers explicit and evaluation errors to the consumer. Failed reads, body failures
and control transfers pass through unchanged. Returning the pattern error directly
fails `producer`. Dispatching all diagnostics compiles but fails `input` and can
silence a malformed read from a dynamic key with an empty partner.
This local contract gives no credit for the full pattern or product rule.

The native test feeds `73, 75` to `([3],10,[11],[input]) as [$a] | $a`.
Starting at 7, the consumer doubles its state and adds each value, using
−10 for the indexing fault. A stopping consumer leaves the first input
unread. A continuing one reaches `input` only after emitting `11`.

```text
continue   3, -10, 11, 73    Ok         state 191    next 75
stop       3, -10            Stop(37)   state  24    next 73
```

### Interpreting coverage

<!-- paper:jq -->
The 2027-01-01 [replay](../tests/jq/audit.json) at `43548f8` used identical flags and stdin. Of 163 model examples, 111 matched jq exactly and 24 differed only on stderr. Of the 28 with different stdout or exit status, 27 matched jaq on both. These observations establish neither dispatch nor a language-wide compatibility rate.
<!-- /paper:jq -->

The [inventory](../scripts/semantic-rules.json) counts language rules and refinements.
Identity, comma and pipe follow Table 5. The [library](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/ujq/defs.jq#L1) defines `empty`.
A model alone earns no credit. We count function contracts separately.

<!-- paper:printed -->
Candidates for direct correspondence cover 1/9 contexts in Lemma 3.2, 4/25 evaluation rules in Table 5, 0/7 properties in Table 6 and 0/14 update rules in Table 7. The groups overlap.
<!-- /paper:printed -->

The [printed rows](../scripts/printed-rules.json) include the final catch-all
update rule. Identity, comma, pipe and single-variable binding meet the
evaluation criteria under the premises above. The terminal projection
requires rejection of faults and jumps. Handling the first error leaves
the intermediate per-error rule open. Extracting a binding also needs
the outer traversal premise of Lemma 3.2. On `0`, moving `(1,error("x"),2)`
outside `?` into a binding preserves the output `1` but changes exit 0 to 5.
Each direct row needs its own equation, live obligation, native trace,
CLI regression and rejected compiling control before `core` reports it.

The [static validator](../src/validate.rt) checks a separate condition from
[Appendix B](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/wf.md).
On the resolved [`Fragment`](../specs/Lib.antt), `visit` accepts exactly the expressions
closed in the incoming context. In `$x as $x | $x` the source still needs an outer binding.
Success restores the original stack. Errors may leave it extended.
Local filter checks assume the registry's response. Both admitting a variable as a label
and ignoring arity violate `same_symbol`'s `symbol` clause. These static results add no rule credit.

The [constructor proofs](../src/eval.rt) add no rule to Table 1. A fresh literal or empty container
makes one callback and the model assigns no input path. For finite ordered callback traces,
`array_collect` refines `gather` by induction. A faulty collector turns `[(1,error("bad"),2)]`
into a successful `[1]`. The actual CLI emits nothing and exits 5.
For `{("a","b"):(1,2)}` we assume key-major enumeration, prove the next pair and
[replay](../tests/flags.py) all four outputs. Given a correct lookup, the [slot update](../src/json.rt)
keeps the first position and the last value. Non-string map keys extend the JSON model.
Six compiling [controls](../tests/semantic_mutations.py) test these local obligations.

The [selector](../src/builtins.rt) contracts distinguish misses from unknown names.
They cover 11 names. The guarantees for `finites` and `normals` concern only some type tags.
AnTT rejects losing `arrays` on a null probe or dropping maps from `iterables`.
These contracts give no credit for `select(f)`.

A [null leaf](../src/json.rt) has two slots. A close event has one.
AnTT rejects a dropped null, reversed width and premature completion of a
[projection](../src/json/event_plan.rt) requiring value length.
We check slots before erasure and test exact paths and payloads.

We check [dispatch](../docs/semantics.md) separately. The full evaluator, stack machine,
other planner shortcuts, divergence, parsing, effects outside consumer state,
mailbox synchronization, scheduling fairness and the full update rule remain open.

For the `break` case of Table 7, [`target_exit`](../src/eval/update.rt) passes the target name
to the lexical lookup. Assuming it resolves to `k`, the result is `Err(Break k)`.
Substituting an invalid path error compiles but fails the AnTT `transfer` obligation.
[Native tests](../src/tests.rt) check the surrounding dispatch and skipped updater.
This case adds no rule to the count.

A separate local contract checks [`key_result`](../src/eval/paths.rt).
Assuming the key evaluator labels a failed read `Origin::Input`, the proof
preserves its diagnostic and optional location record as an immediate error.
Other results remain available to the selection. The [mutant](../tests/semantic_mutations.py)
stores the read failure for a callback that `empty` never invokes. It compiles
but fails `dispatch`. On `[1,]` with `-nce`, `empty[input],42` then prints `42`
and exits 0. The corrected [CLI](../tests/flags.py) exits 5 with no output.
File preservation is tested separately. This contract adds no rule to Table 1.

For products, [`finish_stream`, `finish_pair` and `finish_label`](../src/eval/product.rt)
check three local decisions. Given the consumer flag, a failed read
stays off the item stream. It can carry a pending halt or jump. A matching
label restores the diagnostic. Dropping the failure compiles but violates
`input`. Consuming both the jump and the failure violates `read`.
[`failed_read`](../src/eval.rt) identifies failures that cannot wait behind
buffered values. [Tests](../tests/flags.py) check the flags and file edits.
No full rule is added.

## Ordered parallelism on JSON Lines

In the 2026-12-31 experiment we compare the serial default and `--threads 4` on the same development binary.
On a shared Linux host we pin the process to 4 logical CPUs on distinct physical
cores and the observer to another core. A separate trace confirms worker launch.
We include every regular-file case with 32,768 records. The two tiny inputs and pipe
controls remain in the [full study](../docs/benchmarks/jsonl-threads/README.md).

<!-- paper:workers -->
![Worker to serial ratios for elapsed time, first result and memory](figures/workers.svg)

**Figure 1.** Each dot is a worker trial divided by the serial median. Diamonds show ratios of medians. The dashed line marks equality.

**Table 2.** Median measurements by workload, serial → workers.

| Case | Wall (ms) | First result (ms) | Peak RSS (KiB) |
| --- | ---: | ---: | ---: |
| Field | 52.01 → 35.34 | 2.73 → 3.22 | 2684 → 3204 |
| Sparse | 22.57 → 32.40 | 2.75 → 2.96 | 2608 → 3224 |
| Skew | 50.62 → 38.23 | 2.94 → 3.47 | 2692 → 4056 |
| Outlier | 55.29 → 57.86 | 3.32 → 3.47 | 2752 → 3492 |
| Strings | 55.05 → 41.01 | 3.35 → 3.77 | 2832 → 3320 |
<!-- /paper:workers -->

Lower values indicate lower costs for all three metrics in Figure 1 and Table 2.
Wall time includes startup and exit.
The first result ends at the first complete output line. RSS is peak resident memory.

Field extracts `.n`. Sparse keeps one record in 32 with `select(.ok) | .n`.
Strings uses `"x" * .n`. Skew enlarges the first row and outlier enlarges a middle
row beyond the input window. A worker start can precede serial fallback.

In this sample, field extraction finishes sooner with workers while sparse selection
takes longer. Both delay the first result and consume more memory. Output density
and computation vary together, so the contrast cannot isolate their individual costs.

## External checks and limitations

<!-- paper:stable -->
On 2026-12-31 a separate stable-release experiment ran `.usage.total_tokens` on 40,000 records from stdin with 7 tools and 100 measured trials each. For rjaq the first result took 0.726/0.794 ms and completion took 57.177/61.525 ms (median/95th percentile). The [full comparison](../docs/stable-comparison.md) includes individual runs. This sample cannot estimate a speedup for the development build.
<!-- /paper:stable -->

The reference matters even when two filters have the same pure denotation.
Consider `(select(error("E"),true) + (input|empty)), input` with `-nc`
and records `1`, `2`, `3`. Replace `select(p)` with `if p then . else empty end`.
For both spellings jq prints `2`. The rjaq builtin prints `2` but the expansion
prints `3`. The product produces no value, yet its reads change the next
result. Making the builtin consume the extra record would establish agreement
inside rjaq while breaking the case that already matches jq.

A different boundary appears on `(.,error("left")),99` with records `2`
and `3`. Both CLIs emit `2` and report the error. jq processes the next record
and emits `3`. rjaq stops. The single-input comma law can hold in both runs.
An interpreter that perfectly preserves the serial prefix on workers can still
disagree with jq about which records to process.

Success on well-formed data says little about error handling. The
[peer comparison](../docs/benchmarks/jsonl-threads/peers/comparison.md) distinguishes
identical output on valid input from preservation of the prefix, exit status and
diagnostic after a malformed record. These distinctions matter for a client that
acts on each complete line before it learns the exit status.

The worker experiment uses a warm cache on one shared host. Each configuration
has one warm-up and 5 measured runs in randomized rounds. All measured runs count.
The [raw observations](../docs/benchmarks/jsonl-threads/samples.jsonl) include
output hashes and exit codes. The medians describe this sample. They do not
establish a portable speedup or a tail-latency bound.

Peak RSS cannot tell us whether Linux can load the executable. The current
[build](../BUILD.bazel) reserves 192 MiB for generic tables. The
[startup tests](../tests/agent_cli.py) apply 256 MiB address space and data
segment limits separately. The verdict permits an abort if the tables fill.

## Conclusion

A callback can expose a signal even when no value reaches stdout. Accounting for the
consumer’s state and stop decision lets us check this behavior at selected evaluator
boundaries. Across records, a correctly positioned reader and record-local evaluation
preserve the ordered prefix and first error when writes succeed. For the measured JSON
Lines workloads, earlier completion can come at the cost of a later first result and
higher peak memory.

For finite record-local files, the ordered release invariant relates worker offsets
to the exact committed prefix. It explains why a bounded reply or input window
can hand off without losing or repeating a record. The timing experiment addresses
the cost of this strategy independently.

## Reproducibility

The [evidence index](claims.json) identifies the proof bindings, binaries and samples.
Run these commands from the repository root after [setup](../docs/development.md#build).
The first checks evidence offline. The second runs the proof and executable checks.
Neither reruns the timings. To repeat the worker measurements, follow the
[verification and replay instructions](../docs/benchmarks/jsonl-threads/README.md)
using the recorded development build `50b51b5`.
For the [jq comparison](../docs/compatibility.md#checking-a-change), replay the recorded
programs with the pinned jq and check their sources separately from the proof tests.

```sh
python3 scripts/paper.py --check
./scripts/ci.sh core
```

## References

<!-- paper:sources -->
1. Michael Färber (2024). *A formal specification of the jq language*. [arXiv:2403.20132v2](https://arxiv.org/pdf/2403.20132v2).
2. Michael Färber (2023). *Denotational Semantics and a Fast Interpreter for jq*. [arXiv:2302.10576v1](https://arxiv.org/pdf/2302.10576v1).
<!-- /paper:sources -->
