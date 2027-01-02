# YAML document boundaries

[Benchmark history](../ai-benchmarks.md)

## Reading YAML before EOF

On 2026-12-28 the development reader returned `{"id":7}` while the writer
kept a pipe open. After a complete `...` line, the median time from process
launch to the first line was 0.873 ms. The ordinary YAML command on the
same build waited for EOF on this input. The new mode trades some throughput
for earlier results and lower memory on streams of small documents.

[Commands and source builds](../benchmarks/yaml-stream/method.json) · [Survey, releases and exclusions](../benchmarks/yaml-stream/survey.json) · [All 1,017 observations](../benchmarks/yaml-stream/samples.jsonl)

**Pipe still open**

We sent `---\nid: 7\n` followed by one of the boundaries below. For the first
two rows we kept stdin open until a line arrived or 750 ms elapsed, then
sent a second document or completed it. For the last row we also required
the process to exit before closing stdin. We checked the entire eventual
output, status and stderr. Times include startup. Each cell is a median of
7 runs after a successful warmup, in ms.

| Command | `...\n` | `---\n` | `--- ` |
|---|---:|---:|---:|
| `rjaq --from yaml-stream --unbuffered -c .` | 0.873 | 0.852 | 0.866 |
| kislyuk/yq with jq | 61.762 | 61.974 | 61.561 |
| `rjaq --from yaml-stream -nc 'first(inputs)'` | 1.027 | 0.975 | 1.009 |

No other tested command produced a verified first line within the open
interval. This depends on the command, buffering and input. The Python
library probe used buffered stdin and the Node probes read an entire string.
Mike Farah yq and kislyuk/yq are separate programs.

**Complete files**

Each process read a regular file through stdin and projected integer `id`
values in order. The files contain 128 or 4,096 documents of 2 KiB each,
or a single 8 MiB document. Each result gives median elapsed ms / median
peak RSS in KiB. A dash means a failed warmup, including a mismatch in
framing or exit status. No failed run was replaced.

The checks column counts matches on 21 small inputs with the identity
query, including comments, empty documents, byte order marks, block scalars,
aliases and errors. It compares stdout bytes and exit status, requiring
empty stderr on success and a diagnostic on failure. Only the opt-in CLI and
its peer probes expect earlier output after invalid UTF-8. The 3 ordinary
rjaq controls keep the original whole-file expectation.

**rjaq and the shared YAML command**

The published rjaq is separate from both source builds. Ordinary runs and
jaq used `--from yaml -c .id`. The candidate also ran `--from yaml-stream -c .id`.
The earlier source and candidate use the same pinned toolchain. The ordinary
candidate was slower on all 3 sizes in this run. On the largest single
document, the opt-in path still needed 27,516 KiB and took 20.42 ms.

| Reader | Checks | 128 × 2 KiB | 4,096 × 2 KiB | 1 × 8 MiB |
|---|---:|---:|---:|---:|
| rjaq stable | 21 | 2.24 / 3,192 | 20.71 / 11,128 | 16.02 / 27,512 |
| rjaq earlier source | 21 | 2.20 / 3,192 | 18.65 / 11,128 | 13.62 / 27,512 |
| rjaq candidate, ordinary | 21 | 2.25 / 3,196 | 20.90 / 11,132 | 15.61 / 27,516 |
| rjaq candidate, opt-in | 21 | 2.33 / 2,684 | 24.29 / 2,684 | 20.42 / 27,516 |
| jaq | 18 | 4.01 / 16,972 | 31.91 / 43,540 | 23.71 / 55,836 |

**Native equivalents**

These projections apply only to the numeric field in these synthetic
mappings. The qq query unwraps an array of records and trdsql casts the
field back to an integer. Neither step preserves arbitrary YAML input.
With multiple documents dasel inserts extra newlines, jg rejects the input
and fq produces `null`. dsq wraps rows or rejects a single mapping. jdx
rejects multiple documents and omits the final newline on a single result.

| Reader | Checks | 128 × 2 KiB | 4,096 × 2 KiB | 1 × 8 MiB |
|---|---:|---:|---:|---:|
| gojq | 18 | 5.93 / 6,944 | 107.01 / 10,784 | 84.54 / 34,944 |
| Mike Farah yq | 13 | 9.24 / 15,252 | 139.82 / 17,556 | 86.97 / 41,456 |
| Miller | 2 | 20.57 / 30,148 | 126.54 / 78,788 | 102.06 / 77,956 |
| fx | 14 | 15.47 / 20,496 | 348.20 / 166,100 | 260.17 / 290,260 |
| dasel | 7 | — | — | 87.21 / 51,512 |
| jg | 8 | — | — | 100.89 / 26,616 |
| qq | 7 | 13.35 / 31,072 | 119.53 / 64,036 | 101.48 / 79,140 |
| tq | 15 | 12.62 / 21,732 | 292.02 / 62,732 | 54.10 / 66,836 |
| fq | 6 | — | — | 152.31 / 94,212 |
| trdsql | 0 | 9.85 / 16,524 | 216.09 / 152,092 | 190.83 / 274,208 |
| dsq | 0 | — | — | — |
| jdx | 0 | — | — | — |
| kislyuk/yq + jq | 16 | 148.43 / 16,852 | 2,497.89 / 16,852 | 3,810.52 / 41,040 |
| yaml (Node) | 15 | 86.36 / 71,444 | 321.41 / 105,920 | 93.11 / 77,956 |
| js-yaml | 17 | 61.35 / 65,168 | 162.21 / 95,388 | 107.72 / 77,336 |
| PyYAML | 16 | 119.43 / 13,484 | 2,373.97 / 13,484 | 3,586.89 / 29,656 |

On `--- &a 7\n--- *a\n` both jaq and Mike Farah yq returned `7` twice.
rjaq returned `7` once and exited with status 5 because the next document
has a fresh anchor scope. The opt-in reader uses the existing parser and
stores at most 7 bytes of the next start marker, including a possible BOM
and separator. It still buffers the active document. Slurping and retaining
large selected values can use more memory.

The survey records the other shared-option failures, unsupported readers
and interactive tools. DuckDB lacked a built-in YAML reader. Its default
loader refused the community extension signature, so that path has no
timing. We left signature checks enabled.

**Replay**

Linux x86-64, AMD EPYC 9K65, CPU 16. File timings include GNU time and
process startup. We used GNU time’s `%M` for RSS, without adding
the memory of pipeline stages. File
runs use the same warmup and 7 rounds, reversing command order each round.
Use the checked builds in `method.json`. Set `BEFORE` and `AFTER` to their
executable paths. Choose an available CPU for a local replay.

```sh
cd docs/benchmarks/yaml-stream
python3 -EB check.py
taskset -c 16 python3 -EB replay.py --from yaml "$BEFORE"
taskset -c 16 python3 -EB replay.py --from yaml "$AFTER"
taskset -c 16 python3 -EB replay.py --from yaml-stream "$AFTER"
```

`cases.py` defines every byte sequence and output oracle. `check.py` audits
the archived samples offline. The commands replay each reader individually.
For the full order, give `replay.run` the ordered reader commands in
`method.json`, resolving executable prefixes and runtime locations from the
survey. Keep each exclusion and compare only successful cases.
