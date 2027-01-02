# Delimited columns

[Benchmark history](../ai-benchmarks.md)

## Skipping wide CSV and TSV fields

On 2026-12-28 we selected a numeric ID next to a 16 MiB field.
With `rjaq --from csv -c '.[0]'`, median peak RSS fell from 35,428 to 2,352 KiB.
TSV showed the same drop. Selecting the large field still used 35,376 KiB.
Reading the entire CSV row took 58.23 ms instead of 55.01 ms.

The new scanner counts columns with the built-in `length` or returns a single
mandatory column at a literal nonnegative integer index. It consumes the whole logical record
before emitting a result. It retains only the selected field across buffer refills.
Negative and computed indices, optional lookups, slices, slurping and a redefined `length`
keep their previous paths. Format inference, raw byte handling and type conversion still apply.

[Original and first build](../benchmarks/delimited-projection/measure/builds.json) · [Final build](../benchmarks/delimited-projection/extras/span-build.json) · [Three-build plan](../benchmarks/delimited-projection/spans/manifest.json) · [Raw observations](../benchmarks/delimited-projection/spans/samples.jsonl) · [Medians](../benchmarks/delimited-projection/spans/summary.json)

**Three development builds**

`6cca5774` reads the full row. `3d78ab9d` scans one byte at a time. `d64a3deb`
scans runs of ordinary bytes together. It stops for quotes, escapes and delimiters.
The parser still handles a pending quote, backslash or carriage return across reads.
All 240 commands on 20 inputs passed, including 1,680 individual observations.

We ran one command at a time, offline, on 8 physical cores of an AMD EPYC 9K65 with Linux x86-64 and AVX2.
Each command had an untimed preflight, 1 warm-up and 5 measured rounds in shuffled order (seed 617 plus round).
Each cell shows separate medians for elapsed time in ms from `time.perf_counter_ns()` and peak RSS in KiB from GNU time.
Times include process startup. Every command wrote to regular files and had 120 seconds, 4 GiB RSS
and 16 GiB of virtual address space. A dash means no timing passed all of the required checks.

The example puts the ID `7` first and uses a plain field of 16 MiB.
The other inputs move the ID to column `1` or replace `csv` with `tsv` and the comma with a tab.
The 4 routes count columns, select the ID, select the padding and return the full row.

```sh
python3 -EB -c 'import sys; sys.stdout.buffer.write(b"7," + b"x" * 16777216 + b"\n")' > data.csv
rjaq --from csv -c length < data.csv
rjaq --from csv -c '.[0]' < data.csv
rjaq --from csv -c '.[1]' < data.csv
rjaq --from csv -c . < data.csv
```

The plain cases use 64 KiB, 2 MiB and 16 MiB of ASCII padding. The extra cases
use 64 KiB and 2 MiB. They add a comma, a doubled quote and an embedded CRLF
inside a quoted CSV field or escaped tab and newline in TSV. They end in CRLF.
In all 16 small-output comparisons, growing the padding from 64 KiB to 2 MiB
added 0 KiB to the final build’s median peak RSS. The target was at most 1 MiB.

**CSV**

| Field | Padding | ID index | Query | Original | Byte scan | Span scan |
| --- | --- | --- | --- | --- | --- | --- |
| Plain | 64 KiB | 0 | Count | 2.63 / 2936 | 2.81 / 2352 | 2.41 / 2352 |
| Plain | 64 KiB | 0 | ID | 2.55 / 2660 | 2.73 / 2352 | 2.46 / 2352 |
| Plain | 64 KiB | 0 | Large | 2.55 / 2660 | 2.76 / 2608 | 2.69 / 2608 |
| Plain | 64 KiB | 0 | Full row | 2.69 / 2660 | 2.76 / 2608 | 2.52 / 2608 |
| Plain | 64 KiB | 1 | Count | 2.80 / 2936 | 2.62 / 2352 | 2.41 / 2352 |
| Plain | 64 KiB | 1 | ID | 2.96 / 2660 | 2.70 / 2352 | 2.55 / 2352 |
| Plain | 64 KiB | 1 | Large | 2.68 / 2660 | 2.82 / 2608 | 2.51 / 2608 |
| Plain | 64 KiB | 1 | Full row | 2.82 / 2660 | 2.64 / 2608 | 2.80 / 2608 |
| Plain | 2 MiB | 0 | Count | 7.62 / 7032 | 8.65 / 2352 | 3.26 / 2352 |
| Plain | 2 MiB | 0 | ID | 7.59 / 6756 | 9.14 / 2352 | 3.19 / 2352 |
| Plain | 2 MiB | 0 | Large | 8.80 / 6756 | 11.69 / 6704 | 5.46 / 6704 |
| Plain | 2 MiB | 0 | Full row | 8.77 / 6756 | 8.39 / 6704 | 8.91 / 6704 |
| Plain | 2 MiB | 1 | Count | 7.44 / 7032 | 8.68 / 2352 | 3.14 / 2352 |
| Plain | 2 MiB | 1 | ID | 7.20 / 6756 | 8.65 / 2352 | 3.20 / 2352 |
| Plain | 2 MiB | 1 | Large | 8.59 / 6756 | 11.44 / 6704 | 5.55 / 6704 |
| Plain | 2 MiB | 1 | Full row | 8.54 / 6756 | 8.29 / 6704 | 8.71 / 6704 |
| Plain | 16 MiB | 0 | Count | 40.40 / 35704 | 51.62 / 2352 | 9.22 / 2352 |
| Plain | 16 MiB | 0 | ID | 40.71 / 35428 | 55.43 / 2352 | 8.99 / 2352 |
| Plain | 16 MiB | 0 | Large | 54.83 / 51812 | 73.80 / 35376 | 27.39 / 35376 |
| Plain | 16 MiB | 0 | Full row | 55.01 / 51812 | 56.20 / 51760 | 58.23 / 51760 |
| Plain | 16 MiB | 1 | Count | 40.96 / 35704 | 51.36 / 2352 | 9.08 / 2352 |
| Plain | 16 MiB | 1 | ID | 40.94 / 35428 | 51.58 / 2352 | 9.22 / 2352 |
| Plain | 16 MiB | 1 | Large | 55.64 / 51812 | 73.77 / 35376 | 26.56 / 35376 |
| Plain | 16 MiB | 1 | Full row | 54.83 / 51812 | 54.24 / 51760 | 57.75 / 51760 |
| Escaped | 64 KiB | 0 | Count | 2.68 / 2936 | 2.73 / 2352 | 2.37 / 2352 |
| Escaped | 64 KiB | 0 | ID | 2.74 / 2660 | 2.56 / 2352 | 2.62 / 2352 |
| Escaped | 64 KiB | 0 | Large | 2.81 / 2660 | 2.63 / 2608 | 2.50 / 2608 |
| Escaped | 64 KiB | 0 | Full row | 2.82 / 2660 | 2.81 / 2608 | 2.63 / 2608 |
| Escaped | 64 KiB | 1 | Count | 2.82 / 2936 | 2.71 / 2352 | 2.37 / 2352 |
| Escaped | 64 KiB | 1 | ID | 2.67 / 2660 | 2.43 / 2352 | 2.50 / 2352 |
| Escaped | 64 KiB | 1 | Large | 2.79 / 2660 | 2.81 / 2608 | 2.56 / 2608 |
| Escaped | 64 KiB | 1 | Full row | 2.68 / 2660 | 2.59 / 2608 | 2.64 / 2608 |
| Escaped | 2 MiB | 0 | Count | 4.44 / 7032 | 7.44 / 2352 | 2.97 / 2352 |
| Escaped | 2 MiB | 0 | ID | 4.47 / 6756 | 8.07 / 2352 | 3.25 / 2352 |
| Escaped | 2 MiB | 0 | Large | 5.26 / 6756 | 10.66 / 6704 | 5.59 / 6704 |
| Escaped | 2 MiB | 0 | Full row | 5.47 / 6756 | 5.24 / 6704 | 5.33 / 6704 |
| Escaped | 2 MiB | 1 | Count | 4.53 / 7032 | 6.96 / 2352 | 3.32 / 2352 |
| Escaped | 2 MiB | 1 | ID | 4.38 / 6756 | 7.05 / 2352 | 3.35 / 2352 |
| Escaped | 2 MiB | 1 | Large | 5.32 / 6756 | 10.44 / 6704 | 5.56 / 6704 |
| Escaped | 2 MiB | 1 | Full row | 5.33 / 6756 | 5.56 / 6704 | 5.49 / 6704 |

