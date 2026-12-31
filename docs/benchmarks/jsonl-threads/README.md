# JSON worker requests on the public CLI

English | [简体中文](README.zh-CN.md) · [Guide](../../guide.md#request-workers-for-one-json-file) · [All medians](summary.tsv) · [Other tools](peers/comparison.md)

On 2026-12-31, extracting a field from a file finished sooner with four workers.
The first complete result arrived later and peak memory grew. With a selective
filter the default was faster at every worker count tested. Start with the default
and time the actual filter on a representative file.

## What changed on four CPUs

Each pair goes from the **direct serial default** to **`--threads 4`** on the same
candidate and regular file. Times include startup. Starts come from a separate
trace. Input throughput divides the file size by median elapsed time.

| Case | Starts | Wall ms | First result ms | Peak RSS KiB | Input MiB/s |
| --- | ---: | ---: | ---: | ---: | ---: |
| field | 4 | 52.01 → 35.34 | 2.73 → 3.22 | 2684 → 3204 | 46.07 → 67.80 |
| sparse | 4 | 22.57 → 32.40 | 2.75 → 2.96 | 2608 → 3224 | 106.16 → 73.96 |
| skew | 4 | 50.62 → 38.23 | 2.94 → 3.47 | 2692 → 4056 | 54.74 → 72.48 |
| outlier | 4 | 55.29 → 57.86 | 3.32 → 3.47 | 2752 → 3492 | 52.38 → 50.05 |
| tiny | 0 | 3.25 → 2.72 | 2.86 → 2.40 | 2688 → 2756 | 0.01 → 0.01 |
| repeat | 0 | 6.98 → 7.09 | 3.42 → 3.18 | 4820 → 4820 | 0.00 → 0.00 |
| strings | 4 | 55.05 → 41.01 | 3.35 → 3.77 | 2832 → 3320 | 43.53 → 58.43 |

Field (`.n`), sparse (`select(.ok) | .n`, one in 32) and strings (`"x" * .n`)
read the same 32,768 records. Skew increases the first padding field to 393,216 bytes.
Outlier places 524,288 bytes of padding halfway through the file. A record larger
than the input window can trigger a serial resume after workers start.
Tiny and repeat each read just 30 bytes. Repeat emits over 1 MiB, but the
64 KiB dispatch threshold applies to the input. Both stay serial.

## Varying the CPU set

Each row compares the default with `--threads N`, where N equals the number
of available logical CPUs. Cells show median wall time in ms. Pipe input and
the explicit one-worker request always used the serial path.

| CPUs | Field from file | Field from pipe | Sparse from file |
| ---: | ---: | ---: | ---: |
| 1 | 49.83 → 49.65 | 53.47 → 52.06 | 22.86 → 23.59 |
| 2 | 49.34 → 45.03 | 53.51 → 55.35 | 24.68 → 52.43 |
| 4 | 52.01 → 35.34 | 62.60 → 60.43 | 22.57 → 32.40 |
| 8 | 45.03 → 37.15 | 48.53 → 49.67 | 22.73 → 28.12 |

Noise is visible even between serial runs. With four CPUs the file projection
took 48.77–77.27 ms by default and 34.47–40.32 ms on request. The latter used
a median of 1.77 CPU equivalents, calculated from CPU time divided by wall time
per run. More workers did not consistently help. The same four-CPU projection
took 49.30 ms on the stable release and 52.31 ms on the source build before this
change. Adding the worker path grew that executable by 222,600 bytes.

Two earlier experiments explain the choice of control.
[Extra discovery](https://github.com/Constantine3/rjaq/issues/711#issuecomment-8252433940)
plus evaluation took 12–84% longer than direct serial evaluation on one CPU.
[Grouping handoffs](https://github.com/Constantine3/rjaq/issues/712#issuecomment-8252181911)
added 0.012–0.609 ms to the first result and 4–188 KiB to peak RSS.
The 3.21–11.56× ratio there compares single sends and grouped sends inside
one replay binary. Neither mode is the public `--threads 1` control.

## Reading the evidence

The [manifest](manifest.json) records the host, input and output hashes, exact
builds, verdict hashes, timer and [sampler](sample.py). On Linux x86-64 we pinned
processes to separate physical cores of an AMD EPYC 7K83. The parent fed stdin
and drained stdout on its own core. The runtime uses process affinity and does
not account for cgroup CPU quotas. No soft process address space or data limit
was set. These are warm-cache observations on a shared host.

- [Raw runs](samples.jsonl) contain six randomized rounds with seed 308.
  Each round pairs the release, the preceding source build and both candidate
  modes on each file or pipe. Exclude the first round and take the median of the
  five remaining runs for each timing and memory metric. There are 224 warm-ups and 1,120 measured commands.
  Each matched complete stdout, empty stderr and exit status zero.
- Wall time covers startup, transfer and exit. First result ends at the first LF
  completing a valid JSON value. CPU includes the timer wrapper and child.
  GNU time recorded peak RSS and block I/O. All block counts and remaining
  regular-file bytes were zero. Neither counter rules out a temporary file
  deleted during a run or writes absorbed by the page cache.
- Of 112 untimed `strace` checks, 15 saw workers start and exit. Each of the
  five large file cases started 2, 4 or 8. A separate [ordered replay](dispatch.json)
  records 90 fixtures at the default and at every request from 1 to 8.
  Workers started in 70 of those 810 runs. The 64 affinity/request pairs,
  startup failures and 17 mode checks run outside the timed loop.
  The [upgrade](upgrade.json) has 22 unchanged cases and the intentional
  discovery change from 44 to 45 options.
- The [peer study](peers/README.md) ran separately on eight logical CPUs.
  Of 518 combinations, 468 had a direct command. Of the 345 matching valid
  input, 14 reproduced the error exactly and 199 kept the prefix and reported
  an error. Another 72 failed differently and 60 accepted malformed input.
  The peer table shows times only for the first two groups.

## Verify or repeat

From the repository root, the following checks reconstruct the inputs,
validate the recorded controls and reproduce all 224 summaries offline.

```sh
d=docs/benchmarks/jsonl-threads
python3 -IBS "$d/verify.py" --repo .
python3 -IBS "$d/controls.py" --repo .
python3 -IBS "$d/peers/verify.py" --repo .
```

For new measurements, use the [recorded builds](manifest.json). Set
`stable`, `before` and `candidate` to the absolute executable paths. Keep the two
source builds in separate directories, each with its own `rjaq.verdict`.
Use the recorded Python environment, GNU time, `strace` and nine available
physical cores. Adjust CPU IDs for the host. Check out the measured code
revisions for the builds and keep both commits available in the local Git
history. Run the sampler from the checkout containing this report.

```sh
run=$(mktemp -d)
python3 -IBS "$d/sample.py" --repo . --timer /usr/bin/time \
  --release "$stable" --before "$before" --candidate "$candidate" \
  --before-rev ffc2f03213f39011222f466b38b69fe121472377 \
  --candidate-rev 50b51b5aa83350e8c602c63a996d95ef8b142fca \
  --cpus 20 22 24 26 28 30 36 38 --observer 40 --out "$run"
python3 -IBS "$d/verify.py" --repo . --results "$run" \
  --programs "$stable" "$before" "$candidate" --write
python3 tests/upgrade.py --before "$stable" --after "$candidate" \
  --agent-cli both --discovery both --output "$run/upgrade"
```

Run the [dispatch test](../../../tests/jsonl_dispatch.py) with both executables
to repeat the independent thread traces, including the below-threshold input
and failed resource-limit queries. Those assertions run in the test itself.
The archived JSON retains the summary.
