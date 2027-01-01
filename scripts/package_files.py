"""Makes everything that is published of a version from its built programs. Publishes nothing. scripts/package.sh calls it.

  package_files.py versions                      the version, once every file that names it agrees
  package_files.py make PROGRAMS OUT COMMIT      PROGRAMS/linux-x64/pdfblood, .../win32-x64/pdfblood.exe, and so on
  package_files.py check OUT [PROGRAMS]          that a release is complete, and that each package holds what `make` makes of its
                                                 commit and of the programs in the archives, and nothing else; prints the
                                                 version, and on standard error the rest
  package_files.py unpack OUT                    puts the packages in OUT/github/registry-packages.tar where `make` had them
  package_files.py npm OUT                       the packages that npm does not have, `pdfblood` last; an error when it has others
  package_files.py wait OUT SECONDS              until npm shows all packages with the programs, but `pdfblood`
  package_files.py pypi OUT                      the same for the files of PyPI, the source package last

The folders of PROGRAMS have npm's names for the kinds of computers. What is made of the same programs and the same commit is
the same to the byte: no clock, user or path gets in. PROGRAMS/wasm/pdfblood.wasm is the WebAssembly module, from scripts/wasm.sh;
the package `pdfblood` holds it with what scripts/wasm_files.py makes beside it.

  OUT/github     one archive for each kind, install.sh, install.ps1, registry-packages.tar, and SHA256SUMS over all of them.
                 The program for the Mac is there a second time, as the bottle that the Homebrew formula names.
                 The tar holds everything below: .github/workflows/release.yml publishes npm and PyPI from it
  OUT/npm        pdfblood, and one package for each kind with only its program
  OUT/pypi       one wheel for each kind, and a source package that only says that there is no wheel
  OUT/homebrew, OUT/scoop, OUT/winget     what those need, with the addresses and checksums of the archives
  OUT/commit     the commit it was made from
"""

import base64
import gzip
import hashlib
import io
import json
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from typing import Dict, List, NamedTuple, Tuple

CHECKOUT = pathlib.Path(__file__).resolve().parent.parent
# where the texts are taken from; `check` sets it to those of the release's commit
ROOT = CHECKOUT
REPOSITORY = "https://github.com/ohernandezdev/pdfblood"
HOMEPAGE = "https://pdfblood.com"
NOTICES = ["LICENSE", "THIRD_PARTY.md"]
WASM = "pdfblood-wasm"
PACKAGES = "registry-packages.tar"
NPM = os.environ.get("PDFBLOOD_NPM", "https://registry.npmjs.org")  # another one only in scripts/package_test_trusted.sh
PYPI = "https://pypi.org/pypi/pdfblood"


class Kind(NamedTuple):
    npm: str  # process.platform-process.arch
    release: str  # in the names of the archives
    words: str
    # The Linux programs are static: they need neither glibc nor musl, only a kernel, so one wheel is for both. 2.17 and
    # 1.1 are the oldest that current versions of pip name.
    wheel: str
    program: str = "pdfblood"
    # npm refused the plain name of the one for Windows as spam; a scope belongs to its owner
    scope: str = ""

    @property
    def package(self) -> str:
        return f"{self.scope}pdfblood-{self.npm}"

    def packed(self, number: str) -> str:
        """The name that `npm pack` gives the file."""
        return f"{self.package.replace('@', '').replace('/', '-')}-{number}.tgz"


KINDS = [
    Kind("linux-x64", "linux-x64", "Linux on x86-64", "manylinux_2_17_x86_64.manylinux2014_x86_64.musllinux_1_1_x86_64"),
    Kind("linux-arm64", "linux-arm64", "Linux on arm64", "manylinux_2_17_aarch64.manylinux2014_aarch64.musllinux_1_1_aarch64"),
    Kind("darwin-arm64", "macos-arm64", "macOS 15 or later on Apple silicon", "macosx_15_0_arm64"),
    Kind("win32-x64", "windows-x64", "Windows on x86-64", "win_amd64", "pdfblood.exe", "@ohernandezdev/"),
]


