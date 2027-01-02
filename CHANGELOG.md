# rjaq changelog

[<img src="docs/rjaq-logo.png" width="92" align="right" alt="rjaq home">](README.md)

Check `rjaq --version` before upgrading. Each version links to its original
notes on [GitHub Releases](https://github.com/Constantine3/rjaq/releases),
where you can download the binaries and checksums. Dates are in UTC.

## Unreleased

- **Breaking** — `path`, `del` and assignment preserve a variable's
  reference to the current position. A separate object with the same
  contents does not select the original. The query `(. as $x | $x.a) |= 9`
  edits the current object. When a calculation loses its position,
  the diagnostic identifies the computed value or the first invalid
  access. To edit matching children, use `(.[] | select(.a == 1)) |= f`
  instead of building a new array with `map(select(.a == 1))`.

- `label` and `try` can select paths for assignment. A local `break`
  leaves earlier selections intact. A selector's `catch` handles errors
  raised while selecting, including failed field access. To handle errors
  from the replacement too, put `try` around the entire assignment.
  Invalid path errors now show a bounded preview of the result.

- **Breaking** — `first(g)`, `limit(n; g)`, `skip(n; g)` and `nth(n; g)`
  can select an assignment target. They stop reading the generator when
  the selection is complete. `last(g)` retains the final value after
  the generator ends and loses its child path. Use `last`
  or `.[-1]` to edit the last element of an array.

- **Breaking** — Updates through `..`, `recurse` and pipes select paths
  from the original input. They edit each selected value in the current
  document, including parents before children. Newly added children stay
  untouched. Changing a parent to a type that cannot accept its original
  child path now raises an error. Use `walk(f)` to process children
  before their parents. Recursive path selectors now report the depth
  limit instead of exhausting the stack.

- **Breaking** — For `path`, `del` and assignments, `left // right`
  now keeps only the paths of truthy results on the left, without
  evaluating their selectors twice. The fallback runs only when the
  left stream produces no such results. Use `(.a,.b)` to edit both
  fields even when one is false or null. Each `input` call now consumes
  a single value, so remove any extra record supplied for the old probe.

- **Breaking** — `sub` and `gsub` evaluate each pattern and modifier
  pair separately. Collect the replacement choices once per match and
  join choices in the same position across matches. For example,
  `"aa" | gsub("a"; "x","y")` yields `"xx"` and `"yy"`. A later error
  in a replacement is visible even inside `first`. An empty set of
  replacements returns the original string. To get a product, enumerate
  the alternatives with `combinations` before joining them. A replacement
  filter must finish before its results can be emitted.

- **Breaking** — Keep every capture slot in `match`, `scan` and
  `capture`. Check for `null` when an optional group did not match.
  An empty string means it matched zero characters. Use `(?<key>...)`
  for names. Global matches can now include a final empty result.
  Pass `n` to exclude empty matches and use `l` for the longest one.
  Use `[A-Za-z0-9_]` for an ASCII-only word, `{1,2}` for a repeat
  without spaces, inline `(?m)` for line anchors and the modifier
  `m` to let a dot cross newlines. See the
  [Unicode regression](docs/compatibility.md#upstream-bugs).

- **Breaking** — `match`, `capture` and `test` accept jq pattern
  arrays and null modifiers. In the two-argument form the modifiers
  run first. Bind the pattern and then the flags with `as` if a
  program must read them from successive inputs in that order.
  Invalid arguments now produce jq diagnostics.

- **Breaking** — `fromdate` and `fromdateiso8601` take UTC timestamps
  ending in whole seconds and `Z`, as in jq 1.8.2. Normalize offsets
  to UTC before exporting. For fractional UTC input use
  `strptime("%FT%T.%fZ") | mktime + (.[5] - (.[5] | floor))`.
  Invalid days remain errors and a leap second stays in its original
  date. See the [recorded differences](docs/compatibility.md#upstream-bugs).

- **Breaking** — `todate` and `todateiso8601` format whole UTC
  seconds, including dates supplied as arrays. For the previous
  fractional display use `strftime("%FT%T%.fZ")`. Keep the input for
  full precision. `gmtime` and `localtime` now carry the original
  fractional second and reject nonnumeric inputs with jq diagnostics.
  The supported years -9999 through 9999 include both full boundary
  days. For local time, the limit applies after the timezone offset.

- **Breaking** — `mktime`, `strftime` and `strflocaltime` accept short
  date arrays, carry calendar overflow and validate up to eight fields.
  January is month zero. A missing day means day zero of that month.
  Supply a day explicitly and validate calendar bounds if overflow
  should be an error. `mktime` now returns whole UTC seconds. Keep the
  original timestamp for subsecond precision, or use
  `mktime + (.[5] - (.[5] | floor))` on a full `gmtime` array. The
  [upstream corrections](docs/compatibility.md#upstream-bugs) explain
  negative timestamps and extreme field values.

- Catch jq's original string errors for `startswith`, `endswith`,
  `ltrimstr`, `rtrimstr`, `explode` and ASCII case conversion. Use
  `strings` to skip other values instead of matching old messages.

- **Breaking** — `contains` and `inside` now report a type error when
  the two outer types differ. To treat mixed log fields as nonmatches,
  use `try contains("timeout") catch false`. Nested mismatches and
  opposite booleans still return `false`. See the
  [upstream boolean correction](docs/compatibility.md#upstream-bugs).

- Use jq lookup semantics for `indices`, `index` and `rindex` outside
  arrays and string pairs. For example `indices("ids")` on an object
  now returns its `ids` value. Use `arrays` or `strings` before a search
  to ignore other input types. Accept jq's private `_strindices` helper
  without listing it in `builtins`.

- **Breaking** — `flatten` iterates array elements or object values and
  returns an empty array for an empty result. Negative depths now raise
  an error. Use `flatten` for full traversal, a nonnegative integer for
  bounded depth, and `[.] | flatten` to accept a scalar as a single item.

- **Breaking** — errors from unary minus, subtraction, multiplication,
  remainder and invalid inputs to `abs` and `length` now carry jq's type
  descriptions. Match the input type or use `try` instead of parsing
  diagnostic text.

- **Breaking** — `bsearch` now stops at jq's first matching midpoint
  in a sorted array and reports a jq error on other inputs. Use `index`
  or `rindex` to explicitly select the first or last equal entry.

- **Breaking** — `tonumber` accepts jq decimal strings such as `.89`,
  `1.` and `+5.43`, preserves negative zero and emits valid JSON numbers.
  `abs` recognizes tiny negative decimals even when binary64 underflows.
  Exponents and redundant integer padding may change spelling. Keep the
  source string alongside the number if the exact input text matters.

- **Breaking** — `tonumber`, `toboolean`, `utf8bytelength` and the trim
  filters report jq diagnostics. Use `try … catch …` or `?` to handle bad
  fields without matching the old error strings.

- **Breaking** — string interpolations now evaluate substitutions from
  right to left, like jq. To consume inputs in written order, bind them
  first, for example `input as $a | input as $b | "\($a):\($b)"`.
  Suspended substitutions share the 256-frame recursion limit. Build
  larger strings with `map(tostring) | join("")`.

- **Breaking** — `@urid` and `format("urid")` now reject malformed escapes
  and invalid UTF-8. Catch bad fields with `try @urid catch .` or use
  `decode_uri` to keep arbitrary bytes and pass through incomplete escapes.

- **Breaking** — `@base64d` and `format("base64d")` now produce jq text,
  accept missing padding and ignore unused tail bits. Decode each payload
  separately. Bytes after padding raise an error instead of being lost.
  Migrate strict validation or binary output to `decode_base64`. YAML
  `!!binary` keeps the strict byte decoder.

- String multiplication follows jq. Zero and positive counts below
  one produce `""`. Negative counts and `nan` produce `null`. Fractional
  counts truncate toward zero. If a script relied on zero producing
  `null`, handle it explicitly with `if $n == 0 then null else . * $n end`.
  Results of 2,147,483,639 bytes or more now raise a catchable
  `Repeat string result too long` error before allocation. Limit the
  count in the filter when a smaller result is required. The output
  byte cap applies after evaluation.

- Use jq's destructuring alternatives to read mixed log formats, for
  example `. as {data:[$x]} ?// {data:$x} | $x`. A failed match or
  catchable error in its body retries the next pattern. Unbound names
  start at `null` on every attempt. Empty and false results do not retry.
  As with `try`, leave errors uncaught to cancel an in-place edit.

- Destructuring accepts `{$row:[$x,$y]}` to bind a field and its parts.
  Array patterns evaluate right to left, objects in field order. As in jq,
  the first binding made for each name wins. Give each value its own name
  if you need both. Remove trailing commas from object patterns, for
  example change `. as {$x,} | $x` to `. as {$x} | $x`.

- Suspended pattern matches share the 256-frame recursion budget.
  Overly wide destructuring now raises a catchable error instead of
  risking a crash. Split large extractions into independent filters or
  select the needed fields directly.

- Assignment now binds more tightly than `//`, as in jq. Write
  `.x = (.a // 1)` for a field default. Without parentheses, `.x = .a // 1`
  applies the fallback to the updated object. Chained assignments and
  comparisons require parentheses. Use `.x = (.y = 1)` for nesting,
  `.x = 1 | .y = 1` for two updates or `0 < .x and .x < 10` for a range.

- `reduce` and `foreach` now accept jq expressions before `as`, for
  example `reduce .rows[] * 2 as $n (0; . + $n)`. Parentheses remain
  necessary around a generator containing `,` or `|`.

- A single UTF-8 BOM at the start of each JSON input is now accepted,
  including files combined by `-s` and `inputs`. A later BOM in the same
  stream still fails parsing. Use `-R` or `--rawfile` to keep the bytes.

- `nth(n; g)` now runs `g` once per index from `n`, continuing from the
  current input position. Use `first(nth(n; g))` for just the first match.
  Negative stream counts now fail before reading input. Use `[0, $n] | max`
  to clamp counts. Fractional counts round up for `limit` and down for
  `skip` and `nth`. Single-argument `nth(-1)` still reads the last item.

- `join` reads object values in insertion order, emits empty fields
  for nulls and rejects nested objects and arrays. To keep the old
  stringification of nulls and containers, use `map(tostring) | join(",")`.

- `pick` builds sparse arrays for numeric paths and returns `null` when
  there are no paths. Use `pick(.items[2].id)` to preserve the original
  index, `[.items[2].id]` to compact the result, or `pick(empty) // {}`
  to request an empty object.

- Slices now read `null` on missing values. Assigning an array creates
  the missing slice. Non-array replacements fail. For a missing field,
  use `.items[0:1] = [$item]`. The jq path form now includes both `start`
  and `end`. Supply `null` for omitted bounds in hand-built paths.
  Fractional bounds round down at the start and up at the end after
  resolving negative offsets.

- `has` and `in` now test absolute numeric array indices and string object
  keys as in jq. Negative indices such as `has(-1)` return false. Use
  `length > 0` to check for a last element or `.[-1]` to read it.
  Invalid key types raise an error. Use `try has($key) catch false` when
  processing heterogeneous records.

- `from_entries` and `with_entries` now read jq's key aliases in order
  (`key`, `Key`, `name`, `Name`) and use `Value` only when `value` is absent.
  Missing or non-string JSON keys now fail. Use `map(.key |= tostring) | from_entries`
  for numeric keys and `with_entries(.key |= tostring)` to turn array
  positions into object names. Use `map(f)` to keep an array.

- Limit [system calls on selected paths](docs/semantics.md#offline-effects-on-selected-paths)
  in the verified build and trace offline CLI workloads in CI. These checks
  leave some calls outside the proof. Keep using a restricted environment.

- Check the `-i` and `-o` [rename condition](docs/semantics.md#replacing-a-file-after-a-successful-write)
  in Rattle. A failed write, flush or mode copy blocks that replacement.
  Earlier files stay committed. A successful `-e` edit can still exit 1 or 4.

- See the [vector scan measurements](docs/ai-benchmarks.md#vector-scanning-inside-json-strings) for
  twenty large-export queries, short records, first-line delays and peak
  memory. Early stopping and some short-record queries took longer.

- Scan JSON input strings in 16-byte vectors, including object keys and
  skipped values. Keep the first quote, escape or control at the same
  byte offset, even when the string spans multiple input buffers.

- See the [four-file comparison](docs/ai-benchmarks.md#ordered-queries-on-four-local-files) for throughput,
  first-result delays, single-job regressions and peak RSS at each setting.

- Coalesce adjacent output on the same stream inside a file queue to
  avoid stalling workers on short records. Keep diagnostics in order.

- Add [`--jobs N`](docs/scripting.md#parallel-files) for independent local
  JSON files. The default remains one job. Remove the former `--threads`
  option from scripts and opt in only for immutable, separate exports.
  The new option keeps output and diagnostics in file order, with extra
  memory for each active file.

- Keep `--unbuffered` on stdout independent of the new queue. The
  [full comparison](docs/ai-benchmarks.md#bypassing-the-queue-for-unbuffered-stdout) still shows a cost for per-result flushing.

- Send the first result immediately. Batch later writes up to 8 KiB,
  flushing before another read, on errors and on exit. Use `--unbuffered`
  for each result. [Paired measurements](docs/ai-benchmarks.md#batching-output-between-input-refills) include the extra memory
  and slower unbuffered mode.

- Keep only the final matching value of a mandatory object path. Validate
  the rest of the row before emitting it, including on a duplicate key.
  See [both builds](docs/ai-benchmarks.md#keeping-the-final-value-of-mandatory-object-paths) for short and large fields, slower controls
  and time to first result.

- See the [20-query log comparison](docs/ai-benchmarks.md#streaming-twenty-queries-on-a-300-mb-export)
  for the following four slurp optimizations. The maximum peak RSS was
  23.84 MiB in the 300 MB synthetic run. The report includes slower
  controls, memory increases and separate spill measurements.

- For `-s 'map(.duration_ms) | sort | .[(length * 0.95 | floor)]'`
  and filtered variants, retain the mapped values instead of every input
  record. The original sort still needs memory for the column and workspace.

- Stream `-s '[.[0].request_id,.[-1].request_id]'`, `first` and `last`
  with a two-row window. Middle rows are still validated. Expressions
  that use the original array length keep the ordinary reader.

- For `-s 'max_by(.duration_ms) | {request_id,duration_ms}'`, retain the
  current winner and evaluate the original projection once. Ties keep the
  last row. Empty input passes null to the projection.

- Stream `-s 'map(select(.level=="error")) | group_by(.tool) | map(length)'`
  and similar single-result predicates before grouping. Skipped rows do not
  consume group slots. Group limits and external sorting are available.

- Evaluate the right operand of comparisons in optimized `select` first,
  matching jq's error when both field accesses fail. The direction of
  comparisons such as `.a < .b` is unchanged.

- Try the [offline queries](docs/guide.md#claude-code-codex-and-server-logs)
  on synthetic Claude Code, Codex and server JSONL exports.

- Get a correction for a likely builtin typo or field access on an array
  in a terminal or the optional `hint` of a JSON diagnostic. The original
  error value remains available to `try` and `catch`.

- Run untrusted log queries with `--no-env` to make `env` and `$ENV` empty
  objects. This also covers imported filters and jq-format test cases.
  Continue to restrict filesystem access outside rjaq.

- Opt in to `--skip-invalid` for one JSON value per physical line. Bad
  lines are excluded before filtering and grouping. The warning reports
  a count and up to eight source locations without printing log contents.

- Locate a result using jq's `input_filename` and `input_line_number`.
  The latter starts at zero before the first read and counts the physical
  final line even [without an LF](docs/compatibility.md#upstream-bugs).

- Use `--truncate-strings N` for previews. An ellipsis replaces the last
  displayed character of a longer string. Object keys and the values used
  to evaluate a filter stay intact. Omit this flag when exporting full data.

- Limit query output with `--max-output-bytes N`. The development build stops
  before an incomplete result, reports the limit and exits 5. The limit
  includes delimiters and applies across input files and spilled groups.

- Add `--shape` to inspect JSONL field paths, types and counts across
  files without printing example values. Counts finish at EOF. A very
  wide schema fails explicitly. See [limits and examples](docs/guide.md#inspect-field-paths-and-types).

- **Breaking fix**. Dynamic lookups and path discovery now run the
  rightmost index generator first, before evaluating the base.
  `empty[input]` can fail and `(.[])[1,0]` selects column 1 from every
  row before column 0. Use `.[] | .[1,0]` for row order or bind keys
  explicitly to [control reads](docs/compatibility.md#reading-a-dynamic-key).

- **Breaking fix**. An invalid literal or constructed path now reports
  its result. A matching `null` or boolean literal can designate the
  root. Prefer `.` for a root update and `.field` or `.[index]` for
  an existing or missing child.

- **Breaking fix**. Assigning to a string slice now raises a jq error.
  To replace characters 1 and 2, construct the string with
  `.[:1] + "new" + .[3:]`. Reading string slices, updating array
  slices and editing extended byte strings still work.

- `keys`, `keys_unsorted` and `to_entries` report the type and a bounded
  preview for values without keys. Use `objects` or `arrays` before
  inspecting keys to skip scalars.

- **Breaking fix**. `fromjson` now decodes exactly one value. An empty
  string, extra values or an invalid second value fail before any output.
  Pass JSONL as regular input or use `split("\n")[] | select(length > 0) | fromjson`
  for a string containing complete lines. Signed `NaN` and `Infinity`
  spellings work inside JSON strings. Invalid numeric suffixes fail.

- **Breaking fix**. Each binding of a dynamic object pattern in `reduce`
  or `foreach` now receives the last update from the previous binding.
  A pattern with no bindings keeps the accumulator. Select one field
  explicitly to run a single update per row.

- `reduce` can append to an owned array when the step starts with
  `empty,`, avoiding a full copy per item. A local definition named
  `empty` still runs normally. See the [before and after measurements](docs/ai-benchmarks.md#appending-after-an-empty-branch).

- **Breaking fix**. `input` past the last record raises `"break"`
  (status 5 if uncaught). Use `inputs` to consume the remaining
  records, or `try input catch if . == "break" then empty else error end`
  for one optional read that preserves other failures.

- **Breaking fix**. Arithmetic and comparison operators now run the
  right operand first, including reads, errors and early stops.
  `[(1,2) + (10,20)]` yields `[11,12,21,22]`. Bind the left side
  explicitly as in `[(1,2) as $x | $x + (10,20)]` to retain the
  old order. Check [read and write behavior](docs/compatibility.md#failed-reads-in-products)
  before using `-i`. For unfinished JSON containers use `--json-errors`
  for machine-readable positions or match the new jq line and column.

- **Breaking fix**. `null | halt_error(7)` exits with status 7 without
  printing a message. Use `"null" | halt_error(7)` to print the literal
  text or provide a more specific reason.

- **Breaking safeguard**. A filter exceeding 256 active call, argument
  and recursive update frames, or 16,384 pending comma branches in one
  recursive invocation, raises a catchable error. Uncaught errors
  return status 5. Rewrite deep recursive queries as `reduce` or use
  tail calls that reuse a frame. This limit is specific to rjaq.

- `reduce` and `foreach` now reuse an unshared counter object for
  updates such as `.[$row.tool] += 1`. References to earlier values
  still see their original contents. The counter still grows with the
  number of distinct keys. Use a spillable group plan for a bounded
  working set. The [development measurements](docs/ai-benchmarks.md#updating-counters-in-a-fold)
  include a regression for direct assignment and a
  [follow-up comparison](docs/ai-benchmarks.md#keeping-direct-overwrites-in-a-fold)
  after restoring direct overwrites.

- **Breaking fix**. JSON object keys must be strings. Indexing with
  a number, boolean, null or array now reports a jq error, including
  in a dynamic counter. Use `.["0"]` for a numeric field name or
  `.[$key | tostring]` to choose a conversion. Use `?` to skip invalid
  lookups. Explicit XJON maps retain their typed keys.

- **Breaking fix**. Division with an incompatible operand names the two
  jq types and shows a short preview. Match a type with `type` or handle
  the error with `try` instead of parsing the old arithmetic message.
- **Breaking fix**. `reduce` now evaluates the initializer first, keeps
  only the last update per input and uses `null` after an empty update.
  `foreach` projects intermediate results while carrying the last one.
  An update error aborts the fold before its final output. Use `foreach`
  for intermediate values and return `.` to keep an accumulator
  unchanged. Each seed uses the original input and shares the `inputs`
  cursor. Save the source explicitly if it must be replayed.
- **Breaking fix**. With JSON input and standard output, an uncaught
  evaluation error ends only that record. Successful results before and
  after it remain visible. Check status 5 even when the last result looks
  valid. Read stderr one diagnostic at a time with `--json-errors` or use
  `try ... catch ...` to supply an explicit fallback. Plain evaluation
  errors now include jq-style locations. Malformed input still stops the
  reader and `-i` and `-o` discard a failing replacement.
- **Breaking fix**. JSON files share one `-s` array or one `-n` invocation.
  `input_filename` starts at `null` under `-n` and changes as `inputs` reads.
  An unterminated number cannot merge with the next file's first number.
  `-Rs` concatenates raw bytes. The grouping limit and statistics cover
  the joined stream. To keep per-file summaries, run
  `for f in a.jsonl b.jsonl; do rjaq -cs length "$f"; done`. The `-i` option
  still processes files separately. Use `-` for stdin, `./-` for a literal
  file name, and drop unwanted `-` arguments after `--args`.

- **Breaking fix**. JSON output, `tojson`, `@json` and interpolation emit
  `null` for NaN and the largest finite binary64 value with the matching
  sign for infinity. Use `isnan` or `isinfinite` before encoding to label
  these values. Spill files keep their original numeric representation.

- **Breaking fix**. `*`, `/` and `%` now have equal precedence and group
  from the left. `2 * 3 % 2` evaluates to `0`. Use `2 * (3 % 2)` for the
  previous result of `2`.

- **Breaking fix**. `%` truncates floating operands toward zero before
  taking the remainder. A divisor that truncates to zero raises an error.
  Use `try (. % $d) catch null` to handle such divisors, or
  `. - ((. / $d | trunc) * $d)` for fractional remainders with finite
  inputs and a nonzero divisor.

- **Breaking fix**. Dividing a number by zero, including `0/0`, raises a
  catchable error. An uncaught `1/0` exits 5. Use `try (1 / .) catch null`
  for a placeholder or `(1 / .)?` to skip invalid divisors. Exact small
  integer quotients print without a trailing `.0`.

- **Breaking fix**. Assigning beyond an array's end fills the intervening
  slots with `null`. For example, `[0] | .[2] = 2` returns `[0,null,2]`.
  Guard writes with `select(length > $i)` for nonnegative indices if the
  slot must already exist. A negative index must still refer to an existing
  slot. `fromstream` retains its separate limit on implicit nulls.

- **Breaking fix**. Path updates with `|=` keep the first replacement at
  each match and remove empty results together. On `[10,20,30,40]`,
  `(.[0],.[1]) |= empty` leaves `[30,40]`. Use `(.[0] |= empty) | (.[1] |= empty)`
  to visit a shifted array, or `[.[] | f]` to keep every output from `f`.

- **Breaking fix**. Assignments and `setpath` create missing or null object
  parents. `{} | .a.b = 1` now returns `{"a":{"b":1}}`. To require an existing
  object, guard the edit with `select(.a | type == "object")`. Pass paths to
  `getpath` and `setpath` as arrays, replacing object arguments with
  `[.[]]` if the intended order is the order of their values.

- **Breaking fix**. `del` and `delpaths` remove array positions together.
  `[1,2,3,4] | del(.[0,1])` now yields `[3,4]`. Repeated positions delete
  only once and deleting the root returns `null`. To delete from a shifted
  array explicitly, use `del(.[0]) | del(.[1])`.

- **Breaking change**. Remove the interactive `repl` filter and history
  writer. Run a single expression with `rjaq -n '1 + 2'` or save filters
  and use `rjaq -f query.jq data.json`. Existing `jaq-history` files are left
  untouched. A user-defined `repl` still works.

- **Breaking change**. Remove CBOR input, output, `fromcbor` and `tocbor`.
  Convert CBOR records to JSON Lines before querying them and convert back
  separately if needed. Use an explicit mapping for binary values or non-text
  keys. Replace `--from cbor` and `--to cbor`. Files named `.cbor` now use
  the JSON default. For the upgrade test, use `--case file-edit` in place
  of `--case cbor-edit`.

- **Breaking change**. XML input, output, `fromxml` and `toxml` have been
  removed. Convert XML to JSON before invoking rjaq, query the converted
  document with `rjaq -c '.' data.json`, then convert the result separately
  if needed. The `.xml` and `.xhtml` extensions now use the JSON default.
  Replace `--from xml` and `--to xml` in scripts before upgrading.
- **Breaking change for beta builds**. Remove `--threads` and the optional
  JSON worker pool. Drop `--threads N` from scripts, including `--threads 1`.
  Use `rjaq -c '.n' logs.jsonl` to read in order on one core. Read the
  top-level `plan` in `--explain` and stop checking `threads` or `max_workers`.
  The option now fails with status 2 before reading input. The grouping
  memory budget and spill options are unchanged.

- Benchmark plans now accept only jq, jaq, gojq, qj, sjq and DuckDB. Regenerate
  local plans without `--extra` and remove other entries from private path maps.
  Keep old comparisons with their original inputs and programs. See the
  [archive](docs/ai-benchmarks.md#choosing-comparison-tools).

- Only the README and user guide remain bilingual. Update links to other pages and `licenses/THIRD_PARTY_NOTICES.md` to use the English paths. Run `python3 scripts/check-readmes.py` without a refresh step. The merge queue now accepts competing additions to `CHANGELOG.md` alone.

- A [destructuring error in a product](docs/compatibility.md#destructuring-in-a-product)
  now waits for a matching result on the right. On `10`, `((. as [$a] | $a) + empty),42`
  prints `42` and succeeds. An empty right side may still consume input.
  On the same input, `try ((. as [$a] | $a) + empty) catch 9` now emits
  nothing. A successful `-i` or `-o` edit can empty the file even with
  `-e` status 4. To retain the old `9` here, use
  `try (. as [$a] | ($a + empty)) catch 9`. An uncaught failed read cancels
  the edit, including a read from the next generator item.

- An uncaught [failed read in a product](docs/compatibility.md#failed-reads-in-products)
  now cancels `-i` and `-o` even when the other operand is empty.
  Previously `(input + empty),42` could replace a file with `42` after a
  malformed record. An explicit `try` can still catch the failure and
  allow replacement. Earlier stdout stays visible.
  A matching `label` restores a failed read carried by a jump. An earlier
  `halt` still cancels the edit.

- A [`break` inside `try`](docs/compatibility.md#breaking-inside-try) now
  reaches the enclosing product. With an empty partner, the filter can
  continue to `42` where `-i` and `-o` previously wrote an empty file.
  Pairing can consume input. An uncaught read failure cancels the edit.

- A failed [dynamic key read](docs/compatibility.md#reading-a-dynamic-key) in
  `empty[input],42` now cancels `-i` and `-o` replacement. Malformed JSON
  exits 5 and a read error exits 2. An explicit catch can still allow replacement.

- On Linux x86-64, `rjaq --version` and small queries now start with a
  256 MiB [address space or data segment limit](docs/guide.md#start-under-a-process-memory-limit)
  applied separately. Rattle's generic tables have 192 MiB of space, down
  from 256 MiB. Filling the tables can still terminate the process.

- A [`break` on the left of `|=`](docs/compatibility.md#breaking-from-an-update-target)
  now keeps earlier output, skips the updater and exits the matching label.
  As in jaq 3.2.0, `try` lets the jump pass through.
  If the jump leaves no output for a single JSON file, `-i` or `-o` can
  empty the target even when `-e` returns 4.

- Release rehearsals now stage the binary, `SHA256SUMS` and `verification.zip` for publication. Update download scripts to use the archive and its `verification_sha256` digest, and remove any PDF steps.

- With `--no-spill`, grouped conditional counts can release unused sort
  slots. In the [three-key example](docs/ai-benchmarks.md#keeping-space-for-conditional-counts),
  raising the budget from 343 to 344 bytes now preserves the result.
  Shrinking a buffer can incur an extra allocation.

## [v0.19.0](https://github.com/Constantine3/rjaq/releases/tag/v0.19.0) · 2026-12-30

- On Linux, rjaq no longer aborts at startup if an environment variable
  has an invalid UTF-8 name or value. `$ENV` and `env` skip just that variable.
- With `--max-group-bytes`, grouped conditional counts can now reclaim the
  write buffer for spilled output. This fixes cases where raising the limit
  caused `group_budget_exceeded`.
  When both the input and spill directory are invalid, scripts should
  handle the first error reported. In the [five-key test](tests/spill.py),
  at 416–422 bytes rjaq now reaches the malformed last row and exits 5
  (`invalid_input`) before trying to spill. The previous release exited 2
  (`spill_io_error`) on the missing directory.
  With `--no-spill`, the [three-key example](https://github.com/Constantine3/rjaq/issues/686) still exits 5 at
  345–385 bytes. Its diagnostic changes from `spill_disabled` to
  `group_budget_exceeded`. At 72–271 bytes the change goes the other way.
  Handle both codes in scripts. At 64 KiB both versions succeed, but the peak
  grouping buffer reported by `--group-stats` grows from 1,107 to 2,336 bytes.
- On Linux, rjaq now reports invalid UTF-8 in a command-line argument
  as a usage error. It exits with status 2 before `-o` or `-i` can create
  or replace a file.
- YAML output now quotes the exact string scalars `<<` and `=` so readers that
  resolve legacy merge or value tags preserve them as strings. Longer strings
  such as `<<x` and `a=b` remain plain.
- XML file output now rejects repeated or misplaced DOCTYPE nodes before replacing
  or creating a destination. Standard output and `toxml` still allow fragments.
- With `--max-group-bytes` and `--raw-output0`, a NUL in a staged string
  no longer hides a grouped addition, field lookup or `--max-groups` error.
  These failures exit with status 5 without emitting the staged results.
  If grouping succeeds, the NUL still causes an output error with status 2
  unless `-a` escapes it.
- If reading a `.jq` dependency fails, `--json-errors` now identifies the
  resolved path of that dependency in `file`, including for nested imports.
- `lgamma` now handles tiny nonzero inputs of either sign accurately and
  keeps large finite results near the overflow boundary. This prevents
  `select(lgamma | isfinite)` from dropping those rows.
- Regular expressions now reject a leading plus in hexadecimal escapes
  such as `\x{+41}`. A failed substitution exits with status 5 and leaves
  the current `-i` or `-o` destination unchanged or absent.
- When writing XML with `-i` or `-o`, rjaq now accepts a declaration only
  at the start of the file. Repeated or misplaced declarations fail before
  file replacement or creation. Standard output and `toxml` still allow fragments.
- XML output validates declaration fields, requiring a `1.x` version first and
  accepting only optional UTF-8 `encoding` and `yes` or `no` `standalone`
  fields in that order. Invalid declarations fail before a file is replaced.
- If reading or parsing a JSON data import fails, `--json-errors` now
  identifies the resolved data file in `file`, including for nested imports.
- With `--max-group-bytes`, rjaq can now count attempts and successes together
  while keeping one key per group. The [two-key and public SWE examples](docs/ai-benchmarks.md#counting-outcomes-under-a-grouping-budget)
  now fit in 64 KiB with `--no-spill`. Many distinct keys can still require
  disk space. At 1 KiB the two-key example used more of the grouping budget.
  Without a budget, the high-cardinality input took longer when read by filename.
- `--from yaml-stream` can deliver a completed YAML document while the writer
  keeps the pipe open. In the [4,096-document test](docs/ai-benchmarks.md#reading-yaml-before-eof),
  peak RSS fell from 11,128 to 2,684 KiB and elapsed time rose from 18.65 to 24.29 ms.
  Earlier output survives a later input error. Large documents still need memory.
- Set [`--max-row-bytes N`](docs/scripting.md#limit-the-size-of-a-csv-or-tsv-record)
  to reject a CSV or TSV record as soon as it exceeds its byte budget,
  even when a query skips the large field. The default remains unlimited.
- CSV and TSV readers can skip large fields when counting columns with
  `length` or selecting one column such as `.[0]`. In the [16 MiB example](docs/ai-benchmarks.md#skipping-wide-csv-and-tsv-fields),
  peak RSS fell from 35,428 to 2,352 KiB. Returning a large value still needs
  memory, and reading the full CSV row took 58.23 ms instead of 55.01 ms.
- Slurped sums such as `map(.messages | length) | add` now validate each
  selected array without retaining its items. In the [wide-record test](docs/ai-benchmarks.md#summing-array-lengths-in-wide-records),
  peak RSS fell from 10,852 to 2,408 KiB. A small `question` sum took 2.63 ms
  instead of 2.51 ms. Ordinary evaluation can still retain the array.
- With `--max-group-bytes`, a direct `group_by(.status) | map(length)`
  can count repeated keys in memory. The [30,000-row example](docs/ai-benchmarks.md#counting-repeated-keys-under-a-grouping-budget)
  now succeeds with `--no-spill` at 64 KiB. More distinct keys can still
  require disk space. The nested control took 1.76% longer in this run.
- XML output escapes the closing sign in a literal `]]>` sequence in element
  text, including across adjacent values, so successful exports and edits stay
  well-formed. Attributes and explicit CDATA nodes keep their existing rules.
- XML file output rejects a second root element before replacing or creating
  the destination, including roots inside arrays or from separate inputs.
  Standard output and `toxml` still accept XML fragments.
- XML file output rejects character data outside the root element before
  replacing or creating the destination. XML whitespace around one root stays
  valid, while standard output and `toxml` still accept fragments.
- XML output escapes bare `&` signs or malformed references in element text and
  attributes while preserving complete entity and valid character references.
  This prevents a bare ampersand from corrupting successful exports and edits.
- XML output rejects a declaration that specifies an encoding other than
  `UTF-8` (case-insensitive) before replacing a file. Filters can correct the
  declaration first. Ordinary element attributes named `encoding` are unchanged.
- XML output writes literal `<` signs in element text as `&lt;`, while keeping
  existing entity references intact. This prevents successful exports and
  in-place edits from producing malformed XML.
- For an unambiguous local date array, `strflocaltime` now uses the offset
  at the matching instant. Near clock changes, `%s`, `%z` and `%Z` now agree
  with numeric input. Repeated and missing local times keep their previous behavior.
- `localtime` and `strflocaltime` use binary search for recorded time zone
  transitions. In the [New York spring change test](docs/ai-benchmarks.md#looking-up-time-zone-transitions),
  the pipeline took 12.0% and 11.9% less time. Some cases took longer and
  median peak RSS rose by up to 64 KiB.
- `strptime` keeps the ISO week year (`%G` or `%g`) separate from the calendar
  year when parsing `%V`. Dates near New Year now round-trip in either field
  order, including dates in a valid week 53. A full calendar year also
  disambiguates the century of a two-digit ISO year.

- When an inline filter or a filter passed to `-f` has a syntax error in its
  header, `--json-errors` now reports the zero-based UTF-8 `byte` offset
  from the start of the filter.
- `has` and `in` avoid copying matched object fields, map values and array
  items. A 64 MiB hit saved about 64 MiB of peak memory. Some small hits,
  misses and general controls ran slower. See the
  [paired measurements and regressions](docs/ai-benchmarks.md#checking-for-keys-and-indices).

## [v0.18.0](https://github.com/Constantine3/rjaq/releases/tag/v0.18.0) · 2026-12-27

- JSON sequence recovery now resets unfinished `fromstream` values when a live
  `inputs` event source is followed by one or more identity pipes.
- JSON sequence recovery now follows zero-argument local aliases that resolve
  lexically to the live `inputs` event producer, including through
  `truncate_stream`. Recursive aliases, shadowed built-ins and constructed
  event streams keep their previous behavior.
- YAML collections now quote strings containing a question mark or starting
  with a colon. Flow collections also quote internal colons, including those
  in URLs, so readers preserve the original keys and values. Root strings
  keep their spelling.
- YAML output now quotes and escapes tabs inside string keys and values, so
  readers that reject tabs in plain scalars can load exported and edited files.
- YAML reads `0x-1` and `0o-1` as distinct string keys, so an in-place
  edit preserves both entries. A sign directly after `0x`, `0o` or `0b`
  now keeps a plain YAML scalar as text and causes a TOML input error.
- XML input and `fromxml` reject duplicate attribute names on one element.
  This prevents an edit from silently keeping only the last value, as jaq
  currently does. Different elements can still reuse an attribute name.
- TOML file writes with `-o` (including inferred `.toml` output) or
  `--to toml -i` stop at a second result for the same file and leave that
  destination untouched. This prevents keys from changing tables or
  appearing twice. Earlier in-place edits stand. Output to stdout and
  `totoml` are unchanged.
- CLI exports with `--to toml` now reject integers outside the signed
  64-bit range and decimals that overflow binary64, preserving existing
  files on failed `-o` or `-i` writes. Explicit TOML `inf` and `nan` still
  work. Scripts using `totoml` can still catch range errors at `fromtoml`.
- TSV input preserves a final unpaired backslash when the last record has no
  newline, keeping the field's bytes and string type during file edits.
- YAML keeps an attached `#` in plain strings, so keys such as `+1#x` and
  `+1#y` survive a read or an in-place edit. In `12 # note` the space
  still separates the number from the comment.
- With `--json-errors`, a failed `--rawfile` or `--slurpfile` binding
  now reports its original path in `file`, including for invalid JSON.
- Run `--capabilities` alone to list long options as JSON.
  Combining it with another option or a filter returns 2. See the
  [script example and fallback for older builds](docs/scripting.md).
- `strptime` keeps literal percent signs separate from date and time
  directives. With the format `%F %%F`, a mismatched suffix such as
  `%Y-12-31` now raises an error and leaves the parsed date intact.
- CBOR output encodes malformed raw strings inside map keys as byte strings,
  preserving distinct keys instead of replacing each invalid sequence with
  the same text. Valid text and raw strings outside keys are unchanged.
- XML output writes a literal `<` in attribute values as `&lt;` and keeps
  existing entity references intact. Reading the attribute preserves `&lt;`.
- `toxml` and `--to xml` reject invalid element and attribute names,
  including those in nested elements. An edit that would write an invalid
  name leaves the original file and any existing destination intact.
- XML output checks the full processing instruction target and `DOCTYPE`
  name before writing. This keeps part of a name from becoming content or
  an internal subset. Only processing instruction targets reject the exact
  name `xml` in any ASCII case.
- With `--json-errors`, catching an input error now discards its location
  and `invalid_input` code. A later evaluation error with the same message
  keeps its own category.
- `--help` now explains that `-n` runs once per file and `-s` keeps a TOML
  document as an object. Input handling is unchanged.
- Compare option inventories across builds with the same version using
  [`tests/upgrade.py --discovery`](docs/scripting.md). The first inventory
  counts as one addition. Losing an option fails the comparison.
  Keep `discovery.json` private. Failed probes can include file names,
  small file contents and evidence of reads from standard input.
- The pinned upstream runner now rejects duplicate JSON fields, non-standard
  numeric constants and non-boolean pass flags in its raw per-case log before
  aggregating results, so a failed case cannot be overwritten as successful.
- Record read failures now return 2 with category `io` for CSV, TSV, logfmt,
  CBOR and reads through `input` or `inputs`. Malformed records still return 5.
  See the [upgrade check](docs/scripting.md).
- When a write to `-o` fails during evaluation, `--json-errors` now names
  the output path exactly as supplied. Plain error messages are unchanged.
- A failed `input` or `inputs` while choosing a path with `//` now stops
  the edit. This prevents an empty replacement after an uncaught read
  error in `path`, `=` or `|=`. See the [upgrade notes](docs/scripting.md).
- [Filtered sums with a top-level flag](docs/ai-benchmarks.md#filtered-sums-over-nested-fields)
  skip unrelated fields along a fixed object path. With a 64 MiB sibling,
  median peak RSS fell from 68,164 to 2,720 KiB for a match and from
  68,032 to 2,656 KiB for a rejection in the first run. The unfiltered
  control took 0.03% and 10.46% longer in two runs.
- With `-s`, `map(.usage.total_tokens // 0) | add // 0` and `map(.n) | add // 0`
  now stream fixed string-key paths. Empty input still returns zero. On
  65,536 rows the first query used about 2.67 MiB of peak memory, down from
  114 MiB. Sorting took 4–6% longer in the two general runs and less time
  in a separate check. Copying used up to 0.125 MiB more. See the
  [measurements and controls](docs/ai-benchmarks.md#streaming-slurped-add-with-a-default).
- Fixed-path `--stream` and `--stream-errors` filters can validate unrelated
  containers without constructing their inner event paths. With 100,000
  unrelated objects, the fixed query took 51.51% less time. The suffix
  and all-match controls took 0.49% and 2.30% longer. Median peak RSS for
  ordinary evaluation rose from 2.648 to 2.715 MiB. See the
  [subtree measurements](docs/ai-benchmarks.md#pruning-disjoint-event-subtrees).
- [A fixed index after `select`](docs/ai-benchmarks.md#fixed-array-indexes-after-select)
  can skip unused array fields when the flag is separate. With 64 MiB of
  unused content, median peak RSS fell from 68,152 to 2,572 KiB for a
  match and from 68,020 to 2,444 KiB for a rejection in the first run.
  On short records `select(.ok)` took 14.31% and 2.75% longer in two runs.
- [Indexed paths with defaults](docs/ai-benchmarks.md#indexed-paths-with-defaults)
  such as `.messages[0].usage.total_tokens // 0` now skip unrelated data
  while validating the full record. The built-in `empty` also works as a fallback.
  With 64 MiB of message content, median peak RSS fell from 66.641 to
  2.469 MiB. The plain path control took 6.07% longer on the same host.
- [Indexed summaries with a scalar default](docs/ai-benchmarks.md#scalar-defaults-in-indexed-summaries)
  can skip a wide sibling of `usage`. At 64 MiB, median peak RSS fell
  from 68,156 to 2,652 KiB in the first run. The plain summary took
  4.21% and 4.58% longer in two runs. Fields inside `usage` can still
  contribute to the peak.
  With both `.messages` and an indexed default, both field orders now
  keep the summary plan. For a 64 MiB unrelated top-level field,
  first-run median peak RSS fell from 68,076 and 68,072 KiB on the first patch
  to 2,600 and 2,604 KiB after the [projection fix](docs/ai-benchmarks.md#keeping-the-array-and-an-indexed-default).
- With `-n`, `reduce inputs as $r (0; . + ($r.usage.total_tokens // 0))`
  now sums a [nested counter](docs/ai-benchmarks.md#summing-nested-counters)
  in one pass. On 65,536 JSONL rows, median peak RSS fell from 111.973 to
  4.836 MiB. The two runs took 19.17% and 14.10% less time. The single-key
  and explicit `if` controls took 6.85% and 13.49% longer in the first run.
  Both were slightly faster in the repeat.
- If the first `input` in `reduce` or `foreach` fails, an empty initializer
  no longer hides the error. This protects files edited with `-i` or `-o`.
- [Grouped sums with one key and a fixed object path](docs/ai-benchmarks.md#grouped-sums-with-a-fixed-object-path)
  skip unrelated fields before charging the group budget. All three
  layouts peaked at 942 of 4,096 bytes. A tight `--no-spill` budget can
  now report `spill_disabled` when individual rows fit but the buffer fills.
  The short case took 1.10% longer in one run and 6.60% less in the other.
- Grouped `add` now reports an incompatible operand as an evaluation
  error even after staging an array or string prefix. In that case the
  message uses type names and no longer reports `group_budget_exceeded`.
- XML round trips preserve quoted `SYSTEM` and `PUBLIC` identifiers.
  The `doctype.external` string now includes the quotes. Supply them in
  [constructed values](docs/guide.md) too. Unquoted identifiers fail on output.
- XML output rejects comment, CDATA and processing-instruction contents that
  contain their closing delimiters, preventing edits from changing the node tree.
- `toxml` and `--to xml` reject characters outside the XML 1.0 character set,
  including in quoted `DOCTYPE` identifiers and internal subsets. Failed edits
  leave existing files intact.
- XML reads keep the full `DOCTYPE` internal subset when a comment, processing
  instruction or quoted declaration contains `]` or `]>`. Earlier builds
  could return a truncated first node and fail to read the following root.
- [Division of very large integers](docs/guide.md) keeps finite fractions
  even if an operand would overflow binary64. The extra precision costs
  time for inputs with 309 or more digits. In the [local check](docs/ai-benchmarks.md#wide-integer-division),
  6,000 wide records took about 42 ms longer. Median peak RSS rose by
  40 KiB for both small and wide inputs.
- [Release verification](docs/guide.md) now checks the option counts and
  digests in `upgrade.json` when sealing and repacking later candidates.
  The 0.17.0 archive keeps its original 22 cases.
- [Release verification](docs/guide.md) rejects unquoted `NaN`, `Infinity` and
  `-Infinity` in upstream and performance JSONL reports on sealing and repacking.
- [Installation checks](docs/guide.md) verify the option inventory after a
  direct install, a fresh Homebrew install and each step of an upgrade.
  A failed replay clears the local rehearsal receipt.
- Release checks read upstream and performance JSONL as UTF-8 without a
  byte order mark. Only LF ends a record. CRLF and a final record without
  a trailing newline still work.
- For syntax errors in imported module headers, `--json-errors` reports
  the failing module in `file` and its full-source UTF-8 offset in `byte`.
- New `verification.zip` archives include both languages of the third-party
  notices. Repacking an extracted archive now rejects missing or altered
  license files and notices.
- YAML output quotes keys and strings containing U+FEFF so a data character
  cannot be mistaken for a byte order mark or expose a document marker.
- YAML output now escapes U+0080–U+0084, U+0086–U+009F, U+FFFE and U+FFFF
  in keys and strings, including text that already needs quotes. Other YAML
  readers can now read these values after an export or in-place edit.
- YAML output now writes `\u0085`, `\u2028` and `\u2029` in double-quoted
  keys and strings. This changes the exported bytes so readers that treat
  these characters as line breaks preserve distinct keys and values.
  Block output also uses an explicit key when its spelling exceeds 1,024
  UTF-16 units, so readers using those offsets can read long keys with emoji.
- YAML output with `--tab` or `--indent 0` uses flow style to keep nested
  mappings and sequences valid, including when the output filename selects
  YAML. JSON output still honors `--tab`.
- `--stream` and `--stream-errors` can skip unrelated strings when testing
  a fixed path component such as `.[0][0]` or `.[0][-2]`. In the 64 MiB
  message example, median peak RSS fell from 66.836 to 2.461 MiB. The
  unchanged control queries took 0.56% to 8.72% longer in this run.
  See the [event measurements](docs/ai-benchmarks.md#signed-components-of-event-paths).
- With `--seq --stream`, `fromstream(inputs)` and the [row filter](docs/guide.md)
  drop unfinished values on recovery so fields from damaged records cannot
  change the next result or its exit status.
- YAML reads a mapping or sequence following a standalone root anchor as
  a collection. An identity edit now preserves its structure.
- Multiline plain YAML roots keep continuation text such as `|` or `[x`.
  Both `!!str` and `!<tag:yaml.org,2002:str>` preserve string values.
  A second tag is rejected. A root anchor beside the string tag is
  treated as a property in either order.
  An invalid first character, a mapping separator on a continuation,
  extra content after a comment or non-comment text after a document
  end marker now fails before an edit can replace or create a file.
- The documentation now uses the rjaq logo. All [benchmark charts](docs/ai-benchmarks.md#stable-releases)
  highlight rjaq in terracotta and label each tool's measurements in light and dark modes.
- A YAML scalar or flow collection can start farther left than its
  standalone root anchor, including after a comment or blank line.
  Explicit string tags preserve the type in either order with a root
  anchor. Duplicate tags, invalid tagged scalars, misplaced directives, invalid
  flow members and trailing text after the document end marker stop an
  edit before it can replace or create a file.

## [v0.17.0](https://github.com/Constantine3/rjaq/releases/tag/v0.17.0) · 2026-12-25

- Use `--check` to validate a query and `--explain` to inspect the selected
  input plan before connecting a producer. Both may read filter files,
  modules and bindings. They cannot predict data errors or peak memory.
- `--json-errors` adds 7 [diagnostic codes](docs/guide.md). Per-file
  `--group-stats` now reports the plan, inputs, first-stage groups and
  output values. Keep accepting missing fields from 0.16.0. See the
  [upgrade examples](docs/scripting.md) and [CLI tests](tests/agent_cli.py).
- [Planner contracts](src/planner.rt) check eligibility and rejection of
  unsupported limits given the recognized first stage. Pipeline recognition,
  actual disk usage and results on arbitrary data remain outside that proof.

The [Agent CLI comparison and raw samples](docs/ai-benchmarks.md#agent-cli-integration-on-bd1c4a1)
cover development build `bd1c4a1` and the Linux x86-64 release. Both print
`rjaq 0.16.0`. The measurements come from one host.

- Across 6 general queries, the development build took 0.02% to 8.90% longer
  at the median. Peak RSS increased by at most 0.113 MiB.
- On that build, enabling `--group-stats` added 0.231 ms to the median
  in-memory run and reduced the median by 0.506 ms when spilling to disk.

## [v0.16.0](https://github.com/Constantine3/rjaq/releases/tag/v0.16.0) · 2026-12-25

Upgrade directly from v0.15.1. This release combines the grouping and wide
output improvements with new jq filters and ASCII output.

### Filters and output

- Use `builtins` to list available `name/arity` signatures. `IN/1` and `IN/2`
  stop at the first match and propagate errors reached before it.
- `INDEX` converts keys to strings and keeps the last row for each key.
  `JOIN` requires string keys, so use `tostring` for numeric IDs. `JOIN/2`
  collects results in an array. `JOIN/3` and `JOIN/4` stream results.
- `format(name)` selects a formatter at runtime. The `html`, `sh` and `csv`
  formatters preserve embedded NULs. jq 1.8.2 replaces them with the two
  characters `\0`.
- `-a` or `--ascii-output` escapes non-ASCII characters in JSON keys and
  strings. Strings stay quoted even with `-r` or `-j`. Only JSON, `raw`
  and `raw0` output are supported with this flag. See the
  [guide](docs/guide.md) and [CLI tests](tests/agent_cli.py).

### Grouping and wide outputs

- Without a group budget, a non-integer result in grouped `min_by` or
  `max_by` now changes storage for [at most 256 groups](docs/ai-benchmarks.md#mixed-winners-in-grouped-logs).
  This saves memory when exceptions are rare. Dense decimal data can take longer.
- [Wide summaries](docs/ai-benchmarks.md#wide-summary-objects) now look up
  aggregates by output position. In a [materialized `map`](docs/ai-benchmarks.md#literal-fields-in-materialized-map),
  fixed paths such as `.x.y` and `.x["y"]` share the same optimized projection.

The [44-query upgrade comparison](docs/ai-benchmarks.md#upgrade-measurements-for-group-and-projection-queries)
found identical output from both Linux x86-64 releases. Compared with v0.15.1, median results over 7 runs showed these changes.

- With 400,000 groups and one decimal winner, peak RSS fell from 45.602 to
  18.164 MiB. With integers only, time rose 2.1% and peak RSS rose 0.3%.
- Repeating a length calculation across 2,048 fields took 78.7% less time.
  Reading 64 fields with bracket paths took 79.8% less time. At 16 and 32
  fields, peak RSS rose by up to 0.3%. Dynamic lookup took 2.7% longer.

### Project and distribution

- rjaq now ships under the [MIT license](LICENSE). `verification.zip`
  includes the license and [third-party notices](THIRD_PARTY_NOTICES.md).
- Added a [contribution guide](CONTRIBUTING.md), [issue forms](https://github.com/Constantine3/rjaq/issues/new/choose)
  and [private reporting instructions](SECURITY.md) for security concerns.
- [Pull requests](.github/workflows/ci.yml) must pass `checks` and `core`
  before merging into `main`. These jobs build rjaq with Rattle proof checks
  and run native, CLI, streaming and differential tests.

## [v0.15.1](https://github.com/Constantine3/rjaq/releases/tag/v0.15.1) · 2026-12-25

- **Upgrade from v0.15.0 if you generate wide objects.** After a pipe or a
  local identity filter, constructing thousands of fields could exhaust
  the stack and exit without output. [#98](https://github.com/Constantine3/rjaq/pull/98)
  fixes this for literal keys with recognized single-result expressions.
- [Regression tests](tests/agent_cli.py) cover 1,024 and 2,048 fields.
  Computed keys and expressions that produce multiple results still use recursion.

## [v0.15.0](https://github.com/Constantine3/rjaq/releases/tag/v0.15.0) · 2026-12-25

- **On v0.14.0, use `-i` alone for in-place edits.** Combining it with `-o`
  could empty an input file named as the output. On a path conflict, v0.15.0
  exits with status 2 before rewriting any file. A later write failure still
  leaves earlier replacements in place.
- Added `trimstr` and `totype`. An output file named exactly `.csv` now defaults
  to JSON. A name like `.data.csv` still selects CSV.
- With `--json-errors`, output failures identify the destination and filter syntax errors in
  imported modules include the module path and byte offset.

### Streaming log queries

These changes shipped in v0.15.0. The [development builds](docs/ai-benchmarks.md#input-planner-integration)
used for the measurements still printed `0.14.0`.

- [Fixed paths](docs/ai-benchmarks.md#fixed-object-paths), [fields with defaults](docs/ai-benchmarks.md#fixed-fields-with-defaults)
  and [nested fields in `select`](docs/ai-benchmarks.md#nested-fields-in-select) can skip large prompt values.
  With a 32 MiB prompt, the nested selection used 2.066 MiB peak RSS, down from 34.312 MiB.
  The `reduce inputs` control took 7.49% longer.
- [Array sums](docs/ai-benchmarks.md#streaming-map-and-add) can stream through parentheses or an identity step.
  [Summing optional counters](docs/ai-benchmarks.md#summing-optional-counters) across 65,536 JSONL records
  used 4.602 MiB peak RSS, down from 93.844 MiB. Integer addition took 2.18% longer in the control.
- [Counting distinct groups](docs/ai-benchmarks.md#counting-distinct-groups) with an identity step
  used 6.094 MiB peak RSS for 200,000 rows. General controls took 0.52% to 7.16% longer.
  [Explicit group limits](docs/ai-benchmarks.md#explicit-group-limits) still require a supported filter shape.

## Earlier releases

### 2026-12-23

- [v0.14.0](https://github.com/Constantine3/rjaq/releases/tag/v0.14.0) added `tostream`, `fromstream`, `truncate_stream` and JSON text sequences with `--seq`.
  The [release benchmarks](docs/ai-benchmarks.md#stable-releases) cover 45 queries against jq and jaq.
- [v0.13.0](https://github.com/Constantine3/rjaq/releases/tag/v0.13.0) added `--jsonargs`, `--unbuffered` and `--json-errors` for scripts.
- [v0.12.0](https://github.com/Constantine3/rjaq/releases/tag/v0.12.0) reduced nested group writes and processed retries by run and spans by trace.
  On [2,048 traces](docs/ai-benchmarks.md#trace-count-and-trace-size), peak RSS fell below 6 MiB for both queries.
  Temporary writes rose 14.5% for retries and 11.7% for span links.
  [Nested counts sped up, while regrouping slowed down](docs/ai-benchmarks.md#two-binary-comparison).

### 2026-12-20

- [v0.11.0](https://github.com/Constantine3/rjaq/releases/tag/v0.11.0) streamed token usage and MCP summaries under a grouping budget.
- [v0.10.0](https://github.com/Constantine3/rjaq/releases/tag/v0.10.0) extended the budget to later grouping stages and added `--group-stats`.
- [v0.9.0](https://github.com/Constantine3/rjaq/releases/tag/v0.9.0) shared a budget across nested sorts and buffered JSON output.
- [v0.8.0](https://github.com/Constantine3/rjaq/releases/tag/v0.8.0) sped up disk merges and added separate limits for nested groups and output.
- [v0.7.0](https://github.com/Constantine3/rjaq/releases/tag/v0.7.0) added `--max-group-bytes`, `--spill-dir` and `--no-spill`.
- [v0.6.0](https://github.com/Constantine3/rjaq/releases/tag/v0.6.0) compacted group indexes for out-of-order snapshots.
- [v0.5.0](https://github.com/Constantine3/rjaq/releases/tag/v0.5.0) streamed long strings and grouped `max_by` and `min_by` queries.
- [v0.4.0](https://github.com/Constantine3/rjaq/releases/tag/v0.4.0) combined multiple statistics over an array in one pass.
- [v0.3.0](https://github.com/Constantine3/rjaq/releases/tag/v0.3.0) let fixed projections after `select` read just the predicate and output fields.
- [v0.2.0](https://github.com/Constantine3/rjaq/releases/tag/v0.2.0) added `sum` and incremental aggregation for arrays and JSONL.
- [v0.1.0](https://github.com/Constantine3/rjaq/releases/tag/v0.1.0) shipped the first prebuilt Linux x86-64 executable.