**TSV**

| Field | Padding | ID index | Query | Original | Byte scan | Span scan |
| --- | --- | --- | --- | --- | --- | --- |
| Plain | 64 KiB | 0 | Count | 2.60 / 2936 | 2.46 / 2352 | 2.40 / 2352 |
| Plain | 64 KiB | 0 | ID | 2.40 / 2660 | 2.64 / 2352 | 2.33 / 2352 |
| Plain | 64 KiB | 0 | Large | 2.67 / 2660 | 2.73 / 2608 | 2.51 / 2608 |
| Plain | 64 KiB | 0 | Full row | 2.58 / 2660 | 2.70 / 2608 | 2.75 / 2608 |
| Plain | 64 KiB | 1 | Count | 2.68 / 2936 | 2.66 / 2352 | 2.60 / 2352 |
| Plain | 64 KiB | 1 | ID | 2.43 / 2660 | 2.57 / 2352 | 2.40 / 2352 |
| Plain | 64 KiB | 1 | Large | 2.68 / 2660 | 2.76 / 2608 | 2.42 / 2608 |
| Plain | 64 KiB | 1 | Full row | 2.82 / 2660 | 2.67 / 2608 | 2.64 / 2608 |
| Plain | 2 MiB | 0 | Count | 4.33 / 7032 | 8.39 / 2352 | 3.15 / 2352 |
| Plain | 2 MiB | 0 | ID | 4.35 / 6756 | 8.69 / 2352 | 2.97 / 2352 |
| Plain | 2 MiB | 0 | Large | 5.53 / 6756 | 11.70 / 6704 | 5.43 / 6704 |
| Plain | 2 MiB | 0 | Full row | 5.48 / 6756 | 5.22 / 6704 | 5.33 / 6704 |
| Plain | 2 MiB | 1 | Count | 4.46 / 7032 | 8.41 / 2352 | 3.27 / 2352 |
| Plain | 2 MiB | 1 | ID | 4.26 / 6756 | 8.27 / 2352 | 3.20 / 2352 |
| Plain | 2 MiB | 1 | Large | 5.33 / 6756 | 11.41 / 6704 | 5.39 / 6704 |
| Plain | 2 MiB | 1 | Full row | 5.32 / 6756 | 5.47 / 6704 | 5.08 / 6704 |
| Plain | 16 MiB | 0 | Count | 17.02 / 35704 | 49.43 / 2352 | 8.56 / 2352 |
| Plain | 16 MiB | 0 | ID | 17.02 / 35428 | 51.28 / 2352 | 8.74 / 2352 |
| Plain | 16 MiB | 0 | Large | 31.36 / 51812 | 74.57 / 35376 | 26.63 / 35376 |
| Plain | 16 MiB | 0 | Full row | 30.82 / 51812 | 30.92 / 51760 | 32.28 / 51760 |
| Plain | 16 MiB | 1 | Count | 16.60 / 35704 | 49.02 / 2352 | 8.78 / 2352 |
| Plain | 16 MiB | 1 | ID | 16.41 / 35428 | 48.39 / 2352 | 8.56 / 2352 |
| Plain | 16 MiB | 1 | Large | 31.01 / 51812 | 73.72 / 35376 | 26.17 / 35376 |
| Plain | 16 MiB | 1 | Full row | 31.42 / 51812 | 30.36 / 51760 | 30.56 / 51760 |
| Escaped | 64 KiB | 0 | Count | 2.69 / 2936 | 2.64 / 2352 | 2.41 / 2352 |
| Escaped | 64 KiB | 0 | ID | 2.61 / 2660 | 2.54 / 2352 | 2.56 / 2352 |
| Escaped | 64 KiB | 0 | Large | 2.80 / 2660 | 2.82 / 2608 | 2.84 / 2608 |
| Escaped | 64 KiB | 0 | Full row | 2.66 / 2660 | 2.74 / 2608 | 2.72 / 2608 |
| Escaped | 64 KiB | 1 | Count | 2.71 / 2936 | 2.65 / 2352 | 2.39 / 2352 |
| Escaped | 64 KiB | 1 | ID | 2.47 / 2660 | 2.61 / 2352 | 2.33 / 2352 |
| Escaped | 64 KiB | 1 | Large | 2.61 / 2660 | 2.68 / 2608 | 2.62 / 2608 |
| Escaped | 64 KiB | 1 | Full row | 2.75 / 2660 | 2.67 / 2608 | 2.45 / 2608 |
| Escaped | 2 MiB | 0 | Count | 4.39 / 7032 | 8.47 / 2352 | 3.21 / 2352 |
| Escaped | 2 MiB | 0 | ID | 4.45 / 6756 | 8.75 / 2352 | 3.26 / 2352 |
| Escaped | 2 MiB | 0 | Large | 5.60 / 6756 | 11.54 / 6704 | 5.25 / 6704 |
| Escaped | 2 MiB | 0 | Full row | 5.25 / 6756 | 5.35 / 6704 | 5.56 / 6704 |
| Escaped | 2 MiB | 1 | Count | 4.28 / 7032 | 8.31 / 2352 | 3.33 / 2352 |
| Escaped | 2 MiB | 1 | ID | 4.47 / 6756 | 8.33 / 2352 | 3.25 / 2352 |
| Escaped | 2 MiB | 1 | Large | 5.29 / 6756 | 11.61 / 6704 | 5.33 / 6704 |
| Escaped | 2 MiB | 1 | Full row | 5.23 / 6756 | 5.21 / 6704 | 5.33 / 6704 |

