"""Speed, memory and size of pdfblood and other PDF tools on the public files of files.txt.

  python3 benchmark/run.py                        everything; writes results.json, then run render.py
  python3 benchmark/run.py --tasks edit           only editing; also: read, pictures, or one task such as merge
  python3 benchmark/run.py --engines pdfblood     only these engines; the results of the others stay

Every file is read by a process of its own, and the numbers are medians of --runs runs. `merge` is one process that
makes one file of all of them. `split` writes a file for each page, `rotate` turns all pages by 90 degrees, `pictures` writes
the pictures of the pages. What is written is looked at after each measurement: too few pages count as a failure.
Time: for the native programs (pdfblood, pdftotext, qpdf, pdfimages) the whole process, start included. For the tools in Python
and JavaScript only the work: imports, models and a first small file are done before the clock starts (see worker.py).
Memory: the most that any file needed, summed over the processes of the tool.
Size: the pdfblood binary, or all that `pip install` puts on the disk for a tool.

Linux. Needs uv, for opendataloader a `java`, for pdf-lib `node` and `npm`, and in PATH the native programs to compare
with; what is missing is left out and said.
"""

import argparse
import datetime
import json
import os
import pathlib
import platform
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import files  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = HERE / "results.json"
SMALL = ROOT / "tests" / "cases" / "A1-statement.pdf"

# name: (tasks, what pip installs)
EDIT = ["merge", "split", "rotate"]
TASKS = {"read": ["text", "tables", "markdown"], "edit": EDIT, "pictures": ["pictures"]}
PYTHON = {
    "PyMuPDF": (["text", "pictures"], "pymupdf==2.3"),
    "pdfplumber": (["text", "tables"], "pdfplumber==0.11.11"),
    "PyMuPDF4LLM": (["markdown"], "pymupdf4llm==2.3"),
    "MarkItDown": (["markdown"], "markitdown[pdf]==0.1.10"),
    "opendataloader": (["markdown"], "opendataloader-pdf==2.7.0"),
    "pypdf": (EDIT, "pypdf==7.4.2"),
}
JAVASCRIPT = {"pdf-lib": (EDIT, "pdf-lib@1.17.1")}
NATIVE = {"pdfblood": ["text", "tables", "markdown", *EDIT, "pictures"], "pdftotext": ["text"], "qpdf": EDIT, "pdfimages": ["pictures"]}


def children(pid: int) -> list[int]:
    try:
        return [int(x) for x in pathlib.Path(f"/proc/{pid}/task/{pid}/children").read_text().split()]
    except OSError:
        return []


def watch(pid: int, pause: float, done: threading.Event, peaks: dict[int, int]) -> None:
    """Keeps the peak resident memory, in KiB, of `pid` and of every process under it."""
    while not done.is_set():
        todo = [pid]
        while todo:
            one = todo.pop()
            todo += children(one)
            try:
                status = pathlib.Path(f"/proc/{one}/status").read_text()
            except OSError:
                continue
            if "VmHWM:" in status:
                peaks[one] = max(peaks.get(one, 0), int(status.split("VmHWM:")[1].split()[0]))
        time.sleep(pause)


def run(argv: list[str], timeout: float, pause: float | None) -> tuple[float, int, bytes, int]:
    """Seconds, exit status, output and peak memory in KiB (0 when `pause` is None: not watched)."""
    peaks: dict[int, int] = {}
    done = threading.Event()
    start = time.perf_counter()
    process = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
    watcher = None
    if pause is not None:
        watcher = threading.Thread(target=watch, args=(process.pid, pause, done, peaks))
        watcher.start()
    killer = threading.Timer(timeout, lambda: os.killpg(process.pid, 9))
    killer.start()
    output = process.stdout.read()
    status = process.wait()
    seconds = time.perf_counter() - start
    killer.cancel()
    done.set()
    if watcher:
        watcher.join()
    return seconds, status, output, sum(peaks.values())


def environment(engine: str) -> pathlib.Path:
    """The Python of an environment that holds this engine and nothing else."""
    home = files.CACHE / "envs" / engine
    package = PYTHON[engine][1]
    mark = home / "installed"
    if not mark.is_file() or mark.read_text() != package:
        subprocess.run(["uv", "venv", "--quiet", "--clear", "--python", "3.12", home], check=True)
        subprocess.run(["uv", "pip", "install", "--quiet", "--python", home / "bin" / "python", package], check=True)
        mark.write_text(package)
    return home / "bin" / "python"


