"""Decide whether an independently verified benchmark refresh needs a maintainer."""

from decimal import Decimal
from math import isfinite
from statistics import median

from benchmark_latency import RUNS
from stable_evidence import CLI, WORKLOADS

HOST = ("platform", "cpu", "cores", "cpus")
PLAN = ("workload", "mode", "query", "transport", "cores", "records", "bytes", "runs")


def _changed(old, new, fields):
    return [key for key in fields if old.get(key) is None or old.get(key) != new.get(key)]


def _positive(number):
    return type(number) in (int, float) and isfinite(number) and number > 0


def assess(before, after, old_latency, new_latency):
    """Compare matched rjaq measurements. Inputs come from read_comparison and validate."""
    result = {"review": [], "changes": [], "outcomes": []}
    review = result["review"]

    def compare(group, metric, old, new):
        if not (_positive(old) and _positive(new)):
            review.append(f"Invalid rjaq measurement in {group}/{metric}")
            return
        # Both limits are inclusive. Keep small fluctuations in the evidence too.
        start, end = Decimal(str(old)), Decimal(str(new))
        floor = Decimal("0.50" if metric == "mib" else "0.10")
        increase = end - start
        flag = increase >= max(floor, start * Decimal("0.20"))
        percent = float(100 * increase / start)
        result["changes"].append(dict(group=group, metric=metric, before=old, after=new,
                                      percent=percent, review=flag))
        if flag:
            review.append(f"rjaq {group}/{metric} increased by {percent:.2f}% ({old:g} to {new:g})")

    if not before or not after:
        review.append("Missing comparison, cannot establish a performance baseline")
        return result
    host = _changed(before, after, HOST)
    if host:
        review.append(f"Missing or changed host settings {', '.join(host)}")

    previous, current = ({g["id"]: g for g in data["groups"]} for data in (before, after))
    for name in sorted(set(WORKLOADS) | previous.keys() | current.keys()):
        if name not in previous or name not in current:
            review.append(f"Missing or new workload group {name}")
            continue
        left, right = previous[name], current[name]
        plan = _changed(left, right, PLAN)
        if plan:
            review.append(f"Missing or changed {name} settings {', '.join(plan)}")
        old, new = ({r["tool"]: r for r in g["rows"]} for g in (left, right))
        for tool in sorted(old.keys() | new.keys()):
            prior, observed = old.get(tool, {}), new.get(tool, {})
            was, now = prior.get("status"), observed.get("status")
            if was == now:
                if now == "verified" or prior.get("detail") == observed.get("detail"):
                    continue
                review.append(f"{name}/{tool} reason changed for {now} outcome")
                continue
            result["outcomes"].append(dict(group=name, tool=tool, before=was, after=now))
            if not was or now != "verified":
                review.append(f"{name}/{tool} outcome changed from {was} to {now}")
        if any(rows.get("rjaq", {}).get("status") != "verified" for rows in (old, new)):
            review.append(f"Missing verified rjaq result for {name}")
        elif not host and not plan:
            for metric in ("ms", "mib"):
                compare(name, metric, old["rjaq"].get(metric), new["rjaq"].get(metric))

    # These trials use a different timer and output destination from the workload groups.
    samples = [(data or {}).get("samples", {}) for data in (old_latency, new_latency)]
    if any(set(batch) != set(CLI) for batch in samples):
        review.append("Missing or changed latency cohort")
        return result
    for tool in CLI:
        for key in ("first", "full"):
            left, right = (batch[tool].get(key, []) for batch in samples)
            if any(len(values) != RUNS or not all(map(_positive, values)) for values in (left, right)):
                review.append(f"Invalid latency samples for {tool}/{key}")
            elif tool == "rjaq" and not host:
                # An even median of nanosecond observations can have half-nanosecond precision.
                compare("latency", key + "_p50_ms", round(median(left), 7), round(median(right), 7))
                rank = RUNS * 95 // 100 - 1
                compare("latency", key + "_p95_ms", sorted(left)[rank], sorted(right)[rank])
    return result