On the 2 MiB quoted CSV input with ID first, selecting the large value
took 5.59 ms compared with 5.26 ms. The scanner avoids retaining skipped columns.
Values returned to the caller and full rows still need storage.

**Original run before the span scan**

[Initial plan and commands](../benchmarks/delimited-projection/final/manifest.json) · [Raw observations](../benchmarks/delimited-projection/final/samples.jsonl) · [Medians and exclusions](../benchmarks/delimited-projection/final/summary.json)

The first run found a slowdown that prompted the second change. On the 16 MiB
first-column case, CSV rose from 40.98 to 56.21 ms and TSV from 17.25 to 51.72 ms.
The table preserves all 48 original pairs separately from the new run, in the order
`6cca5774` → `3d78ab9d`. All timing samples are independent.

| Format | Padding | ID index | Count | ID | Large | Full row |
| --- | --- | --- | --- | --- | --- | --- |
| csv | 64 KiB | 0 | 2.95 / 2936 → 2.79 / 2352 | 2.71 / 2660 → 2.88 / 2352 | 2.97 / 2660 → 2.95 / 2608 | 2.84 / 2660 → 2.92 / 2608 |
| csv | 64 KiB | 1 | 3.03 / 2936 → 2.78 / 2352 | 2.77 / 2660 → 2.87 / 2352 | 3.19 / 2660 → 2.98 / 2608 | 2.95 / 2660 → 2.83 / 2608 |
| csv | 2 MiB | 0 | 7.63 / 7032 → 8.99 / 2352 | 7.79 / 6756 → 9.34 / 2352 | 8.66 / 6756 → 11.58 / 6704 | 8.47 / 6756 → 8.56 / 6704 |
| csv | 2 MiB | 1 | 7.78 / 7032 → 8.92 / 2352 | 7.68 / 6756 → 8.95 / 2352 | 8.80 / 6756 → 11.79 / 6704 | 8.59 / 6756 → 8.70 / 6704 |
| csv | 16 MiB | 0 | 40.53 / 35704 → 51.96 / 2352 | 40.98 / 35428 → 56.21 / 2352 | 55.05 / 51812 → 73.49 / 35376 | 55.37 / 51812 → 54.05 / 51760 |
| csv | 16 MiB | 1 | 40.77 / 35704 → 51.51 / 2352 | 40.86 / 35428 → 51.02 / 2352 | 55.08 / 51812 → 72.87 / 35376 | 53.09 / 51812 → 53.98 / 51760 |
| tsv | 64 KiB | 0 | 2.89 / 2936 → 2.85 / 2352 | 2.86 / 2660 → 2.82 / 2352 | 2.53 / 2660 → 3.03 / 2608 | 2.85 / 2660 → 2.73 / 2608 |
| tsv | 64 KiB | 1 | 2.77 / 2936 → 2.68 / 2352 | 2.89 / 2660 → 2.77 / 2352 | 2.86 / 2660 → 2.89 / 2608 | 2.65 / 2660 → 2.80 / 2608 |
| tsv | 2 MiB | 0 | 4.60 / 7032 → 8.72 / 2352 | 4.55 / 6756 → 8.98 / 2352 | 5.74 / 6756 → 11.85 / 6704 | 5.63 / 6756 → 5.54 / 6704 |
| tsv | 2 MiB | 1 | 4.53 / 7032 → 8.38 / 2352 | 4.31 / 6756 → 8.31 / 2352 | 5.41 / 6756 → 11.84 / 6704 | 5.65 / 6756 → 5.48 / 6704 |
| tsv | 16 MiB | 0 | 17.56 / 35704 → 49.75 / 2352 | 17.25 / 35428 → 51.72 / 2352 | 31.40 / 51812 → 73.55 / 35376 | 31.73 / 51812 → 31.56 / 51760 |
| tsv | 16 MiB | 1 | 17.27 / 35704 → 49.27 / 2352 | 16.43 / 35428 → 49.05 / 2352 | 30.80 / 51812 → 72.87 / 35376 | 30.07 / 51812 → 29.08 / 51760 |

