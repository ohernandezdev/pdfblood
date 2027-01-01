# Contributing

Thank you for looking in here. The best help is often small: a PDF that comes out wrong, with one sentence on what you expected.

## Report a PDF that comes out wrong

[Open an issue](https://github.com/ohernandezdev/pdfblood/issues/new/choose) with the command, what came out, and the file if it may be public.

**Never attach a PDF with personal data**, also not your own: issues are public, and stay in mails and copies after they are deleted. A file that you made to show the same fault is just as good. If you cannot share it, `pdfblood info` and `pdfblood inspect` often tell enough; read them before you paste them.

A fault that could hurt somebody who opens a hostile file goes another way: see [SECURITY.md](SECURITY.md).

## Build and test

You need git, Python 3.12 or later, Clang 16 or later (18 on Linux arm64, Apple Clang 17 on macOS), and the version of
Blood that `.blood-version` names:

```sh
git clone https://github.com/ohernandezdev/pdfblood
cd pdfblood
curl -fsSL https://blood-lang.org/install.sh | sh -s -- --version "$(cat .blood-version)"
scripts/test.sh
```

`scripts/test.sh` builds the program and runs the tests that need nothing else, in a minute or two. [docs/development.md](docs/development.md) has the rest.

## Send a change

1. For more than a small mend, write in the issue first what you want to do, so that no work is lost. [What is planned](https://github.com/ohernandezdev/pdfblood/issues/10) is open to you too.
2. Begin with a test that fails. Most are a small PDF in `tests/cases/`, written by one of the `tools/gen_*.py`, and a line in `tools/cases.py` with what should come out.
3. Make the change, as small as it can be, and run `scripts/test.sh`.
4. Open a pull request with what was wrong, a PDF or a command that shows it, and what comes out now. Subjects look like `fix: text set in capitals reads as the capitals the page shows`.

Before a change of what is read goes in, we compare the output of thousands of PDFs before and after it, and look at the pages that change. We tell you what we find, and may put a small change of ours on top. Your name stays on your commit.

## What we hold on to

- **General rules.** Nothing that is right for one file, one producer or one benchmark only.
- **Nothing is lost in silence.** What is skipped, damaged or not supported is said, and shows in the exit status.
- **Every file may be hostile.** Bounded time and memory, no crash, no network.
- **One small program.** A new dependency needs a very good reason.
- **Our own code, MIT.** Learn from other projects, but do not copy or translate them, and do not send code that comes from GPL or AGPL sources.
- **Numbers are measured.** Those in the README come from the scripts in `benchmark/`; do not type them by hand.

You may use an AI agent. Read and run what it wrote before you send it, and be ready to explain it.
