#!/usr/bin/env python3
"""Runs very short pages made of random pieces through all of from-html, many in one process, and names those that stop it.

  blood build pdfblood.probes.main -o build/probes
  python3 -I tools/html_short.py build/probes [--first 0] [--cases 100000] [--jobs 4]
"""
import argparse
import concurrent.futures
import resource
import subprocess

BLOCK = 2000


def limits():
    resource.setrlimit(resource.RLIMIT_AS, (8 << 30, 8 << 30))


def block(binary, first, count):
    """The pages of one block that end the process, each with its last words."""
    bad, end = [], first + count
    while first < end and len(bad) < 20:
        # nothing is read or written, so the folder only matters for addresses that lead nowhere
        try:
            done = subprocess.run([binary, "short", str(first), str(end - first)], capture_output=True, timeout=120, preexec_fn=limits)
            words, status, out = done.stderr.decode(errors="replace"), done.returncode, done.stdout
        except subprocess.TimeoutExpired as stopped:
            words, status, out = "takes too long", 1, stopped.stdout or b""
        if status == 0:
            break
        number = int(out.split()[-1])
        bad.append((number, words.strip().splitlines()[0][:200] if words.strip() else f"exit {status}"))
        first = number + 1
    return bad


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("binary")
    parser.add_argument("--first", type=int, default=0)
    parser.add_argument("--cases", type=int, default=100000)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    found = {}
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        starts = range(args.first, args.first + args.cases, BLOCK)
        for bad in pool.map(lambda k: block(args.binary, k, min(BLOCK, args.first + args.cases - k)), starts):
            for number, words in bad:
                found.setdefault(words, []).append(number)
    for words, numbers in sorted(found.items(), key=lambda x: -len(x[1])):
        page = min((subprocess.run([args.binary, "short", str(n)], capture_output=True).stdout for n in numbers[:20]), key=len)
        print(f"{len(numbers)} pages, such as {numbers[:4]}: {words}\n    {page!r}")
    print(f"{args.cases} short pages, {sum(map(len, found.values()))} stop the program")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
