class Rjaq < Formula
  desc "Filter JSON logs and agent traces with a native Rattle interpreter"
  homepage "https://github.com/Constantine3/rjaq"
  url "https://github.com/Constantine3/rjaq/releases/download/v0.4.0/rjaq-linux-x86_64", using: :nounzip
  version "0.4.0"
  sha256 "a5ed10fe4d04cccd32b0df97e2e00e0bb1346b2bb4d0aef8ea928ea1043b2bce"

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
  end
end
