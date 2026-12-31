#!/usr/bin/env python3
"""scripts/publish.sh publishes nothing unless somebody gives it the version: not when it is only started, and not with words it does not know.

It runs here in a folder of its own, and the only programs that it can find are a few that work on files, and stand-ins for all others,
which note that they were called and reach nobody."""
import os
import pathlib
import pty
import shutil
import subprocess
import sys
import tempfile

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "publish.sh"
HARMLESS = "bash cat cut dirname find grep mktemp rm sha256sum sort tail wc".split()
STAND_IN = r"""#!/bin/bash
echo "${0##*/} $*" >> "$CALLS"
case "${0##*/} $*" in
  "python3 "*" check "*) echo 9.9.9 ;;
  "git branch "*) echo origin/main ;;
  "git show "*%an*) echo test ;;
  "git show "*%ae*) echo test@users.noreply.github.com ;;
  "gh api "*) echo true ;;
  # the first call that changes something, and the last one here
  "gh release create "*) exit 1 ;;
esac
"""
failures = []


def check(name, good, why=""):
    if not good:
        failures.append(name)
        print(f"FAIL {name}: {why}")


def main():
    with tempfile.TemporaryDirectory(prefix="pdfblood-publish.") as made:
        work = pathlib.Path(made)
        programs, calls = work / "bin", work / "calls"
        for folder in ("scripts", "build/release/npm", "build/release/pypi", "build/release/github", "empty", "bin"):
            (work / folder).mkdir(parents=True)
        shutil.copy(SCRIPT, work / "scripts" / "publish.sh")
        (work / "build/release/commit").write_text("0" * 40 + "\n")
        (work / "build/release/github/SHA256SUMS").write_text("")
        for name in HARMLESS:
            (programs / name).symlink_to(shutil.which(name))
        for name in ("python3", "git", "gh", "npm", "uvx", "curl"):
            (programs / name).write_text(STAND_IN)
            (programs / name).chmod(0o755)

        def publish(*words, **how):
            """The status, what it said, and the calls of programs that could reach somebody."""
            calls.write_text("")
            r = subprocess.run([programs / "bash", "scripts/publish.sh", *words], cwd=work, env={"PATH": str(programs), "CALLS": str(calls), "TMPDIR": made},
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30, **how)
            return r.returncode, r.stdout.decode(), calls.read_text().splitlines()

        def changes(called):
            return [c for c in called if c.startswith(("gh release create", "gh release upload", "gh release edit", "gh repo", "npm publish", "uvx", "git push", "git -C"))]

        # the version is there for all of these, so that only the words can stop it
        for words in (["--version"], ["--help"], ["-h"], ["-n"], ["version"], [""], ["--trusted", "--version"], ["--version", "--trusted"], ["--dry-run", "--version"],
                      ["--trusted", "build/release", "--dryrun"], ["build/release", "--dry"], ["build/release", "empty"], ["empty"], ["--trusted=yes"], ["--"]):
            status, said, called = publish(*words, input=b"9.9.9\n")
            check(f"publish.sh {words}", status == 2 and not called and "nothing was published" in said, (status, said, called))
        for words in ([], ["--trusted"], ["build/release"], ["build/release", "--trusted"]):
            status, said, called = publish(*words, stdin=subprocess.DEVNULL)
            check(f"no terminal and no version, {words}", status == 2 and not called and "no terminal" in said, (status, said, called))
            status, said, called = publish(*words, input=b"9.9.8\n")
            check(f"no terminal and another version, {words}", status == 1 and not changes(called) and "nothing was published" in said, (status, said, called))
            # without this the others would pass with a script that does nothing at all
            status, said, called = publish(*words, input=b"9.9.9\n")
            check(f"no terminal and the version, {words}", status == 1 and len(changes(called)) == 1 and changes(called)[0].startswith("gh release create v9.9.9 "), (status, said, called))
        # an input that stays open and gives nothing
        read, write = os.pipe()
        status, said, called = publish("--trusted", stdin=read)
        check("an input that never says anything", status == 2 and not called, (status, said, called))
        os.close(read)
        os.close(write)
        for typed, goes in ((b"9.9.9\n", 1), (b"\n", 0), (b"yes\n", 0)):
            ours, its = pty.openpty()
            os.write(ours, typed)
            status, said, called = publish("--trusted", stdin=its)
            check(f"{typed} at a terminal", status == 1 and len(changes(called)) == goes and "Type the version" in said, (status, said, called))
            os.close(ours)
            os.close(its)
        for words in (["--dry-run"], ["--trusted", "--dry-run"], ["build/release", "--dry-run"]):
            status, said, called = publish(*words, stdin=subprocess.DEVNULL)
            check(f"publish.sh {words}", status == 0 and not changes(called) and "would run: gh release create" in said, (status, said, called))
    print(f"publish: {len(failures)} failures")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
