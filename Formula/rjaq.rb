class Rjaq < Formula
  desc "Filter JSON logs and agent traces with a native Rattle interpreter"
  homepage "https://github.com/Constantine3/rjaq"
  url "https://github.com/Constantine3/rjaq/releases/download/v0.17.0/rjaq-linux-x86_64", using: :nounzip
  version "0.17.0"
  sha256 "779e0872f6c762d834eb7c6bdd1e5dddeeb14a15b0d780055ce0d12229fed335"
  license "MIT"

  depends_on arch: :x86_64
  depends_on :linux

  def install
    bin.install "rjaq-linux-x86_64" => "rjaq"
  end

  test do
    assert_equal "rjaq #{version}", shell_output("#{bin}/rjaq --version").strip
    assert_empty pipe_output("#{bin}/rjaq --check -n true 2>&1", "", 0)
    invalid = "#{bin}/rjaq --json-errors --check -cs --max-group-bytes 4096 length 2> plan.json"
    assert_empty pipe_output(invalid, "", 2)
    event = JSON.parse((testpath/"plan.json").read)
    assert_equal "unsupported_group_plan", event.fetch("code")
    assert_equal "io", event.fetch("category")
    assert_equal 2, event.fetch("status")
    probe = 'builtins | map(select(startswith("JOIN/")))'
    assert_equal '["JOIN/2","JOIN/3","JOIN/4"]', shell_output("#{bin}/rjaq -nc '#{probe}'").strip
    tools = '{"tools":[{"id":"s","name":"检索&QA"}],"calls":[{"tool":"s","status":"timeout"}]}'
    lookup = 'INDEX(.tools[]; .id) as $tools | JOIN($tools; .calls[] | select(.status | IN("error","timeout")); ' \
             '.tool; .[1].name | format("html"))'
    assert_equal '"\u68c0\u7d22&amp;QA"', pipe_output("#{bin}/rjaq -ac '#{lookup}'", tools, 0).strip
    args = "#{bin}/rjaq -nc --unbuffered --args '$ARGS.positional' worker --jsonargs 3 false"
    assert_equal '["worker",3,false]', shell_output(args).strip
    assert_empty pipe_output("#{bin}/rjaq --json-errors .name 2> error.json", "1", 5)
    assert_match(/"category":"evaluation"/, (testpath/"error.json").read)
    data = '{"messages":[{"tokens":2},{"tokens":3}]}'
    assert_equal "5", pipe_output("#{bin}/rjaq 'sum(.messages[].tokens)'", data, 0).strip
    query = "{n:(.messages|length),large:(.messages|map(select(.tokens>2)|.tokens)|add)}"
    assert_equal '{"n":2,"large":3}', pipe_output("#{bin}/rjaq -c '#{query}'", data, 0).strip
    assert_equal "[2,1]", pipe_output("#{bin}/rjaq -cs 'group_by(.) | map(length)'", "1\n2\n1\n", 0).strip
    size_query = 'select(length == 2 and .[0] == ["t"]) | .[1] | length'
    assert_equal "3", pipe_output("#{bin}/rjaq --stream '#{size_query}'", '{"t":"abc"}', 0).strip
    sequence = "\x1e[{\"n\":2},{\"n\":3}]\n"
    rows = "fromstream(1 | truncate_stream(inputs)) | fromstream(tostream) | .n"
    assert_equal "\x1e2\n\x1e3\n", pipe_output("#{bin}/rjaq -nc --seq --stream '#{rows}'", sequence, 0)
    snapshots = '[{"seq":2,"n":4},{"seq":1,"n":0}]'
    latest = "group_by(.id) | map(max_by(.seq) | .n)"
    assert_equal "[4]", pipe_output("#{bin}/rjaq -c '#{latest}'", snapshots, 0).strip
    records = %({"id":2,"seq":1,"n":1}\n{"id":1,"seq":3,"n":2}\n{"id":2,"seq":1,"n":7}\n)
    assert_equal "2", pipe_output("#{bin}/rjaq 'select(.n > 3) | .id'", records, 0).strip
    assert_equal "9", pipe_output("#{bin}/rjaq -cs --max-groups 2 '#{latest} | add'", records, 0).strip
    spill = "#{bin}/rjaq -cs --max-group-bytes 1024 --spill-dir . --max-groups 2"
    assert_equal "9", pipe_output("#{spill} '#{latest} | add'", records * 50, 0).strip
    nested = "group_by(.id) | map(group_by(.seq) | map(length)) | .[]"
    assert_equal "[50]\n[100]", pipe_output("#{spill} '#{nested}'", records * 50, 0).strip
    shared = "group_by(.id) | map({count:(unique_by(.n)|length),sizes:(group_by(.seq)|map(length))})"
    expected = '[{"count":1,"sizes":[50]},{"count":2,"sizes":[100]}]'
    assert_equal expected, pipe_output("#{spill} '#{shared}'", records * 50, 0).strip
    regroup = "#{latest} | group_by(.) | map(length)"
    cmd = "#{spill} --group-stats '#{regroup}' 2> stats.json"
    assert_equal "[1,1]", pipe_output(cmd, records * 50, 0).strip
    assert_match(/"spill_bytes":[1-9]/, (testpath/"stats.json").read)
    assert_match(/"output_bytes":6/, (testpath/"stats.json").read)
    summary = "group_by(.id) | map(max_by(.seq)) | map((.n // .fallback) as $n | {n:$n}) | " \
              "group_by(.tool) | map(map(select(.n != null)) as $done | " \
              "{pending:(length - ($done | length)),total:($done | map(.n) | add // 0),max:($done | map(.n) | max)})"
    cmd = "#{bin}/rjaq -cs --max-group-bytes 1048576 --group-stats '#{summary}' 2> stats.json"
    pending = records + %({"id":3,"seq":1}\n)
    assert_equal '[{"pending":1,"total":9,"max":7}]', pipe_output(cmd, pending, 0).strip
    assert_match(/"materialized":false/, (testpath/"stats.json").read)
    join = "group_by(.id) | map(max_by(.seq)) | group_by(.tool) | map(map(.id) as $ids | {ids:$ids})"
    cmd = "#{bin}/rjaq -cs --max-group-bytes 1048576 --group-stats '#{join}' 2> stats.json"
    assert_equal '[{"ids":[1,2]}]', pipe_output(cmd, records, 0).strip
    assert_match(/"peak_group_rows":2,/, (testpath/"stats.json").read)
    assert_match(/"materialized":false/, (testpath/"stats.json").read)
    dates = "[1900,1,29,0,0,0]\n[2000,1,29,0,0,0]\n"
    assert_equal "null\n\"02-29\"", pipe_output(%(#{bin}/rjaq -c 'try strftime("%m-%d") catch null'), dates, 0).strip
  end
end