def modules(engine: str) -> pathlib.Path:
    """The folder with the packages of a JavaScript engine."""
    home, package = files.CACHE / "envs" / engine, JAVASCRIPT[engine][1]
    if not (home / "node_modules").is_dir():
        home.mkdir(parents=True, exist_ok=True)
        subprocess.run(["npm", "install", "--silent", "--no-audit", "--no-fund", "--prefix", home, package], check=True)
    return home / "node_modules"


def installed_size(engine: str, binary: pathlib.Path) -> float | None:
    if engine == "pdfblood":
        return binary.stat().st_size / 1e6
    if engine not in PYTHON and engine not in JAVASCRIPT:
        return None
    packages = files.CACHE / "envs" / engine / ("lib" if engine in PYTHON else "node_modules")
    return sum(p.stat().st_size for p in packages.rglob("*") if p.is_file() and "__pycache__" not in p.parts) / 1e6


def version(engine: str, binary: pathlib.Path) -> str:
    if engine == "pdfblood":
        return subprocess.run([binary, "--version"], capture_output=True, text=True, check=True).stdout.split()[-1]
    if engine in ("pdftotext", "pdfimages"):
        return subprocess.run([engine, "-v"], capture_output=True, text=True).stderr.split("\n")[0].split()[-1]
    if engine == "qpdf":
        return subprocess.run([engine, "--version"], capture_output=True, text=True).stdout.split("\n")[0].split()[-1]
    return re.split("==|@", (PYTHON | JAVASCRIPT)[engine][1])[1]


def command(engine: str, task: str, binary: pathlib.Path, paths: list[pathlib.Path], out: pathlib.Path) -> list[str]:
    """How a tool is called for one measurement."""
    one, new = str(paths[0]), str(out / "new.pdf")
    if engine in PYTHON:
        return [str(environment(engine)), "-I", str(HERE / "worker.py"), engine, task, str(SMALL), str(out), *map(str, paths)]
    if engine in JAVASCRIPT:
        return ["node", str(HERE / "worker.mjs"), str(modules(engine)), task, str(SMALL), str(out), *map(str, paths)]
    return {
        "pdfblood": {
            "merge": [str(binary), "merge", *map(str, paths), "-o", new],
            "split": [str(binary), "split", one, "-o", str(out)],
            "rotate": [str(binary), "rotate", one, "--by", "90", "-o", new],
            "pictures": [str(binary), "images", one, "-o", str(out)],
        }.get(task, [str(binary), task, one]),
        "qpdf": {
            "merge": ["qpdf", "--empty", "--pages", *map(str, paths), "--", new],
            "split": ["qpdf", "--split-pages", one, str(out / "%d.pdf")],
            "rotate": ["qpdf", "--rotate=+90", one, new],
        }.get(task),
        "pdftotext": ["pdftotext", one, "-"],
        "pdfimages": ["pdfimages", "-all", one, str(out / "p")],
    }[engine]


def complete(task: str, binary: pathlib.Path, out: pathlib.Path, pages: int) -> bool:
    """Whether what a tool wrote has the pages that it should have."""
    if task not in EDIT:
        return True
    made = list(out.glob("*.pdf"))
    if task == "split":
        return len(made) == pages
    if len(made) != 1:
        return False
    info = subprocess.run([binary, "info", made[0]], capture_output=True)
    return bool(info.stdout) and json.loads(info.stdout)["page_count"] == pages


def load() -> float:
    return round(os.getloadavg()[0], 1)