**Published readers on headerless files**

[Commands and input digests](../benchmarks/delimited-projection/probes/manifest.json) · [Probe observations](../benchmarks/delimited-projection/probes/probes.jsonl) · [Separate field-limit control](../benchmarks/delimited-projection/extras/raised.json) · [Quoted CSV and escaped TSV observations](../benchmarks/delimited-projection/extras/escaped.json)

[Published tool builds](https://github.com/Constantine3/rjaq/blob/0104ee9fde1be845faf15ed573096ef7bbee6e6e/docs/benchmarks/stable-tools.json)

The first run kept 2,808 observations. Of 768 planned commands, 312 lacked a numeric
control match. Another 64 returned nonzero on wide inputs. We timed the remaining 392,
including 96 source and 296 published commands. Every measured output had to match
the expected digits and line endings exactly with zero exit status and empty stderr.

The 1,306 initial probes use 196 argument lists. We required a match on 1 row, 2 rows
and a CRLF record followed by an unterminated record. Other checks cover empty input,
a header as data, null and empty fields, ragged rows, CSV quoting, doubled quotes,
multiline CSV, TSV escapes and a final backslash. The full reader tests count 40 checks
per format across both queries and both ID positions. The smaller counts mark unsupported
flags, line conversions or checks for keeping the first row as data.

The first 10 names use `--from` directly. A `-line` suffix indicates a raw-line conversion.
The remaining probes use each tool’s own reader. Matching the numeric example alone
does not imply identical type conversion or recovery. For example, jaq omitted
the final backslash from a selected TSV field. Both CSV readers accepted an open
quoted field at EOF in the rjaq and jaq probes.

| Command | CSV matches | TSV matches | Decision |
| --- | --- | --- | --- |
| rjaq | 40/40 | 40/40 | numeric |
| jaq | 40/40 | 39/40 | numeric |
| jq | 0/3 | 0/3 | error |
| gojq | 0/3 | 0/3 | error |
| sjq | 0/3 | 0/3 | error |
| qj | 0/3 | 0/3 | error |
| zq | 0/3 | 0/3 | error |
| fq | 0/3 | 0/3 | error |
| qq | 0/3 | 0/3 | error |
| tq | 0/3 | 0/3 | error |
| jq-line | 0/3 | 0/3 | error |
| qj-line | 0/3 | 0/3 | error |
| sjq-line | 0/3 | 0/3 | error |
| zq-line | 0/3 | 0/3 | error |
| gojq-line | 0/3 | 0/3 | error |
| mlr | 27/40 | 27/40 | numeric |
| qsv | 27/40 | 25/40 | numeric |
| fq-native | 29/40 | 25/40 | numeric |
| jello | 27/40 | 25/40 | numeric |
| polars | 23/40 | 23/40 | numeric |
| duckdb-single | 25/40 | 24/40 | numeric |
| duckdb-single-raised | 25/40 | 24/40 | numeric |
| duckdb | 25/40 | 24/40 | numeric |
| duckdb-raised | 25/40 | 24/40 | numeric |
| duckdb-eight | 25/40 | 24/40 | numeric |
| duckdb-eight-raised | 25/40 | 24/40 | numeric |
| trdsql | 25/40 | 23/40 | numeric |
| sq | 22/40 | 23/40 | numeric |
| yq | 0/1 | 0/1 | row or output differs |
| qq-native | 0/1 | 0/1 | row or output differs |
| tq-native | 0/1 | 0/1 | row or output differs |
| tq-raised | 0/1 | 0/1 | row or output differs |
| dasel | 0/1 | 0/1 | row or output differs |
| dsq | 0/1 | 0/1 | row or output differs |
| logq | 0/1 | 0/1 | row or output differs |
| jdx | 0/1 | 0/1 | CSV output differs, TSV exited 1 |
| jg | 0/1 | 0/1 | error |
| fx | 0/1 | 0/1 | CSV exited 1, TSV output differs |
| jql | 0/1 | 0/1 | CSV exited 1, TSV output differs |
| jj | 0/1 | 0/1 | row or output differs |
| jp | 0/1 | 0/1 | row or output differs |
| jsift | 0/1 | 0/1 | error |

The numeric controls include Miller (`mlr`), `qsv`, Polars and DuckDB.
`duckdb-single`, `duckdb` and `duckdb-eight` use 1, 2 and 8 threads.
The default DuckDB and jello commands failed at 2 MiB and 16 MiB. The `-raised`
DuckDB variants set `max_line_size=33554432`. Separately, we set `csv.field_size_limit(33554432)`
for jello. It counts Unicode code points per field. This passed 24 plain commands and
52 of 80 small probes. The limit changes do not give equivalent row semantics.

The separate escaped-input run kept 1,600 observations for 256 commands.
Of those commands, 224 passed. The other 32 returned exit status 1 on 2 MiB fields with
default DuckDB or jello limits. For each cell, the first result puts the ID in
column 0 and the second in column 1. Each reports ms / KiB. Only use these pairs
for the count and numeric ID shown here. Other field values may be decoded differently.

**CSV · column count**

| Tool | 64 KiB | 2 MiB | 16 MiB | Escaped 64 KiB | Escaped 2 MiB |
| --- | --- | --- | --- | --- | --- |
| rjaq | 3.10 / 2936 · 2.98 / 2936 | 7.68 / 7032 · 7.44 / 7032 | 39.99 / 35704 · 40.90 / 35704 | 2.79 / 2936 · 2.90 / 2936 | 4.48 / 7032 · 4.50 / 7032 |
| jaq | 10.40 / 10764 · 5.28 / 5404 | 6.91 / 21052 · 7.16 / 21016 | 26.71 / 51736 · 162.54 / 51716 | 4.10 / 12820 · 9.47 / 12824 | 7.02 / 23068 · 6.61 / 23144 |
| mlr | 15.30 / 28820 · 15.61 / 28820 | 19.38 / 43156 · 20.77 / 45396 | 56.64 / 138836 · 68.56 / 163412 | 15.24 / 29268 · 15.32 / 28820 | 20.31 / 42836 · 19.48 / 42900 |
| qsv | 13.68 / 33112 · 13.84 / 33132 | 20.09 / 52836 · 19.99 / 52852 | 71.22 / 196224 · 74.32 / 196180 | 13.46 / 33112 · 13.67 / 33120 | 20.55 / 52832 · 20.56 / 52844 |
| fq-native | 28.79 / 27084 · 29.37 / 27084 | 41.72 / 49100 · 41.08 / 45772 | 108.64 / 170244 · 113.21 / 189444 | 29.94 / 27340 · 29.04 / 27396 | 41.73 / 47052 · 41.33 / 48648 |
| jello | 44.24 / 23608 · 44.98 / 23592 | — · — | — · — | 43.59 / 23596 · 42.73 / 23596 | — · — |
| polars | 352.50 / 74672 · 344.65 / 74692 | 352.34 / 91092 · 355.09 / 86716 | 388.26 / 177604 · 373.55 / 145028 | 353.63 / 74932 · 333.21 / 74720 | 351.36 / 91344 · 346.04 / 87024 |
| duckdb-single | 44.75 / 48856 · 46.21 / 48588 | — · — | — · — | 42.68 / 47644 · 44.52 / 48688 | — · — |
| duckdb-single-raised | 45.52 / 48652 · 45.04 / 48700 | 56.82 / 60668 · 55.97 / 60852 | 145.46 / 161056 · 144.47 / 161244 | 45.58 / 48724 · 44.78 / 48644 | 62.99 / 62312 · 62.83 / 62900 |
| duckdb | 46.34 / 48516 · 45.57 / 48428 | — · — | — · — | 45.27 / 48764 · 46.10 / 48924 | — · — |
| duckdb-raised | 46.22 / 48856 · 45.81 / 48832 | 56.31 / 60820 · 57.01 / 60948 | 135.22 / 161300 · 139.18 / 160992 | 45.44 / 48792 · 44.19 / 48712 | 63.51 / 62876 · 62.10 / 63064 |
| duckdb-eight | 46.53 / 48896 · 46.19 / 48772 | — · — | — · — | 45.01 / 48756 · 44.46 / 49016 | — · — |
| duckdb-eight-raised | 47.62 / 49020 · 45.72 / 48848 | 56.59 / 61004 · 57.73 / 61468 | 145.79 / 161692 · 140.95 / 161308 | 45.18 / 48508 · 45.39 / 48880 | 62.95 / 63776 · 62.78 / 63584 |
| trdsql | 5.69 / 11916 · 5.56 / 11916 | 14.39 / 29324 · 15.91 / 29596 | 66.09 / 128328 · 67.15 / 147796 | 5.58 / 11916 · 5.98 / 11916 | 14.38 / 28828 · 14.36 / 28556 |
| sq | 514.24 / 104584 · 497.19 / 102020 | 526.21 / 119656 · 531.25 / 118076 | 661.84 / 307156 · 649.71 / 313020 | 504.41 / 102780 · 495.27 / 102592 | 523.46 / 117544 · 516.31 / 124580 |
| jello-raised | 44.25 / 23592 · 44.08 / 23604 | 60.22 / 45252 · 60.36 / 45252 | 175.21 / 203008 · 161.66 / 203000 | 44.46 / 23592 · 44.15 / 23592 | 61.18 / 45252 · 62.47 / 45268 |

**CSV · ID projection**

| Tool | 64 KiB | 2 MiB | 16 MiB | Escaped 64 KiB | Escaped 2 MiB |
| --- | --- | --- | --- | --- | --- |
| rjaq | 2.86 / 2660 · 3.00 / 2660 | 7.47 / 6756 · 7.65 / 6756 | 39.92 / 35428 · 40.85 / 35428 | 2.79 / 2660 · 2.77 / 2660 | 4.57 / 6756 · 4.52 / 6756 |
| jaq | 4.04 / 10516 · 4.03 / 10524 | 6.84 / 20784 · 6.90 / 20780 | 26.63 / 51520 · 26.84 / 51524 | 6.48 / 12612 · 7.79 / 5184 | 13.73 / 22828 · 6.92 / 22812 |
| mlr | 14.65 / 29012 · 15.52 / 28756 | 20.41 / 43348 · 21.54 / 45460 | 58.23 / 143444 · 66.46 / 163924 | 15.19 / 28820 · 14.82 / 28756 | 19.69 / 43220 · 20.35 / 43092 |
| qsv | 12.45 / 31584 · 12.71 / 31588 | 18.95 / 51536 · 18.95 / 51556 | 67.65 / 194884 · 67.74 / 194900 | 12.31 / 31572 · 12.42 / 31588 | 18.44 / 51556 · 18.00 / 51576 |
| fq-native | 28.97 / 27400 · 28.77 / 27340 | 39.88 / 49868 · 41.40 / 45772 | 107.52 / 154316 · 107.19 / 176588 | 30.57 / 27340 · 28.88 / 27596 | 42.77 / 45772 · 41.77 / 48588 |
| jello | 45.94 / 23592 · 44.78 / 23592 | — · — | — · — | 42.64 / 23592 · 42.68 / 23592 | — · — |
| polars | 344.96 / 69964 · 347.46 / 70160 | 350.51 / 76336 · 358.67 / 75952 | 370.42 / 123856 · 367.61 / 123892 | 347.21 / 69600 · 339.93 / 70032 | 346.23 / 76580 · 344.44 / 76440 |
| duckdb-single | 42.39 / 47524 · 43.91 / 47520 | — · — | — · — | 43.31 / 47208 · 43.07 / 47180 | — · — |
| duckdb-single-raised | 43.54 / 47572 · 43.72 / 47624 | 53.81 / 61012 · 54.01 / 60804 | 141.26 / 161236 · 137.08 / 161184 | 43.04 / 47504 · 41.99 / 47464 | 57.43 / 62824 · 56.93 / 62820 |
| duckdb | 43.78 / 47480 · 42.74 / 47360 | — · — | — · — | 42.97 / 47288 · 42.48 / 47324 | — · — |
| duckdb-raised | 44.24 / 47508 · 43.10 / 47528 | 55.29 / 60616 · 54.65 / 60760 | 141.91 / 161208 · 137.76 / 160864 | 42.71 / 47504 · 42.29 / 47584 | 56.35 / 62920 · 56.29 / 62888 |
| duckdb-eight | 42.57 / 47148 · 42.70 / 47592 | — · — | — · — | 43.10 / 47380 · 42.59 / 47724 | — · — |
| duckdb-eight-raised | 42.60 / 47504 · 44.07 / 47576 | 55.14 / 61096 · 53.82 / 60724 | 140.65 / 161164 · 141.14 / 161248 | 42.56 / 47760 · 41.82 / 47512 | 57.83 / 63472 · 57.28 / 63264 |
| trdsql | 5.75 / 11916 · 5.33 / 11928 | 13.98 / 28004 · 15.97 / 31372 | 64.17 / 127616 · 61.91 / 126588 | 5.55 / 11916 · 5.53 / 11916 | 14.41 / 28552 · 14.22 / 28300 |
| sq | 500.18 / 109576 · 497.79 / 103476 | 528.47 / 122136 · 527.32 / 123144 | 671.46 / 308908 · 689.06 / 315512 | 499.88 / 101716 · 501.04 / 102280 | 521.98 / 116548 · 532.85 / 122104 |
| jello-raised | 43.69 / 23592 · 42.63 / 23592 | 60.23 / 45256 · 59.38 / 45268 | 172.48 / 202952 · 163.87 / 202948 | 46.18 / 23596 · 43.82 / 23596 | 60.94 / 45252 · 60.19 / 45252 |

**TSV · column count**

| Tool | 64 KiB | 2 MiB | 16 MiB | Escaped 64 KiB | Escaped 2 MiB |
| --- | --- | --- | --- | --- | --- |
| rjaq | 2.90 / 2936 · 2.96 / 2936 | 4.54 / 7032 · 4.52 / 7032 | 17.15 / 35704 · 17.13 / 35704 | 2.84 / 2936 · 2.65 / 2936 | 4.29 / 7032 · 4.31 / 7032 |
| jaq | 4.18 / 10764 · 3.93 / 10844 | 6.96 / 21056 · 6.67 / 21092 | 25.14 / 51812 · 25.14 / 51784 | 4.05 / 12812 · 4.05 / 12872 | 79.20 / 11316 · 7.01 / 23080 |
| mlr | 15.12 / 28564 · 15.46 / 28500 | 17.55 / 32660 · 17.02 / 32836 | 27.97 / 62036 · 30.01 / 62292 | 15.38 / 29012 · 15.62 / 28820 | 24.52 / 42900 · 24.15 / 43092 |
| qsv | 13.74 / 33120 · 13.68 / 33120 | 20.53 / 52820 · 20.05 / 52852 | 72.42 / 196228 · 73.49 / 196180 | 13.58 / 33120 · 13.34 / 33124 | 20.16 / 52836 · 19.48 / 52816 |
| fq-native | 28.36 / 27396 · 28.72 / 27852 | 41.05 / 50380 · 42.79 / 51404 | 99.86 / 152840 · 111.74 / 189644 | 29.38 / 27852 · 29.30 / 27340 | 41.64 / 48644 · 42.54 / 48844 |
| jello | 44.02 / 23592 · 44.69 / 23592 | — · — | — · — | 43.60 / 23608 · 42.71 / 23592 | — · — |
| polars | 342.53 / 74544 · 347.72 / 74632 | 366.97 / 91240 · 349.42 / 86784 | 388.26 / 177796 · 376.85 / 145092 | 363.84 / 74708 · 360.82 / 74748 | 341.54 / 91304 · 346.75 / 86928 |
| duckdb-single | 44.69 / 48584 · 44.39 / 48676 | — · — | — · — | 44.94 / 48704 · 44.70 / 48740 | — · — |
| duckdb-single-raised | 43.63 / 48592 · 45.27 / 48768 | 55.55 / 60824 · 55.71 / 60696 | 146.27 / 161120 · 138.81 / 161300 | 44.81 / 48728 · 44.67 / 48816 | 55.51 / 60584 · 57.95 / 60864 |
| duckdb | 45.81 / 48292 · 45.98 / 48672 | — · — | — · — | 45.54 / 48692 · 46.04 / 48852 | — · — |
| duckdb-raised | 45.24 / 48668 · 45.44 / 48652 | 56.64 / 60804 · 56.64 / 60200 | 139.44 / 161284 · 137.16 / 161020 | 45.30 / 48616 · 44.83 / 48812 | 57.40 / 60828 · 55.65 / 60916 |
| duckdb-eight | 46.02 / 48960 · 46.28 / 49260 | — · — | — · — | 44.56 / 47992 · 45.10 / 49028 | — · — |
| duckdb-eight-raised | 46.13 / 48852 · 44.15 / 48948 | 57.47 / 60980 · 57.14 / 60864 | 140.74 / 161608 · 136.98 / 161980 | 45.80 / 48900 · 45.29 / 48980 | 57.56 / 61008 · 56.66 / 61436 |
| trdsql | 5.77 / 11916 · 5.65 / 11916 | 14.57 / 29068 · 15.44 / 29340 | 58.09 / 130700 · 65.00 / 149132 | 5.65 / 11920 · 5.52 / 11916 | 14.22 / 28812 · 15.10 / 28560 |
| sq | 497.16 / 102040 · 495.93 / 102600 | 527.14 / 124476 · 540.00 / 121996 | 651.72 / 308640 · 651.15 / 314308 | 510.99 / 109888 · 501.50 / 102220 | 516.74 / 118012 · 527.91 / 116180 |
| jello-raised | 42.95 / 23592 · 44.85 / 23592 | 59.72 / 45256 · 59.35 / 45268 | 173.30 / 202944 · 169.68 / 202964 | 43.59 / 23592 · 43.56 / 23592 | 61.48 / 45252 · 59.61 / 45248 |

**TSV · ID projection**

| Tool | 64 KiB | 2 MiB | 16 MiB | Escaped 64 KiB | Escaped 2 MiB |
| --- | --- | --- | --- | --- | --- |
| rjaq | 2.91 / 2660 · 2.97 / 2660 | 4.58 / 6756 · 4.33 / 6756 | 16.45 / 35428 · 16.78 / 35428 | 2.68 / 2660 · 2.87 / 2660 | 4.57 / 6756 · 4.35 / 6756 |
| jaq | 4.15 / 10504 · 4.17 / 10552 | 6.80 / 20756 · 6.92 / 20768 | 25.16 / 51520 · 154.13 / 37604 | 4.01 / 12620 · 4.05 / 12604 | 6.93 / 22784 · 14.98 / 11004 |
| mlr | 15.30 / 28500 · 15.38 / 28564 | 18.42 / 32916 · 17.20 / 32532 | 30.41 / 61844 · 27.91 / 62100 | 14.96 / 29268 · 15.07 / 29012 | 24.37 / 43156 · 24.19 / 42836 |
| qsv | 12.90 / 31568 · 12.59 / 31572 | 18.33 / 51560 · 18.94 / 51572 | 75.16 / 194912 · 65.24 / 194888 | 12.77 / 31572 · 12.53 / 31584 | 18.56 / 51556 · 18.31 / 51540 |
| fq-native | 28.56 / 27396 · 28.56 / 27084 | 41.18 / 45516 · 41.19 / 47368 | 112.45 / 169420 · 112.41 / 190924 | 29.00 / 27340 · 28.78 / 27144 | 41.41 / 49868 · 41.57 / 50380 |
| jello | 43.53 / 23592 · 42.86 / 23596 | — · — | — · — | 44.28 / 23608 · 43.56 / 23592 | — · — |
| polars | 351.59 / 69904 · 344.53 / 69772 | 343.72 / 76200 · 354.55 / 76416 | 366.49 / 123940 · 375.14 / 123952 | 352.32 / 69924 · 351.64 / 69584 | 345.37 / 75996 · 353.08 / 76288 |
| duckdb-single | 43.10 / 47284 · 43.52 / 47384 | — · — | — · — | 41.91 / 47280 · 42.19 / 47068 | — · — |
| duckdb-single-raised | 43.16 / 47580 · 43.33 / 47500 | 55.01 / 60752 · 53.58 / 60788 | 137.14 / 161012 · 141.63 / 160920 | 41.93 / 47492 · 43.28 / 47304 | 53.77 / 60836 · 54.58 / 60696 |
| duckdb | 43.60 / 47032 · 42.80 / 47504 | — · — | — · — | 42.47 / 47380 · 42.65 / 46932 | — · — |
| duckdb-raised | 42.47 / 47372 · 43.24 / 47708 | 52.73 / 60272 · 53.77 / 60904 | 141.41 / 161124 · 136.31 / 161356 | 42.64 / 47536 · 41.75 / 47720 | 52.85 / 60256 · 53.65 / 60760 |
| duckdb-eight | 43.09 / 47584 · 43.47 / 47212 | — · — | — · — | 42.32 / 47320 · 43.51 / 47280 | — · — |
| duckdb-eight-raised | 43.48 / 47292 · 43.83 / 47560 | 53.76 / 60988 · 54.94 / 60840 | 134.45 / 161076 · 141.18 / 161232 | 43.21 / 47840 · 42.91 / 46788 | 53.28 / 60788 · 53.99 / 60828 |
| trdsql | 5.77 / 11916 · 5.69 / 11924 | 13.77 / 29324 · 17.79 / 31572 | 62.50 / 127848 · 71.12 / 132400 | 5.78 / 11904 · 5.54 / 11916 | 14.67 / 28300 · 14.73 / 28308 |
| sq | 497.36 / 104272 · 507.11 / 101976 | 531.21 / 126248 · 528.84 / 123380 | 679.46 / 307212 · 662.75 / 311748 | 494.91 / 105784 · 491.37 / 101760 | 524.92 / 122320 · 521.30 / 110168 |
| jello-raised | 43.04 / 23592 · 42.77 / 23592 | 60.76 / 45264 · 59.24 / 45268 | 174.11 / 202948 · 164.16 / 202952 | 45.52 / 23592 · 45.00 / 23592 | 59.71 / 45256 · 60.62 / 45252 |

**Verify saved observations offline**

Run these commands from the repository root with trusted scripts and a private `TMPDIR`.
The compressed `layout.py.gz` preserves the original bytes. The shared runner
comes from `slurped-lengths`. This reads the measurements and recomputes source
medians without executing the benchmarked programs.

```sh
set -eu
dir="$PWD/docs/benchmarks/delimited-projection"
shared="$PWD/docs/benchmarks/slurped-lengths/measure"
runner="$PWD/docs/benchmarks/repeated-counts"
(cd "$dir" && sha256sum --strict --check SHA256SUMS)
out=$(mktemp -d "$TMPDIR/rows-check.XXXXXXXX")
code="$out/code"
cp -R "$dir/measure" "$code"
cp "$shared/paired.py" "$shared/tools.py" "$code"
gzip -dc "$code/layout.py.gz" > "$code/layout.py"
python3 -EB "$code/paired.py" --runner "$runner" --probes "$dir/probes" --out "$dir/final"
cp "$dir"/extras/*.py "$code"
python3 -EB "$code/spans.py" --runner "$runner" --main "$dir/final" --build "$dir/extras/span-build.json" --out "$dir/spans"
python3 -EB "$code/check_raised.py" "$dir/final/manifest.json" "$dir/extras/raised.json"
python3 -EB "$code/escaped_peers.py" --main "$dir/final" --spans "$dir/spans" --raised "$dir/extras/raised.json" --out "$dir/extras/escaped.json"
```

For the first run set `BEFORE` to the original and `FIRST` to the byte scanner.
In `SOURCES` those same programs use the names `before` and `after`. For the second run,
add a private map `THREE` with keys `before`, `first` and `after` for the original,
byte and span readers. Set `AFTER` to the span reader. Each role uses the same two
paths for its binary and matching proof throughout.

**Reproduce the measurements**

Work from the repository root with trusted scripts. Set `REPO` to an absolute checkout of
`0104ee9fde1be845faf15ed573096ef7bbee6e6e` for the measured tools and Python helpers.
Set `SOURCE` to a Git repository with the measured source commits. Build each separately with
`RJAQ_PREBUILT=1 ./scripts/setup.sh` and compare `bazel-bin/rjaq` with `bazel-bin/rjaq.verdict`.
Check both digests against the recorded executable. For different binaries, keep the original observations
and use a private copy of the evidence with the new identities.

Set `PATHS` to a private tool map following `docs/benchmarks/repeated-counts/paths.example.json`.
Use absolute paths to the exact programs, libraries, loaders and wheels in the inventory.
Move `before` and `after` into a separate `SOURCES` file, each with `program` and `verdict` paths.
Use a fresh private directory `TMPDIR`. The example uses the original CPU IDs, GNU time,
`taskset`, `prlimit` and `libseccomp`. Keep assertions enabled and do not publish local paths.

```sh
set -eu
dir="$PWD/docs/benchmarks/delimited-projection"
runner="$PWD/docs/benchmarks/repeated-counts"
shared="$PWD/docs/benchmarks/slurped-lengths/measure"
(cd "$REPO" && sha256sum --strict --check "$runner/REPO.sha256")
out=$(mktemp -d "$TMPDIR/rows.XXXXXXXX")
code="$out/code"
cp -R "$dir/measure" "$code"
cp "$shared/paired.py" "$shared/tools.py" "$code"
gzip -dc "$code/layout.py.gz" > "$code/layout.py"
python3 -EB "$code/verify.py" "$BEFORE" "$out/before.json"
python3 -EB "$code/verify.py" "$FIRST" "$out/first.json" --prior "$out/before.json"
python3 -EB "$code/verify.py" "$AFTER" "$out/after.json" --prior "$out/before.json"
taskset -c 24-31 python3 -EB "$code/probe.py" --root "$REPO" --runner "$runner" --paths "$PATHS" --out "$out/probes"
run_row_case() {
    taskset -c 0,2,4,6,16,18,20,22 python3 -EB "$@" --root "$REPO" --runner "$runner"
}
run_row_case "$code/paired.py" --acquire --probes "$out/probes" --paths "$PATHS" --git "$SOURCE" --sources "$SOURCES" --out "$out/final"
cp "$dir"/extras/*.py "$code"
run_row_case "$code/jello.py" --paths "$PATHS" --main "$out/final" --out "$out/raised.json"
run_row_case "$code/spans.py" --acquire --main "$out/final" --build "$dir/extras/span-build.json" --git "$SOURCE" --sources "$THREE" --out "$out/spans"
run_row_case "$code/escaped_peers.py" --acquire --main "$out/final" --spans "$out/spans" --raised "$out/raised.json" --paths "$PATHS" --out "$out/escaped.json"
```

## Counting bytes in CSV and TSV records

On 2026-12-28 we checked how 11 released tools read the first column. We used
17 configurations per format and 14 inputs per configuration, for 476 untimed runs.
The reference allows 5 raw bytes per logical record. It counts quotes, escapes,
embedded newlines and a lone CR, but excludes the final LF or CRLF. The published
rjaq in these runs had no row cap. We checked reading behavior without measuring memory.

[Commands, input bytes and observations](../benchmarks/row-limits/observations.json) · [Outcomes by case](../benchmarks/row-limits/summary.json)

Of 204 valid cases, 188 produced the expected bytes with a clean exit and 16 exited
nonzero. Of 272 oversized cases, 199 exited successfully. The other 73 exited nonzero.
Of those, 67 preserved the expected output prefix, which is empty for an oversized first
record. The other 6 differed. A nonzero exit alone does not establish equivalent limits.

The tested rjaq, jaq, Miller, qsv, fq, trdsql, sq and Polars commands accepted all
oversized inputs. DuckDB with `max_line_size=5` accepted `7,abc\r` but rejected
`0,ok\n7,abc\n`. The same held for TSV at each requested thread count (1, 2 and 8)
on two CPUs. tq used a header and `--max-line-bytes`. The Python CSV reader inside
jello limited each field. Neither matched the 5-byte rule across all inputs.

Run the first command offline to check the archive. To replay, use the trusted `REPO`,
private `PATHS` without source builds and scratch `TMPDIR` described above. The collector
uses regular files by name or redirects them to standard input. Set `CPUS` to a different
pair of available CPU IDs if needed. The final check compares
output, exit status and diagnostic presence. Local paths can change the diagnostic text.

```sh
python3 -EB docs/benchmarks/row-limits/check.py
set -eu
dir="$PWD/docs/benchmarks/row-limits"
runner="$PWD/docs/benchmarks/repeated-counts"
(cd "$REPO" && sha256sum --strict --check "$runner/REPO.sha256")
out=$(mktemp -d "$TMPDIR/row-limits.XXXXXXXX")
cp "$dir/limits_survey.py" docs/benchmarks/slurped-lengths/measure/tools.py "$out/"
taskset -c "${CPUS:-28,29}" python3 -EB "$out/limits_survey.py" --root "$REPO" --runner "$runner" \
    --paths "$PATHS" --output "$out/replay.json"
python3 -EB "$dir/check.py" "$out/replay.json"
```
