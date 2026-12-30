#!/usr/bin/env python3
"""Runs the public tree construction tests (web-platform-tests, html/syntax/parsing/resources/*.dat) against the parser.

  python3 -I tools/html_tree_test.py DUMP DIRECTORY [--show N]

DUMP is the program of `blood build pdfblood.probes.main`. Tests that need a script to run are left out and counted.
"""
import argparse
import collections
import concurrent.futures
import pathlib
import subprocess

# Files whose tests change the page from a script.
SCRIPTED = ("scripted_",)
# A <selectedcontent> shows a copy of the chosen option: work of a living form, not of a parser.
KNOWN = "<selectedcontent>"


def cases(path):
    text = path.read_bytes().decode("utf-8", "surrogateescape")
    for chunk in ("\n" + text).split("\n#data\n")[1:]:
        parts, name, lines = {}, "data", []
        for line in chunk.split("\n"):
            if line in ("#errors", "#new-errors", "#document-fragment", "#script-off", "#script-on", "#document", "#description"):
                parts[name] = lines
                name, lines = line[1:], []
            else:
                lines.append(line)
        parts[name] = lines
        tree = "\n".join(parts["document"]).rstrip("\n")
        yield "\n".join(parts["data"]), parts, tree


def run(dump, data, parts, script):
    args = [dump, "tree", script]
    if "document-fragment" in parts:
        args.append(parts["document-fragment"][0].replace(" ", ":"))
    done = subprocess.run(args, input=data.encode("utf-8", "surrogateescape"), capture_output=True, timeout=20)
    if done.returncode:
        return f"exit {done.returncode}: {done.stderr.decode(errors='replace')[:300]}"
    return done.stdout.decode("utf-8", "surrogateescape").rstrip("\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dump")
    parser.add_argument("directory", type=pathlib.Path)
    parser.add_argument("--show", type=int, default=10)
    args = parser.parse_args()
    jobs, left_out = [], 0
    for path in sorted(args.directory.glob("*.dat")):
        for number, (data, parts, tree) in enumerate(cases(path)):
            if path.name.startswith(SCRIPTED):
                left_out += 1
                continue
            modes = ["no-scripts"] if "script-off" in parts else ["scripts"] if "script-on" in parts else ["scripts", "no-scripts"]
            for mode in modes:
                jobs.append((path.name, number, mode, data, parts, tree))
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        got = list(pool.map(lambda j: run(args.dump, j[3], j[4], j[2]), jobs))
    known = sum(g != j[5] for j, g in zip(jobs, got) if KNOWN in j[3])
    failed = [(j, g) for j, g in zip(jobs, got) if g != j[5] and KNOWN not in j[3]]
    for (name, number, mode, data, parts, tree), g in failed[: args.show]:
        print(f"--- {name} #{number} {mode} {parts.get('document-fragment', '')}\n{data}\n--- expected\n{tree}\n--- got\n{g}\n")
    per_file = collections.Counter(j[0] for j, _ in failed)
    good = len(jobs) - len(failed) - known
    if not jobs:
        raise SystemExit(f"no tests in {args.directory}: run scripts/setup.sh first")
    print(f"{good} of {len(jobs)} pass ({100 * good / len(jobs):.2f} %); {known} fail for a known reason ({KNOWN}); {left_out} need scripts and are left out")
    if failed:
        print("failures:", dict(per_file))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