def version() -> str:
    """The version in the program's source; an error when another file says something else."""
    named = {}
    for file, pattern in {
        "src/cli.blood": r'^pub const VERSION: str = "(.*)"$',
        "package.blood": r'^\s*version: "(.*)"$',
        "npm/package.json": r'^  "version": "(.*)",$',
        "python/pdfblood/__init__.py": r'^__version__ = "(.*)"$',
        "skills/.claude-plugin/plugin.json": r'^  "version": "(.*)",$',
        "plugin.json": r'^  "version": "(.*)",$',
        "README.md": r"\bIt is version (\d+\.\d+\.\d+)\b",
    }.items():
        found = re.findall(pattern, (ROOT / file).read_text(encoding="utf-8"), flags=re.M)
        # the README need not say it
        if found or file != "README.md":
            named[file] = found[0] if len(found) == 1 else f"{len(found)} versions"
    pinned, declared = (ROOT / ".blood-version").read_text(encoding="utf-8").strip(), re.findall(r'^\s*toolchain: "(.*)"$', (ROOT / "workspace.blood").read_text(encoding="utf-8"), flags=re.M)
    if declared != [pinned]:
        sys.exit(f"workspace.blood names the compiler {', '.join(declared) or 'not at all'}, and .blood-version {pinned}")
    if len(set(named.values())) != 1 or not re.fullmatch(r"\d+\.\d+\.\d+", named["src/cli.blood"]):
        sys.exit("the files do not agree on the version:\n" + "\n".join(f"  {file}: {v}" for file, v in named.items()))
    return named["src/cli.blood"]


def kind_of(program: bytes) -> str:
    """The kind of computer a program is for, from its header; how it is linked is part of it."""
    if program[:4] == b"\x7fELF":
        machine = struct.unpack_from("<H", program, 18)[0]
        table, size, count = struct.unpack_from("<Q", program, 32)[0], *struct.unpack_from("<HH", program, 54)
        # an interpreter (3) means that it needs the C library of some distribution
        if any(struct.unpack_from("<I", program, table + k * size)[0] == 3 for k in range(count)):
            return "a Linux program that is not static"
        return {62: "linux-x64", 183: "linux-arm64"}.get(machine, f"Linux on machine {machine}")
    if program[:4] == b"\xcf\xfa\xed\xfe":
        at, commands = 32, struct.unpack_from("<I", program, 16)[0]
        for _ in range(commands):
            command, length = struct.unpack_from("<II", program, at)
            if command == 0x32 and struct.unpack_from("<I", program, at + 12)[0] > 15 << 16:
                return "a macOS program for a later version than 15"
            at += length
        return {0x0100000C: "darwin-arm64"}.get(struct.unpack_from("<I", program, 4)[0], "macOS on another processor")
    if program[:2] == b"MZ":
        header = struct.unpack_from("<I", program, 60)[0]
        return {0x8664: "win32-x64"}.get(struct.unpack_from("<H", program, header + 4)[0], "Windows on another processor")
    return "no program"


# ---- Archives that do not depend on when and where they are made ----


def tar_of(files: Dict[str, Tuple[bytes, int]], time: int) -> bytes:
    held = io.BytesIO()
    with tarfile.open(fileobj=held, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, (data, mode) in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode, info.mtime = len(data), mode, time
            tar.addfile(info, io.BytesIO(data))
    return held.getvalue()


def tar_gz(path: pathlib.Path, files: Dict[str, Tuple[bytes, int]], time: int) -> None:
    path.write_bytes(gzip.compress(tar_of(files, time), 9, mtime=0))


def zip_file(path: pathlib.Path, files: Dict[str, Tuple[bytes, int]], stamp: Tuple[int, int, int, int, int, int]) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, (data, mode) in files.items():
            info = zipfile.ZipInfo(name, stamp)
            info.create_system = 3  # so that the mode counts, on whatever system this runs
            info.external_attr = (0o100000 | mode) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)


# ---- What each place takes ----


def absolute_links(text: str, number: str) -> str:
    """The README with its links to files of the repository written out: PyPI does not know where they lead."""
    return re.sub(r"\]\((?!https?:|#|mailto:)([^)\s]+)\)", rf"]({REPOSITORY}/blob/v{number}/\1)", text)


