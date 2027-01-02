# Group agent traces within a memory budget

[User guide](guide.md#out-of-order-traces-and-group-limits)

## Out-of-order traces and group limits

Try these synthetic JSONL examples from the repository root. They assume
an explicit envelope with stable identifiers and numeric sequence numbers.
Adapt a provider export to the sample fields before running these filters.

```sh
rjaq -cs --max-groups 10000 -f examples/ai/trace-latest.jq examples/ai/trace.jsonl
rjaq -cs -f examples/ai/usage.jq examples/ai/usage.jsonl
rjaq -cs -f examples/ai/otel.jq examples/ai/otel.jsonl
rjaq -cs -f examples/ai/mcp.jq examples/ai/mcp.jsonl
```

- [Latest trace](../examples/ai/trace-latest.jq) groups by run, event, span,
  call and attempt. The largest `seq` wins. An equal maximum keeps the last
  occurrence. A failed attempt followed by a successful retry contributes
  to `failed_attempts` and leaves `failed_calls` unchanged. Calls without
  a final outcome are pending. Use stable IDs on every snapshot.
- [Token usage](../examples/ai/usage.jq) reads simplified Claude, OpenAI
  and Codex records. It keeps one cumulative snapshot per turn and totals
  available input and output counts by source, model, session and agent.
  Missing counts increment `incomplete`. These records represent snapshots,
  so convert token deltas before using this example.
- [OpenTelemetry](../examples/ai/otel.jq) takes flattened spans, reports
  parent-child edges and counts missing parents and spans with status code 2.
- [MCP](../examples/ai/mcp.jq) expects joined `tools/call` records with an
  attempt number. A missing `elapsed_ms` marks a pending attempt. The error
  percentage counts RPC errors and tool failures among completed attempts.

### Choose one snapshot per key

The interpreter recognizes `group_by` followed by `map(max_by(.seq) | .status)`
and similar `min_by` or fixed object projections. It keeps a candidate for
each key. With `-s`, the rest of the filter can process the resulting array.
Ordered groups need no lookup index until a key arrives out of order.
The [group index](../src/aggregate/group_index.rt) stores the positions of distinct
keys. Integer IDs use compact storage. Text, arrays, objects and mixed
numeric representations use the same equality rules as the evaluator.

For a supported `-s` grouping that ends in `map(...)` followed by `add`, `sum`
or `length`, rjaq processes the mapped results in group order without
building the intermediate array. A tied `max_by` keeps the last arrival
and a tied `min_by` keeps the first.

Save these cumulative snapshots as `calls.jsonl`. The newer snapshot for
call `a` appears first.

```jsonl
{"call_id":"a","seq":2,"tokens":7}
{"call_id":"a","seq":1,"tokens":3}
{"call_id":"b","seq":1,"tokens":5}
```

The latest counts are 7 and 5. The sum is 12.

```sh
rjaq -cs 'group_by(.call_id) | map(max_by(.seq) | .tokens) | add' calls.jsonl
```

`--max-groups N` is an optional rjaq limit on the first streaming grouping
or distinct-count table per JSONL file with `-s`. Existing keys can update
at capacity. An additional key fails with exit status 5 and no partial
summary for that file. Unsupported plans fail with status 2. This limit
counts keys, so large values, nested tables and subsequent filters can
still use more memory. The default is unlimited.

In the [OpenTelemetry example](../examples/ai/otel.jq), adjacent snapshots
can reuse the previous compound key. During the second grouping rjaq
builds one sorted index of string IDs per trace for repeated parent
lookups. Mixed types, array subsequence matches and redefined builtins
continue through the general evaluator.

## Budget the grouping buffer

For a supported `-s` JSON grouping or distinct count, `--max-group-bytes N`
sets one positive byte allowance per file. The default uses an in-memory
index. These examples share 4 MiB across active buffers and put temporary
files in the current directory. The second also reports memory and disk use.

```sh
rjaq -cs --max-group-bytes 4194304 --spill-dir . \
  'group_by(.call_id) | map(max_by(.seq) | .tokens) | add' calls.jsonl
rjaq -cs --max-group-bytes 4194304 --spill-dir . --group-stats \
  'group_by(.call_id) | map(max_by(.seq) | .tokens) | group_by(.) | map(length)' calls.jsonl
```

- Sorts, nested groups, retained keys and accumulator values, merge buffers,
  downstream grouping and staged JSON output draw from the same allowance.
  Spare capacity counts. Shared children count once per reference. A sort
  can flush a large sibling or pending output to make room.
- Merges compare keys from up to 8 runs. Only the selected run supplies
  a payload. Wide keys can be reread from disk. Ties and floating-point
  additions preserve input order. `--max-groups` applies to the first table.
- Supported later groups, distinct counts, folds and simple `map` projections
  consume completed groups directly. A terminal `reverse` can read records
  backwards from disk. Direct array and `.[]` output stays private until
  all groups succeed. A final scalar `add` over strings or arrays can
  stage complete prefixes under pressure.
- rjaq 0.11.0 streams the [usage](../examples/ai/usage.jq) and
  [MCP](../examples/ai/mcp.jq) summaries under this option. It selects
  the provider's token counts per turn and computes per-tool error rates
  and durations from completed attempts. A downstream `group_by(.) | map(length)` can
  count repeated keys before sorting. The index shares the budget and
  partial counts survive a switch to disk. When a branch of `if` or the
  right side of `//` would start a new reduction, rjaq can return to
  ordinary evaluation to skip unused work. See the
  [scale measurements](ai-benchmarks.md#streaming-summaries-and-repeated-grouping).
- In 0.12.0, the [retry](../examples/ai/trace-latest.jq) and
  [span](../examples/ai/otel.jq) queries sort the winning snapshots by run
  or trace and apply the final map to one group at a time. The evaluator
  still needs the current group, its local arrays and the resulting object.
  One very large trace can therefore increase RSS. If the group spills,
  rjaq reads it back as an array before evaluation. Group maps with side
  effects or unsupported expressions keep the ordinary evaluation path.
  See the [two scale tests](ai-benchmarks.md#trace-count-and-trace-size).
- Use `--spill-dir DIR` on a local disk with room for intermediate runs.
  The default is `TMPDIR` or `/tmp`. Temporary files are created exclusively
  with mode `0600`, unlinked before use and reclaimed on close. Data is
  unencrypted. Replace `--spill-dir DIR` with `--no-spill` to exit with
  status 5 when a spill is needed. An indivisible projected row or
  accumulator that cannot fit also exits with status 5. Unsupported initial
  grouping queries and disk errors exit with status 2.

### Read group statistics

With `--group-stats`, each successfully processed input file adds one JSON
line to stderr in input order. This requires `--max-group-bytes` and
leaves stdout and `-e` behavior unchanged.

- `file` is the input name as supplied, or `<stdin>`. `plan` names the
  selected strategy (`aggregate` for budgeted grouping). A failed file
  adds no statistics. Earlier successful files keep their reports.
- `input_rows` counts input values before filtering. `group_count` counts
  distinct first-stage keys, even when a later stage groups the results
  again. Spill runs and merges do not add to either count. `output_rows`
  counts top-level values, regardless of line breaks or `-j`. For example,
  `group_by(.) | map(length)` on `1 2 1` reads 3 values, finds 2 groups
  and emits 1 array. Empty input produces 0 groups and 1 empty array.
  Appending `.[]` emits 2 values in the first case and 0 in the second.
  These counts describe the workload. The byte limit covers grouping
  buffers and can be lower than process RSS.
- `limit_bytes` and `peak_bytes` give the allowance and peak simultaneous
  charges. `peak_merge_bytes` includes run I/O and cached keys.
  `peak_accumulator_bytes` covers retained group keys and variable-size
  reduction state. `peak_pipeline_bytes` covers later sort, fold and replay
  buffers. `peak_output_bytes` includes staged bytes and output file buffers.
  Peaks can occur at different times. Direct scalar output can have zero
  staging cost even when `output_bytes` includes a line terminator.
- `spill_bytes` counts bytes written to temporary files, including rewrites,
  replay data and staged output. `merge_passes` is the deepest merge path
  across the file, counting a final merge of multiple runs. Reading one run
  adds no pass. `materialized` flags a complete intermediate array replayed
  for general evaluation, including a spilled group or the input to `sort`.
- Version 0.12.0 also reports `merge_write_bytes` (intermediate merge writes
  included in `spill_bytes`), `encoded_rows` (row payloads encoded as XJON),
  `payload_buffers` (temporary XJON row buffers read across passes) and
  `peak_group_rows` (largest group handed to a local map with bindings).
  An in-budget group can have a nonzero row count with `materialized=false`.
  The local map's own temporary arrays fall outside the grouping budget.

### Memory outside the budget

**Process RSS can exceed the allowance.** Fixed control structures, the
current input, comparison operands, per-item parsing and formatting scratch,
diagnostics and the general evaluator need additional space. Whole-array
filters, some nested results, duplicate output fields and other formats may
still materialize arrays. See [measured costs](ai-benchmarks.md#disk-spill).

A virtual address space limit (`RLIMIT_AS`) counts mappings that are
not resident. On our Linux host, 0.10.0 and 0.11.0 each mapped about
268 MiB while waiting for input. With a 32 MiB address space limit, both
terminated with `SIGSEGV` even on `--version`. The
[response test](../tests/group_response.py) checks 384 MiB of output
under a 320 MiB address space limit with a 1 MiB grouping budget.
