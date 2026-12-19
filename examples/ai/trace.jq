# Slurp one JSONL file. A snapshot supersedes earlier snapshots of the
# same model span or tool attempt, even if the records arrived out of order.
def latest: sort_by(.seq) | last;

group_by(.run_id)[] |
(map(select(.event == "usage")) | group_by(.span_id) | map(latest)) as $usage |
{
  run_id: .[0].run_id,
  input_tokens: ([$usage[].input_tokens] | add // 0),
  output_tokens: ([$usage[].output_tokens] | add // 0),
  calls: (
    map(select(.event == "tool")) | group_by(.call_id) |
    map(
      group_by(.attempt) | map(latest) |
      {
        call_id: .[0].call_id,
        tool: .[0].tool,
        attempts: length,
        failures: (map(select(.status == "error")) | length),
        status: .[-1].status,
        elapsed_ms: ([.[].elapsed_ms] | add)
      }
    )
  )
}