def metadata(number: str) -> bytes:
    about = json.loads((ROOT / "npm" / "package.json").read_text(encoding="utf-8"))
    head = [
        "Metadata-Version: 2.4",
        "Name: pdfblood",
        f"Version: {number}",
        "Summary: Read, edit and make PDFs from Python and the command line: text, tables, Markdown, forms, redaction, and HTML to PDF without a browser",
        f"Author: {about['author']['name']}",
        "License-Expression: MIT",
        *(f"License-File: {name}" for name in NOTICES),
        f"Project-URL: Homepage, {HOMEPAGE}",
        f"Project-URL: Source, {REPOSITORY}",
        f"Project-URL: Documentation, {REPOSITORY}/blob/v{number}/docs/python.md",
        f"Project-URL: Issues, {REPOSITORY}/issues",
        f"Keywords: {','.join(word for word in about['keywords'] if word not in ('typescript', 'wasm'))}",
        "Classifier: Development Status :: 4 - Beta",
        "Classifier: Environment :: Console",
        "Classifier: Intended Audience :: Developers",
        "Classifier: Intended Audience :: End Users/Desktop",
        "Classifier: Operating System :: MacOS :: MacOS X",
        "Classifier: Operating System :: Microsoft :: Windows",
        "Classifier: Operating System :: POSIX :: Linux",
        "Classifier: Programming Language :: Python :: 3",
        "Classifier: Topic :: Office/Business",
        "Classifier: Topic :: Software Development :: Libraries :: Python Modules",
        "Classifier: Topic :: Text Processing",
        "Classifier: Topic :: Text Processing :: Markup :: HTML",
        "Classifier: Topic :: Text Processing :: Markup :: Markdown",
        "Classifier: Topic :: Utilities",
        "Classifier: Typing :: Typed",
        "Requires-Python: >=3.9",
        "Description-Content-Type: text/markdown",
    ]
    return ("\n".join(head) + "\n\n" + absolute_links((ROOT / "README.md").read_text(encoding="utf-8"), number)).encode()


def wheel(out: pathlib.Path, kind: Kind, program: bytes, number: str) -> None:
    info = f"pdfblood-{number}.dist-info"
    tag = f"py3-none-{kind.wheel}"
    files: Dict[str, Tuple[bytes, int]] = {}
    for path in sorted((ROOT / "python" / "pdfblood").iterdir()):
        if path.suffix == ".py" or path.name == "py.typed":
            files[f"pdfblood/{path.name}"] = (path.read_bytes(), 0o644)
    # pip and uv put what is in `scripts` beside the python of the environment, as it is: the command starts without Python
    files[f"pdfblood-{number}.data/scripts/{kind.program}"] = (program, 0o755)
    files[f"{info}/METADATA"] = (metadata(number), 0o644)
    tags = "".join(f"Tag: py3-none-{one}\n" for one in kind.wheel.split("."))
    files[f"{info}/WHEEL"] = (f"Wheel-Version: 1.0\nGenerator: pdfblood\nRoot-Is-Purelib: false\n{tags}".encode(), 0o644)
    for name in NOTICES:
        files[f"{info}/licenses/{name}"] = ((ROOT / name).read_bytes(), 0o644)
    record = ""
    for name, (data, _) in files.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        record += f"{name},sha256={digest},{len(data)}\n"
    files[f"{info}/RECORD"] = (f"{record}{info}/RECORD,,\n".encode(), 0o644)
    # the date is not looked at, and must not be before 1980
    zip_file(out / f"pdfblood-{number}-{tag}.whl", files, (1980, 1, 1, 0, 0, 0))


def no_wheel(out: pathlib.Path, kinds: List[Kind], number: str, time: int) -> None:
    top = f"pdfblood-{number}"
    files = {f"{top}/PKG-INFO": (metadata(number), 0o644)}
    for name in ("pyproject.toml", "no_build.py"):
        text = (ROOT / "python" / "sdist" / name).read_text(encoding="utf-8").replace("@VERSION@", number)
        text = text.replace("@KINDS@", ", ".join(kind.words for kind in kinds))
        files[f"{top}/{name}"] = (text.encode(), 0o644)
    for name in NOTICES:
        files[f"{top}/{name}"] = ((ROOT / name).read_bytes(), 0o644)
    tar_gz(out / f"{top}.tar.gz", files, time)


