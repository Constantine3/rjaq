# Count UTF-8 bytes of message text, excluding images and tool arguments.
def text_bytes:
  if type == "string" then utf8bytelength
  elif type == "array" then ([.[] | .text? | strings | utf8bytelength] | add // 0)
  else 0 end;

.request.messages as $messages |
(reduce ($messages[] | select(.role == "tool")) as $m
  ({}; .[$m.tool_call_id] = true)) as $returned |
{
  model: .request.model,
  messages: ($messages | length),
  text_bytes: ([$messages[].content | text_bytes] | add // 0),
  calls: [
    $messages[].tool_calls[]? |
    {tool: .function.name, returned: ($returned[.id] // false)}
  ],
  finish_reason: .response.choices[0].finish_reason,
  total_tokens: .response.usage.total_tokens
}
