# One cumulative usage snapshot per turn. The envelope supplies the IDs.
group_by([.source, .model, .session_id, .agent_id, .turn_id]) |
map(max_by(.seq) | {
  source, model, session_id, agent_id,
  openai: .response.usage,
  claude: .message.usage,
  codex: .payload.info.last_token_usage
}) |
map((.openai // .claude // .codex) as $u |
    {source, model, session_id, agent_id, input: $u.input_tokens, output: $u.output_tokens}) |
group_by([.source, .model, .session_id, .agent_id]) |
map({
  source: .[0].source, model: .[0].model, session_id: .[0].session_id, agent_id: .[0].agent_id,
  turns: length,
  incomplete: (map(select(.input == null or .output == null)) | length),
  input_tokens: (map(.input) | add // 0),
  output_tokens: (map(.output) | add // 0)
})