def npm(out: pathlib.Path, kinds: List[Kind], programs: Dict[str, bytes], module: bytes, number: str) -> None:
    about = json.loads((ROOT / "npm" / "package.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as place:
        folders = []
        for kind in kinds:
            system, processor = kind.npm.split("-")
            name = kind.package
            folder = pathlib.Path(place, f"pdfblood-{kind.npm}")
            folder.mkdir()
            shared = {key: about[key] for key in ("license", "author", "homepage", "repository", "bugs")}
            package = {"name": name, "version": number, "description": f"The pdfblood program for {kind.words}", **shared}
            # Yarn's Plug'n'Play would keep the program inside an archive, where it cannot be started
            package |= {"os": [system], "cpu": [processor], "files": [kind.program, *NOTICES], "preferUnplugged": True}
            (folder / "package.json").write_text(json.dumps(package, indent=2) + "\n")
            (folder / kind.program).write_bytes(programs[kind.npm])
            (folder / kind.program).chmod(0o755)
            readme = (ROOT / "npm" / "platform.md").read_text().replace("@NAME@", name).replace("@KIND@", kind.words)
            (folder / "README.md").write_text(readme)
            folders.append(folder)
        main = pathlib.Path(place, "pdfblood")
        (main / "bin").mkdir(parents=True)
        shutil.copy(ROOT / "npm" / "bin" / "pdfblood.js", main / "bin")
        shutil.copytree(ROOT / "npm" / "lib", main / "lib")
        (main / "wasm").mkdir()
        pathlib.Path(place, "module").write_bytes(module)
        subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "wasm_files.py"), str(pathlib.Path(place, "module")), str(main / "lib"), str(main / "wasm")], check=True, stdout=subprocess.DEVNULL)
        (main / "bin" / "pdfblood.js").chmod(0o755)
        shutil.copy(ROOT / "README.md", main)
        about["version"] = number
        about["optionalDependencies"] = {kind.package: number for kind in kinds}
        (main / "package.json").write_text(json.dumps(about, indent=2) + "\n")
        for folder in [*folders, main]:
            for name in NOTICES:
                shutil.copy(ROOT / name, folder)
            subprocess.run(["npm", "pack", str(folder), "--pack-destination", str(out), "--silent"], check=True, stdout=subprocess.DEVNULL, cwd=place)


def bottle(out: pathlib.Path, program: bytes, number: str, tag: str, time: int) -> None:
    """A program as Homebrew packs its own, in the folder that it gets there. `tag` is the oldest system that it is for, in Homebrew's words."""
    top = f"pdfblood/{number}"
    files = {f"{top}/bin/pdfblood": (program, 0o755)} | {f"{top}/{name}": ((ROOT / name).read_bytes(), 0o644) for name in NOTICES}
    tar_gz(out / f"pdfblood-{number}.{tag}.bottle.tar.gz", files, time)


def github(out: pathlib.Path, kinds: List[Kind], programs: Dict[str, bytes], module: bytes, number: str, time: int) -> Dict[str, str]:
    """The archives and installers of the release; their checksums by name."""
    for kind in kinds:
        top = f"pdfblood-{kind.release}"
        files = {f"{top}/{kind.program}": (programs[kind.npm], 0o755)}
        files |= {f"{top}/{name}": ((ROOT / name).read_bytes(), 0o644) for name in NOTICES}
        if kind.npm.startswith("win32"):
            zip_file(out / f"{top}.zip", files, (1980, 1, 1, 0, 0, 0))
        else:
            tar_gz(out / f"{top}.tar.gz", files, time)
        # versions up to 0.8.0 have a formula without a bottle, and a release without one
        poured = re.search(r"pdfblood-@VERSION@\.(\w+)\.bottle\.tar\.gz", (ROOT / "packaging" / "homebrew" / "pdfblood.rb").read_text(encoding="utf-8"))
        if kind.npm == "darwin-arm64" and poured:
            bottle(out, programs[kind.npm], number, poured[1], time)
    tar_gz(out / f"{WASM}.tar.gz", {f"{WASM}/pdfblood.wasm": (module, 0o644)} | {f"{WASM}/{name}": ((ROOT / name).read_bytes(), 0o644) for name in NOTICES}, time)
    for name in ("install.sh", "install.ps1"):
        shutil.copy(ROOT / "scripts" / name, out)
    return sums_of(out)


def sums_of(folder: pathlib.Path) -> Dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir()) if p.name != "SHA256SUMS"}


def sums_text(sums: Dict[str, str]) -> str:
    return "".join(f"{digest}  {name}\n" for name, digest in sums.items())


def beside_github(out: pathlib.Path) -> Dict[str, Tuple[bytes, int]]:
    """What goes elsewhere than into the release on GitHub, by its path in OUT."""
    files = sorted(p for p in out.rglob("*") if p.is_file() and p.parent.name != "github")
    return {p.relative_to(out).as_posix(): (p.read_bytes(), 0o644) for p in files}


