"""Builds a program once for the same sources, and hands it to whoever asks for it again, in this checkout or another.

    python3 -I scripts/built.py OUT blood build ... -o OUT

What was built stands outside the repository, by a digest of everything that goes into it: the packages that workspace.blood names and
.blood-version as they are now, committed or not, the command, the compiler with clang and lld, and the environment that Blood looks at. Beside OUT, in OUT.made,
stands what it is: commit, compiler, command and digest. A file that no longer has its digest is built anew, and so is all with
PDFBLOOD_BUILD_ANEW=1."""

import fcntl
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
# as long as a release takes; each is some eleven megabytes
DAYS, MOST = 14, 60


def said(*command: str) -> str:
    try:
        r = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else "none"
    except OSError:
        return "none"


def digest(path: pathlib.Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def sources() -> list[str]:
    """What the compiler reads, of every package of the workspace."""
    space = (ROOT / "workspace.blood").read_text(encoding="utf-8")
    members = re.search(r"members:\s*\[([^\]]*)\]", space)
    if not members or not (names := re.findall(r'"([^"]+)"', members[1])):
        sys.exit("workspace.blood names no members")
    return ["workspace.blood", ".blood-version", *(f"{pathlib.PurePosixPath(m) / part}" for m in names for part in ("src", "package.blood"))]


def inputs(command: list[str]) -> dict:
    h = hashlib.sha256()
    for path in [p for s in sources() for p in ([ROOT / s] if (ROOT / s).is_file() else sorted(p for p in (ROOT / s).rglob("*") if p.is_file()))]:
        h.update(f"{path.relative_to(ROOT).as_posix()}\0{digest(path)}\n".encode())
    # Blood reads its own variables, and a sysroot has the digest of what it was made of in its name
    env = {k: v for k, v in sorted(os.environ.items()) if k.startswith(("BLOOD_", "CFLAGS", "LDFLAGS")) and k not in ("BLOOD_JOBS", "BLOOD_TOOLCHAIN", "BLOOD_NO_VERDICT_CACHE")}
    if "BLOOD_MUSL_SYSROOT" in env:
        env["BLOOD_MUSL_SYSROOT"] = pathlib.Path(env["BLOOD_MUSL_SYSROOT"]).name
    return {"sources": h.hexdigest(), "command": command, "compiler": said("blood", "--version"), "clang": said("clang", "--version").split("\n")[0], "lld": said("ld.lld", "--version"), "environment": env}


def main() -> int:
    if len(sys.argv) < 4:
        print(__doc__, file=sys.stderr)
        return 2
    out, command = pathlib.Path(sys.argv[1]), sys.argv[2:]
    prefix = os.environ.get("PDFBLOOD_RUN_PREFIX", "").split()
    made_of = inputs([w for k, w in enumerate(command) if w != "-o" and command[k - 1] != "-o"])
    key = hashlib.sha256(json.dumps(made_of, sort_keys=True).encode()).hexdigest()[:32]
    cache = pathlib.Path(os.environ.get("PDFBLOOD_BUILD_CACHE") or pathlib.Path(os.environ.get("XDG_CACHE_HOME") or pathlib.Path.home() / ".cache") / "pdfblood-build") / "built"
    cache.mkdir(parents=True, exist_ok=True)
    here, note = cache / key, out.with_name(out.name + ".made")
    # a second one that wants the same waits for the first and takes what it made
    with (cache / f"{key}.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            made = json.loads((here / "made.json").read_text())
            good = digest(here / "program") == made["sha256"] and not os.environ.get("PDFBLOOD_BUILD_ANEW")
        except (OSError, ValueError, KeyError):
            good = False
        out.parent.mkdir(parents=True, exist_ok=True)
        if not good:
            began = time.monotonic()
            note.unlink(missing_ok=True)
            code = subprocess.run([*prefix, *command], cwd=ROOT).returncode
            if code:
                return code
            if inputs(made_of["command"]) != made_of:
                print(f"{out}: the sources changed while it was built", file=sys.stderr)
                return 1
            made = {"commit": said("git", "rev-parse", "HEAD"), "changes": bool(said("git", "status", "--porcelain", "--", *sources())), **made_of, "sha256": digest(out), "seconds": round(time.monotonic() - began)}
            part = cache / f"{key}.{os.getpid()}"
            part.mkdir()
            shutil.copy2(out, part / "program")
            (part / "made.json").write_text(json.dumps(made, indent=1))
            shutil.rmtree(here, ignore_errors=True)
            part.rename(here)
        else:
            # a new file, as the old one may be running
            part = out.with_name(f"{out.name}.{os.getpid()}")
            shutil.copy2(here / "program", part)
            part.replace(out)
            os.utime(here)
    note.write_text(json.dumps(made, indent=1))
    print(f"{out}: {'the one of' if good else 'built from'} {made['commit'][:12]}{' with changes' if made['changes'] else ''}, {made['compiler']}, {' '.join(made['command'][2:]) or 'as usual'}")
    kept = sorted((d for d in cache.iterdir() if d.is_dir()), key=lambda d: -d.stat().st_mtime)
    for old in [*kept[MOST:], *(d for d in kept[:MOST] if time.time() - d.stat().st_mtime > DAYS * 86400)]:
        shutil.rmtree(old, ignore_errors=True)
        (cache / f"{old.name}.lock").unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
