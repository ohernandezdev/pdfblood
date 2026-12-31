"""No string that a page draws may come apart in the words of a new build where an old one has it whole.

    python3 -I tools/string_order.py OLD NEW LIST [PART/PARTS [SECONDS [LOG]]]

OLD and NEW are `build/string_order` (`src/string_order.blood`) of two builds, LIST a text file with a path to a PDF on each
line. Files are read one by one within 900 MB and 20 seconds. With a LOG a run goes on where the last one stopped. Ends with 1
if a string is torn that was not."""

import concurrent.futures
import json
import pathlib
import resource
import subprocess
import sys
import time


def limit() -> None:
    resource.setrlimit(resource.RLIMIT_AS, (900 << 20, 900 << 20))


def torn(program: str, path: str) -> set[str] | None:
    """The pairs of glyphs that stand apart in a file, or None where the program did not get to its end."""
    try:
        done = subprocess.run([program, path], capture_output=True, timeout=20, preexec_fn=limit)
    except subprocess.TimeoutExpired:
        return None
    return set(done.stdout.decode().splitlines()) if done.returncode == 0 else None


def main() -> int:
    old, new, listed = sys.argv[1:4]
    part, parts = map(int, (sys.argv[4] if len(sys.argv) > 4 else "0/1").split("/"))
    end = time.time() + float(sys.argv[5]) if len(sys.argv) > 5 else float("inf")
    log = pathlib.Path(sys.argv[6]) if len(sys.argv) > 6 else None
    results = [json.loads(line) for line in log.open()] if log and log.exists() else []
    known = {r["file"] for r in results}
    files = [f for f in pathlib.Path(listed).read_text().splitlines() if f][part::parts]

    def look(path: str) -> dict | None:
        if time.time() > end:
            return None
        a, b = torn(old, path), torn(new, path)
        if a is None or b is None:
            return {"file": path, "read": False, "one": (a is None) != (b is None), "worse": [], "better": 0}
        return {"file": path, "read": True, "one": False, "worse": sorted(b - a), "better": len(a - b)}

    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        for r in pool.map(look, [f for f in files if f not in known]):
            if r:
                results.append(r)
                if log:
                    with log.open("a") as out:
                        out.write(json.dumps(r) + "\n")
    worse = [r for r in results if r["worse"]]
    for r in worse:
        print(f"{r['file']}: {len(r['worse'])} torn, {r['better']} mended; the first: {r['worse'][0]}")
    unread = sum(not r["read"] for r in results)
    one = [r["file"] for r in results if r["one"]]
    for f in one:
        print(f"{f}: only one of the two reads it")
    print(f"{len(results)} of {len(files)} files, {unread} not read by both, {len(worse)} with strings torn, {sum(r['better'] > 0 for r in results)} with strings mended")
    return 1 if worse or one else 0


if __name__ == "__main__":
    sys.exit(main())