def fill(out: pathlib.Path, source: str, number: str, sums: Dict[str, str]) -> None:
    """The templates of `packaging/`, for those whose archives are all there."""
    (out / source).mkdir()
    for path in sorted((ROOT / "packaging" / source).iterdir()):
        text = path.read_text(encoding="utf-8").replace("@VERSION@", number)
        missing = [name for name in re.findall(r"@SHA256:(.*?)@", text) if name not in sums]
        if missing:
            shutil.rmtree(out / source)
            print(f"{source} is left out: there is no {', '.join(missing)}")
            return
        text = re.sub(r"@SHA256:(.*?)@", lambda m: sums[m[1]], text)
        (out / source / path.name).write_text(text, encoding="utf-8")


def git(*words: str) -> bytes:
    return subprocess.run(["git", *words], cwd=CHECKOUT, capture_output=True, check=True).stdout


def wanted(program: bytes, kind: Kind, number: str, name: str) -> None:
    if kind_of(program) != kind.npm:
        sys.exit(f"{name} is {kind_of(program)}")
    # the ones that cannot be started here are at least searched for it
    if number.encode() not in program:
        sys.exit(f"{name} is not version {number}")


def wanted_module(module: bytes, number: str, name: str) -> None:
    if module[:8] != b"\0asm\1\0\0\0":
        sys.exit(f"{name} is no WebAssembly module")
    if number.encode() not in module:
        sys.exit(f"{name} is not version {number}")


def fill_all(out: pathlib.Path, commit: str, programs: Dict[str, bytes], module: bytes, number: str, sums: "Dict[str, str] | None" = None) -> None:
    """Everything but the packages' tar and SHA256SUMS. `sums` stand in the formula and the manifests for those of the archives."""
    time = int(git("show", "-s", "--format=%ct", commit))
    kinds = [kind for kind in KINDS if kind.npm in programs]
    for folder in ("github", "npm", "pypi"):
        (out / folder).mkdir(parents=True)
    (out / "commit").write_text(commit + "\n")
    made = github(out / "github", kinds, programs, module, number, time)
    npm(out / "npm", kinds, programs, module, number)
    for kind in kinds:
        wheel(out / "pypi", kind, programs[kind.npm], number)
    no_wheel(out / "pypi", kinds, number, time)
    for source in ("homebrew", "scoop", "winget"):
        fill(out, source, number, sums or made)


def make(programs_at: pathlib.Path, out: pathlib.Path, commit: str) -> None:
    number = version()
    commit = git("rev-parse", "--verify", f"{commit}^{{commit}}").decode().strip()
    programs = {}
    for kind in KINDS:
        path = programs_at / kind.npm / kind.program
        if not path.is_file():
            print(f"there is no program for {kind.words}: nothing is made for it")
            continue
        programs[kind.npm] = path.read_bytes()
        wanted(programs[kind.npm], kind, number, str(path))
    if not programs:
        sys.exit(f"there are no programs in {programs_at}")
    path = programs_at / "wasm" / "pdfblood.wasm"
    if not path.is_file():
        sys.exit(f"there is no {path}: scripts/wasm.sh makes it")
    module = path.read_bytes()
    wanted_module(module, number, str(path))
    if out.exists():
        shutil.rmtree(out)
    fill_all(out, commit, programs, module, number)
    # last: the formula and the manifests in it hold the checksums of the archives
    (out / "github" / PACKAGES).write_bytes(tar_of(beside_github(out), int(git("show", "-s", "--format=%ct", commit))))
    (out / "github" / "SHA256SUMS").write_text(sums_text(sums_of(out / "github")))
    for path in sorted(p for p in out.rglob("*") if p.is_file()):
        print(f"{path.stat().st_size:>9}  {path.relative_to(out)}")


# ---- Looking at a finished release ----


def unpack(out: pathlib.Path) -> None:
    """The tar comes from the network: only plain files, in the folders that `make` has, and never over something."""
    with tarfile.open(out / "github" / PACKAGES, "r:") as tar:
        for member in tar:
            if not member.isreg() or not re.fullmatch(r"commit|(npm|pypi|homebrew|scoop|winget)/[A-Za-z0-9_][A-Za-z0-9_.-]*", member.name):
                sys.exit(f"{PACKAGES} holds something that does not belong there: {member.name!r}")
            (out / member.name).parent.mkdir(exist_ok=True)
            with open(out / member.name, "xb") as file:
                file.write(tar.extractfile(member).read())  # type: ignore[union-attr]


