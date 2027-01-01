class Pdfblood < Formula
  desc "Read, edit and redact PDFs: tables, Markdown, HTML to PDF without a browser"
  homepage "https://pdfblood.com"
  version "@VERSION@"
  license "MIT"

  # The same program, packed as Homebrew packs its own, for macOS 15 and later. Without it Homebrew takes this
  # formula for something to build, and asks for the newest Command Line Tools first.
  bottle do
    root_url "https://github.com/ohernandezdev/pdfblood/releases/download/v@VERSION@"
    sha256 cellar: :any_skip_relocation, arm64_sequoia: "@SHA256:pdfblood-@VERSION@.arm64_sequoia.bottle.tar.gz@"
  end

  on_macos do
    depends_on arch: :arm64
    depends_on macos: :sequoia
    on_arm do
      url "https://github.com/ohernandezdev/pdfblood/releases/download/v@VERSION@/pdfblood-macos-arm64.tar.gz"
      sha256 "@SHA256:pdfblood-macos-arm64.tar.gz@"
    end
  end

  on_linux do
    on_arm do
      url "https://github.com/ohernandezdev/pdfblood/releases/download/v@VERSION@/pdfblood-linux-arm64.tar.gz"
      sha256 "@SHA256:pdfblood-linux-arm64.tar.gz@"
    end
    on_intel do
      url "https://github.com/ohernandezdev/pdfblood/releases/download/v@VERSION@/pdfblood-linux-x64.tar.gz"
      sha256 "@SHA256:pdfblood-linux-x64.tar.gz@"
    end
  end

  def install
    bin.install "pdfblood"
  end

  test do
    assert_match version.to_s, shell_output("#{bin}/pdfblood --version")
    assert_match "invalid_pdf", pipe_output("#{bin}/pdfblood text --jsonl - 2>/dev/null", "no PDF", 4)
  end
end
