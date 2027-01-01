"""The two parts that scripts/package.sh adds to the musl of the static Linux programs: scripts/musl-memcpy.c and scripts/musl-cache.c.

  musl_test.py               builds and runs tests/musl with clang, the allocator over a stand-in that counts what it gives out
  musl_test.py --sanitize    with the sanitizers for addresses and undefined behaviour, which clang needs its runtime for

The program itself is not needed. The copies are for x86-64 only and are left out elsewhere.
"""

import argparse
import pathlib
import platform
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sanitize", action="store_true", help="build with -fsanitize=address,undefined")
    args = p.parse_args()
    if platform.system() != "Linux":
        print("the static programs are for Linux: nothing to test here")
        return 0
    names = ["cache"] + ["memcpy"] * (platform.machine() == "x86_64")
    failed = 0
    with tempfile.TemporaryDirectory() as folder:
        for name in names:
            program = pathlib.Path(folder, name)
            # musl is built with -ffreestanding, so that a loop in a memcpy is not made into a call of memcpy
            command = ["clang", "-O2", "-ffreestanding", "-pthread", str(ROOT / "tests" / "musl" / f"{name}_test.c"), "-o", str(program)]
            if args.sanitize:
                command[2:2] = ["-g", "-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
            failed += subprocess.run(command).returncode != 0 or subprocess.run([str(program)], timeout=120).returncode != 0
    print(f"{len(names) - failed} of {len(names)} parts are right")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
