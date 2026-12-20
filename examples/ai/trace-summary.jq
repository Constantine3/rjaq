# Slurp JSONL. Count each tool call and attempt once per run, even if
# several snapshots describe it. A retry has an attempt number above 1.
group_by(.run_id) | map({
  run_id: .[0].run_id,
  events: length,
  calls: (map(select(.event == "tool") | .call_id) | unique | length),
  attempts: (map(select(.event == "tool") | [.call_id, .attempt]) | unique | length),
  retries: (map(select(.event == "tool" and .attempt > 1) | [.call_id, .attempt]) | unique | length),
  errors: (map(select(.status == "error")) | length)
})