def measure(engine: str, task: str, binary: pathlib.Path, pages: dict[str, int], args: argparse.Namespace) -> dict:
    native, before = engine in NATIVE, load()
    per_file, peak, failed, written, made = {}, 0, [], 0, 0
    listed = files.listed("speed")
    out = files.CACHE / "out"

    def once(argv: list[str], pause: float | None) -> tuple[float, int, bytes, int]:
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        return run(argv, args.timeout, pause)

    for name, paths in [("all files", listed)] if task == "merge" else [(p.name, [p]) for p in listed]:
        argv = command(engine, task, binary, paths, out)
        count = sum(pages[p.name] for p in paths)
        times = []
        for _ in range(args.runs):
            seconds, status, output, memory = once(argv, None if native else 0.02)
            if not native and status == 0:
                seconds = json.loads(output.decode().strip().splitlines()[-1])["seconds"]
            # pdfblood (6) and qpdf (3) say so when something in the file is damaged, and do their work
            if (status != 0 and (engine, status) not in (("pdfblood", 6), ("qpdf", 3))) or not complete(task, binary, out, count):
                failed.append(name)
                break
            times.append(seconds)
            peak = max(peak, memory)
        results = [p.stat().st_size for p in out.rglob("*") if p.is_file()]
        written, made = written + sum(results), made + len(results)
        if native:  # these are over in milliseconds: watched in a run that is not timed
            peak = max(peak, max(once(argv, 0.0005)[3] for _ in range(3)))
        if len(times) == args.runs:
            per_file[name] = round(statistics.median(times), 4)
        print(f"{engine} {task} {name}: {per_file.get(name, 'failed')}", flush=True)
    shutil.rmtree(out, ignore_errors=True)
    return {
        "engine": engine,
        "version": version(engine, binary),
        "task": task,
        "seconds": round(sum(per_file.values()), 3),
        "pages": sum(pages[name] for name in per_file if name in pages) or sum(pages.values()),
        **({"files_written": made, "written_mb": round(written / 1e6, 1)} if task in (*EDIT, "pictures") else {}),
        "peak_mb": round(peak * 1024 / 1e6, 1),
        "installed_mb": None if (size := installed_size(engine, binary)) is None else round(size, 1),
        "failed": failed,
        "runs": args.runs,
        "date": datetime.date.today().isoformat(),
        "load_before": before,
        "load": load(),
        "per_file": per_file,
    }


def machine() -> dict:
    cpu = next((line.split(":", 1)[1].strip() for line in pathlib.Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name")), platform.machine())
    memory = int(pathlib.Path("/proc/meminfo").read_text().split()[1]) / 1024**2
    return {"cpu": cpu, "threads": os.cpu_count(), "memory_gb": round(memory), "system": f"Linux {platform.machine()}"}


def main() -> None:
    names = [*NATIVE, *PYTHON, *JAVASCRIPT]
    machine_kind = {"x86_64": "x64", "aarch64": "arm64"}.get(platform.machine(), platform.machine())
    packed = ROOT / "npm" / "native" / f"linux-{machine_kind}" / "pdfblood"
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--engines", nargs="+", choices=names, default=names)
    parser.add_argument("--tasks", nargs="+", choices=[*dict.fromkeys([*TASKS, *(t for group in TASKS.values() for t in group)])], default=[*TASKS])
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--timeout", type=float, default=600, help="seconds for one file")
    parser.add_argument("--binary", type=pathlib.Path, default=packed if packed.is_file() else ROOT / "pdfblood",
                        help="default: the one of the npm package if scripts/package.sh has built it, else ./pdfblood")
    args = parser.parse_args()

    wanted = {t for name in args.tasks for t in TASKS.get(name, [name])}

    files.fetch()
    binary = args.binary.resolve()
    pages = {}
    for path in files.listed("speed"):
        info = subprocess.run([binary, "info", path], capture_output=True, check=True)
        pages[path.name] = json.loads(info.stdout)["page_count"]

    print(f"load of the computer: {load()} on {os.cpu_count()} threads; it should be idle", flush=True)
    old = json.loads(RESULTS.read_text()) if RESULTS.is_file() else {"results": []}
    for engine in args.engines:
        needs = {"pdfblood": None, "opendataloader": "java", "pdf-lib": "npm"}.get(engine, "uv" if engine in PYTHON else engine)
        if needs and not shutil.which(needs):
            print(f"{engine} is left out: there is no `{needs}`", file=sys.stderr)
            continue
        for task in NATIVE.get(engine) or (PYTHON | JAVASCRIPT)[engine][0]:
            if task not in wanted:
                continue
            row = measure(engine, task, binary, pages, args)
            old["results"] = [r for r in old["results"] if (r["engine"], r["task"]) != (engine, task)] + [row]
            if engine == "pdfblood":
                changed = subprocess.run(["git", "status", "--porcelain", "--", "src"], cwd=ROOT, capture_output=True, text=True).stdout
                old["commit"] = subprocess.run(["git", "log", "-1", "--format=%h", "--", "src"], cwd=ROOT, capture_output=True, text=True).stdout.strip() + ("+" if changed else "")
                old["binary"] = "npm package" if binary == packed.resolve() else "local build"
            old |= {"machine": machine(), "files": len(pages), "pages": sum(pages.values())}
            RESULTS.write_text(json.dumps(old, indent=1) + "\n")


if __name__ == "__main__":
    main()
