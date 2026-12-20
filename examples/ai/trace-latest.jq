# One snapshot per model span or tool attempt. Higher seq wins.
group_by([.run_id, .event, .span_id, .call_id, .attempt]) |
map(max_by(.seq) | {run_id, event, call_id, attempt, status, input_tokens, output_tokens}) |
group_by(.run_id) | map(
  (map(select(.event == "tool"))) as $attempts |
  ($attempts | group_by(.call_id) | map(max_by(.attempt))) as $calls |
  (map(select(.event == "usage"))) as $usage |
  {
    run_id: .[0].run_id,
    input_tokens: ($usage | map(.input_tokens) | add // 0),
    output_tokens: ($usage | map(.output_tokens) | add // 0),
    calls: ($calls | length),
    attempts: ($attempts | length),
    retries: ($attempts | map(select(.attempt > 1)) | length),
    failed_attempts: ($attempts | map(select(.status == "error")) | length),
    failed_calls: ($calls | map(select(.status == "error")) | length),
    pending: ($calls | map(select(.status != "error" and .status != "ok")) | length)
  }
)
