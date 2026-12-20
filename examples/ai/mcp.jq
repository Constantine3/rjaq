# Joined MCP tools/call snapshots. Count incomplete calls separately.
group_by([.session_id, .id, .attempt]) |
map(max_by(.seq) | {
  tool: .params.name, elapsed_ms, rpc_error: .error.code, tool_error: .result.isError
}) |
group_by(.tool) | map(
  map(select(.elapsed_ms != null)) as $done |
  ($done | map(select(.rpc_error != null or .tool_error == true)) | length) as $errors |
  {
    tool: .[0].tool,
    completed: ($done | length),
    pending: (length - ($done | length)),
    errors: $errors,
    error_percent: (if ($done | length) > 0 then 100 * $errors / ($done | length) else null end),
    total_ms: ($done | map(.elapsed_ms) | add // 0),
    max_ms: ($done | map(.elapsed_ms) | max)
  }
)