def unpacked(path: pathlib.Path) -> Dict[str, Tuple[bytes, int]]:
    """The files of an archive with their modes. One with anything else in it, or with a name twice, is refused."""
    held: Dict[str, Tuple[bytes, int]] = {}

    def add(name: str, plain: bool, data: bytes, mode: int) -> None:
        if not plain or name in held:
            sys.exit(f"{path.name} holds something that does not belong there: {name!r}")
        held[name] = (data, mode & 0o7777)

    if path.suffix in (".whl", ".zip"):
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                add(info.filename, info.external_attr >> 28 == 0o10, archive.read(info), info.external_attr >> 16)
    else:
        with tarfile.open(path) as tar:
            for member in tar:
                add(member.name, member.isreg(), tar.extractfile(member).read() if member.isreg() else b"", member.mode)  # type: ignore[union-attr]
    return held


def check(out: pathlib.Path, given: "pathlib.Path | None") -> str:
    """Makes the release again from its commit and the programs in its archives, and compares what is in the files: other versions
    of zlib and npm pack the same into other bytes."""
    global ROOT
    commit = (out / "commit").read_text().strip()
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        sys.exit(f"{out} does not say from which commit it was made")
    with tempfile.TemporaryDirectory() as place:
        again, ROOT = pathlib.Path(place, "again"), pathlib.Path(place, "texts")
        ROOT.mkdir()
        texts = git("archive", "--format=tar", commit, "--", "src/cli.blood", "package.blood", "workspace.blood", ".blood-version", "README.md", *NOTICES, "npm", "python", "packaging", "skills", "plugin.json", "scripts")
        with tarfile.open(fileobj=io.BytesIO(texts)) as tar:
            tar.extractall(ROOT, filter="data")
        number = version()
        programs = {}
        for kind in KINDS:
            top = f"pdfblood-{kind.release}"
            archive = out / "github" / (top + (".zip" if kind.npm.startswith("win32") else ".tar.gz"))
            if not archive.is_file():
                sys.exit(f"{out} is not a complete release: there is no {archive.name}")
            programs[kind.npm] = unpacked(archive).get(f"{top}/{kind.program}", (b"", 0))[0]
            wanted(programs[kind.npm], kind, number, f"the program in {archive.name}")
            if given and (given / kind.npm / kind.program).read_bytes() != programs[kind.npm]:
                sys.exit(f"{archive.name} holds another program than {given}")
            print(f"{hashlib.sha256(programs[kind.npm]).hexdigest()}  {kind.npm}", file=sys.stderr)
        archive = out / "github" / f"{WASM}.tar.gz"
        if not archive.is_file():
            sys.exit(f"{out} is not a complete release: there is no {archive.name}")
        module = unpacked(archive).get(f"{WASM}/pdfblood.wasm", (b"", 0))[0]
        wanted_module(module, number, f"the module in {archive.name}")
        if given and (given / "wasm" / "pdfblood.wasm").read_bytes() != module:
            sys.exit(f"{archive.name} holds another module than {given}")
        print(f"{hashlib.sha256(module).hexdigest()}  wasm", file=sys.stderr)
        sums = sums_of(out / "github")
        fill_all(again, commit, programs, module, number, sums)

        have = {p.relative_to(out).as_posix() for p in out.rglob("*") if not p.is_dir()}
        expected = {p.relative_to(again).as_posix() for p in again.rglob("*") if p.is_file()} | {"github/SHA256SUMS", f"github/{PACKAGES}"}
        if have != expected:
            sys.exit(f"{out} is not a complete release of {number}:\n  missing: {sorted(expected - have)}\n  not known: {sorted(have - expected)}")
        wrong = []
        for name in sorted(expected - {"github/SHA256SUMS", f"github/{PACKAGES}"}):
            if name.endswith((".tgz", ".tar.gz", ".whl", ".zip")):
                there, should = unpacked(out / name), unpacked(again / name)
                wrong += [f"{name}: {file}" for file in sorted(there.keys() | should.keys()) if there.get(file) != should.get(file)]
            elif (out / name).read_bytes() != (again / name).read_bytes():
                wrong.append(name)
        if (out / "github" / "SHA256SUMS").read_text() != sums_text(sums):
            wrong.append("SHA256SUMS")
        if unpacked(out / "github" / PACKAGES) != beside_github(out):
            wrong.append(PACKAGES)
    if wrong:
        sys.exit("the release is not what its commit and its programs make:\n  " + "\n  ".join(wrong))
    return number


