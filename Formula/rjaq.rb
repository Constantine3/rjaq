class Rjaq < Formula
  desc "Filter JSON logs and agent traces with a native Rattle interpreter"
  homepage "https://github.com/Constantine3/rjaq"
  url "https://github.com/Constantine3/rjaq/releases/download/v0.3.0/rjaq-linux-x86_64", using: :nounzip
  version "0.3.0"
  sha256 "22cd337b91e90254da93fc3740da0eae737f1229c3a8d370a768032270e99278"

  depends_on arch: :x86_64
  depends_on :linux

  def install
    bin.install "rjaq-linux-x86_64" => "rjaq"
  end

  test do
    assert_equal "rjaq #{version}", shell_output("#{bin}/rjaq --version").strip
    data = '{"messages":[{"tokens":2},{"tokens":3}]}'
    assert_equal "5", pipe_output("#{bin}/rjaq 'sum(.messages[].tokens)'", data, 0).strip
  end
end
