# One flattened span per record. Retain the latest parent and status.
group_by([.traceId, .spanId]) |
map(max_by(.seq) | {traceId, spanId, parentSpanId, name, code: .status.code}) |
group_by(.traceId) | map(
  map(.spanId) as $ids |
  map(select(.parentSpanId != null and .parentSpanId != "")) as $children |
  {
    trace: .[0].traceId,
    spans: length,
    roots: (length - ($children | length)),
    errors: (map(select(.code == 2)) | length),
    missing_parents: ($children | map(.parentSpanId as $p | select(($ids | index($p)) == null)) | length),
    edges: ($children | map({parent: .parentSpanId, child: .spanId, name}))
  }
)
