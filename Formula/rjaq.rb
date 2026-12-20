class Rjaq < Formula
  desc "Filter JSON logs and agent traces with a native Rattle interpreter"
  homepage "https://github.com/Constantine3/rjaq"
  url "https://github.com/Constantine3/rjaq/releases/download/v0.9.0/rjaq-linux-x86_64", using: :nounzip
  version "0.9.0"
  sha256 "78786bf9b2a8d40706df69171eb70d8775cd7d0a0a81df47c6e0c530c51b19e3"

  depends_on arch: :x86_64
  depends_on :linux

  def install
    bin.install "rjaq-linux-x86_64" => "rjaq"
  end

  test do
    assert_equal "rjaq #{version}", shell_output("#{bin}/rjaq --version").strip
    data = '{"messages":[{"tokens":2},{"tokens":3}]}'
    assert_equal "5", pipe_output("#{bin}/rjaq 'sum(.messages[].tokens)'", data, 0).strip
    query = "{n:(.messages|length),large:(.messages|map(select(.tokens>2)|.tokens)|add)}"
    assert_equal '{"n":2,"large":3}', pipe_output("#{bin}/rjaq -c '#{query}'", data, 0).strip
    assert_equal "[2,1]", pipe_output("#{bin}/rjaq -cs 'group_by(.) | map(length)'", "1\n2\n1\n", 0).strip
    size_query = 'select(length == 2 and .[0] == ["t"]) | .[1] | length'
    assert_equal "3", pipe_output("#{bin}/rjaq --stream '#{size_query}'", '{"t":"abc"}', 0).strip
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
  end
end
