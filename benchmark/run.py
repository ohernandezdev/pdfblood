"""Speed, memory and size of pdfblood and other PDF tools on the public files of files.txt.

  python3 benchmark/run.py                        everything; writes results.json, then run render.py
  python3 benchmark/run.py --engines pdfblood     only these engines; the results of the others stay

Every file is read by a process of its own, and the numbers are medians of --runs runs.
Time: for pdfblood and pdftotext the whole process, start included. For the Python tools only the work:
imports, models and a first small file are done before the clock starts (see worker.py).
Memory: the most that any file needed, summed over the processes of the tool.
Size: the pdfblood binary, or all that `pip install` puts on the disk for a tool.

Linux. Needs uv, and for opendataloader a `java` in PATH; what is missing is left out and said.
"""

import argparse
import datetime
import json
import os
import pathlib
import platform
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
PYTHON = {
    "PyMuPDF": (["text"], "pymupdf==2.3"),
    "pdfplumber": (["text", "tables"], "pdfplumber==0.11.11"),
    "PyMuPDF4LLM": (["markdown"], "pymupdf4llm==2.3"),
    "MarkItDown": (["markdown"], "markitdown[pdf]==0.1.10"),
    "opendataloader": (["markdown"], "opendataloader-pdf==2.7.0"),
}
NATIVE = {"pdfblood": ["text", "tables", "markdown"], "pdftotext": ["text"]}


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


def installed_size(engine: str, binary: pathlib.Path) -> float | None:
    if engine == "pdfblood":
        return binary.stat().st_size / 1e6
    if engine not in PYTHON:
        return None
    packages = files.CACHE / "envs" / engine / "lib"
    return sum(p.stat().st_size for p in packages.rglob("*") if p.is_file() and "__pycache__" not in p.parts) / 1e6


def version(engine: str, binary: pathlib.Path) -> str:
    if engine == "pdfblood":
        return subprocess.run([binary, "--version"], capture_output=True, text=True, check=True).stdout.split()[-1]
    if engine == "pdftotext":
        return subprocess.run(["pdftotext", "-v"], capture_output=True, text=True).stderr.split("\n")[0].split()[-1]
    return PYTHON[engine][1].split("==")[1]


def measure(engine: str, task: str, binary: pathlib.Path, pages: dict[str, int], args: argparse.Namespace) -> dict:
    python = environment(engine) if engine in PYTHON else None
    per_file, peak, failed = {}, 0, []
    for path in files.listed("speed"):
        if python:
            argv = [str(python), "-I", str(HERE / "worker.py"), engine, task, str(path), str(SMALL)]
        elif engine == "pdfblood":
            argv = [str(binary), task, str(path)]
        else:
            argv = ["pdftotext", str(path), "-"]
        times = []
        for _ in range(args.runs):
            seconds, status, output, memory = run(argv, args.timeout, 0.02 if python else None)
            if python and status == 0:
                seconds = json.loads(output.decode().strip().splitlines()[-1])["seconds"]
            # 6: pdfblood read the file and says that something in it is damaged
            if status != 0 and not (engine == "pdfblood" and status == 6):
                failed.append(path.name)
                break
            times.append(seconds)
            peak = max(peak, memory)
        if not python:  # these are over in milliseconds: watched in a run that is not timed
            peak = max(peak, max(run(argv, args.timeout, 0.0005)[3] for _ in range(3)))
        if len(times) == args.runs:
            per_file[path.name] = round(statistics.median(times), 4)
        print(f"{engine} {task} {path.name}: {per_file.get(path.name, 'failed')}", flush=True)
    return {
        "engine": engine,
        "version": version(engine, binary),
        "task": task,
        "seconds": round(sum(per_file.values()), 3),
        "pages": sum(pages[name] for name in per_file),
        "peak_mb": round(peak * 1024 / 1e6, 1),
        "installed_mb": None if (size := installed_size(engine, binary)) is None else round(size, 1),
        "failed": failed,
        "runs": args.runs,
        "date": datetime.date.today().isoformat(),
        "load": round(os.getloadavg()[0], 1),
        "per_file": per_file,
    }


def machine() -> dict:
    cpu = next((line.split(":", 1)[1].strip() for line in pathlib.Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name")), platform.machine())
    memory = int(pathlib.Path("/proc/meminfo").read_text().split()[1]) / 1024**2
    return {"cpu": cpu, "threads": os.cpu_count(), "memory_gb": round(memory), "system": f"Linux {platform.machine()}"}


def main() -> None:
    names = [*NATIVE, *PYTHON]
    machine_kind = {"x86_64": "x64", "aarch64": "arm64"}.get(platform.machine(), platform.machine())
    packed = ROOT / "npm" / "native" / f"linux-{machine_kind}" / "pdfblood"
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--engines", nargs="+", choices=names, default=names)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--timeout", type=float, default=600, help="seconds for one file")
    parser.add_argument("--binary", type=pathlib.Path, default=packed if packed.is_file() else ROOT / "pdfblood",
                        help="default: the one of the npm package if scripts/package.sh has built it, else ./pdfblood")
    args = parser.parse_args()

    files.fetch()
    binary = args.binary.resolve()
    pages = {}
    for path in files.listed("speed"):
        info = subprocess.run([binary, "info", path], capture_output=True, check=True)
        pages[path.name] = json.loads(info.stdout)["page_count"]

    old = json.loads(RESULTS.read_text()) if RESULTS.is_file() else {"results": []}
    for engine in args.engines:
        needs = {"pdftotext": "pdftotext", "opendataloader": "java"}.get(engine, "uv" if engine in PYTHON else None)
        if needs and not shutil.which(needs):
            print(f"{engine} is left out: there is no `{needs}`", file=sys.stderr)
            continue
        for task in NATIVE.get(engine) or PYTHON[engine][0]:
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