def published(address: str, headers: Dict[str, str] = {}) -> dict:
    """What a registry says of one version; nothing when it does not have it. Any other trouble is an error."""
    try:
        with urllib.request.urlopen(urllib.request.Request(address, headers={"Cache-Control": "no-cache", **headers}), timeout=30) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        return {}


def not_on_npm(out: pathlib.Path) -> List[pathlib.Path]:
    number = json.loads(unpacked(next((out / "npm").glob("pdfblood-[0-9]*.tgz")))["package/package.json"][0])["version"]
    # the packages with the programs before the one that asks for them
    files = {kind.package: out / "npm" / kind.packed(number) for kind in KINDS} | {"pdfblood": out / "npm" / f"pdfblood-{number}.tgz"}
    missing = []
    for name, path in files.items():
        there = published(f"{NPM}/{name.replace('/', '%2f')}/{number}")
        if not there:
            missing.append(path)
        elif there["dist"]["integrity"] != "sha512-" + base64.b64encode(hashlib.sha512(path.read_bytes()).digest()).decode():
            sys.exit(f"npm has another {name} {number} than this release: do not go on")
    return missing


def wait_for_npm(out: pathlib.Path, limit: float) -> None:
    """Until an installation finds all packages with the programs. npm takes a package and shows it minutes later, each by itself; `pdfblood`
    has to come last there as well, for without the others it is installed and does not run."""
    number = json.loads(unpacked(next((out / "npm").glob("pdfblood-[0-9]*.tgz")))["package/package.json"][0])["version"]
    began, missing = time.monotonic(), [kind.package for kind in KINDS]
    while True:
        # what `npm install` reads: the list of all versions. It comes to be there after the version itself
        for name in list(missing):
            there = published(f"{NPM}/{name.replace('/', '%2f')}", {"Accept": "application/vnd.npm.install-v1+json"})
            if number in there.get("versions", {}):
                missing.remove(name)
                print(f"npm shows {name} {number} after {time.monotonic() - began:.0f} s", flush=True)
        if not missing:
            return
        if time.monotonic() - began > limit:
            sys.exit(f"npm has taken these packages and does not show them after {limit / 60:.0f} minutes: {', '.join(missing)}\n"
                     "pdfblood itself was not sent, so everybody still gets the last version. Look at npm's status page, and start this again when they are there")
        time.sleep(min(10, limit / 10))


def not_on_pypi(out: pathlib.Path) -> List[pathlib.Path]:
    files = sorted((out / "pypi").iterdir())
    number = files[0].name.split("-")[1]
    there = {one["filename"]: one["digests"]["sha256"] for one in published(f"{PYPI}/{number}/json").get("urls", [])}
    for path in files:
        if there.get(path.name, digest := hashlib.sha256(path.read_bytes()).hexdigest()) != digest:
            sys.exit(f"PyPI has another {path.name} than this release: do not go on")
    # the wheels before the source package, which only says that there is no wheel
    return sorted((p for p in files if p.name not in there), key=lambda p: p.suffix != ".whl")


if __name__ == "__main__":
    os.umask(0o022)
    if sys.argv[1:] == ["versions"]:
        print(version())
    elif len(sys.argv) == 5 and sys.argv[1] == "make":
        make(pathlib.Path(sys.argv[2]).resolve(), pathlib.Path(sys.argv[3]).resolve(), sys.argv[4])
    elif len(sys.argv) in (3, 4) and sys.argv[1] == "check":
        print(check(pathlib.Path(sys.argv[2]).resolve(), pathlib.Path(sys.argv[3]).resolve() if len(sys.argv) == 4 else None))
    elif len(sys.argv) == 3 and sys.argv[1] == "unpack":
        unpack(pathlib.Path(sys.argv[2]).resolve())
    elif len(sys.argv) == 3 and sys.argv[1] in ("npm", "pypi"):
        missing = {"npm": not_on_npm, "pypi": not_on_pypi}[sys.argv[1]](pathlib.Path(sys.argv[2]).resolve())
        print("".join(f"{path}\n" for path in missing), end="")
    elif len(sys.argv) == 4 and sys.argv[1] == "wait":
        wait_for_npm(pathlib.Path(sys.argv[2]).resolve(), float(sys.argv[3]))
    else:
        sys.exit(__doc__)
