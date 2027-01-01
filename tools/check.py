"""Runs the steps of scripts/check.sh beside each other. One table, STEPS, says what there is to run; another, SOURCES, which of it a
changed file asks for.

    scripts/check.sh [--full]                  every step: what a release needs
    scripts/check.sh --changed [BASE]          the steps for what differs from BASE (origin/main), with what is not committed yet
    scripts/check.sh --only redact,attacks     these, and what they need
    scripts/check.sh --packages                what is published, made, installed and tried; --release: this and every step, as one run
    scripts/check.sh --plan [--changed ...]    says what would run, and why; runs nothing
    scripts/check.sh --share NAME [...]        several of these with one NAME part the steps among them
    scripts/check.sh --verdict NAME            what came of all of them

    --threads 10 --memory 10     what the steps may take together
    --stop                       ends with the first step that fails, and begins with the quick ones
    --seconds 280                begins no step that would not end in this time

Each step has a folder of its own for what it writes, outside the repository, and leaves its status in build/check/NAME. The verdict is made
from those files alone: a step that failed, one that left none, and one that ran on other sources all count as failed."""

import argparse
import ast
import dataclasses
import fcntl
import fnmatch
import hashlib
import json
import os
import pathlib
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import types
from dataclasses import dataclass

ROOT = pathlib.Path(__file__).resolve().parent.parent
RUNS = ROOT / "build" / "check"
VENV = ".venv/bin/python"


@dataclass(frozen=True)
class Step:
    name: str
    command: str
    # the areas that ask for it; EVERY is asked for by any change, CODE by any in src
    areas: str
    # how long it takes with its threads, for the order and for when it is ended, and what it takes meanwhile
    seconds: float
    threads: float = 1
    memory: float = 0.5
    needs: str = "build"
    # no two steps with the same word here run together
    alone: str = ""
    # left out where these run, which check the same and more
    unless: str = ""

    def argv(self) -> list[str]:
        words = shlex.split(self.command)
        return ["python3", "-I", *words] if words[0].endswith(".py") else words


EVERY, CODE, PACKAGES = "every", "code", "packages"
STEPS = [
    Step("table", "tools/check.py --look", EVERY, 2, needs=""),
    Step("runner", "tools/check_test.py", EVERY, 8, needs=""),
    Step("addresses", "tools/addresses.py", EVERY, 1, needs=""),
    Step("after", "scripts/after_release.py --check", EVERY, 1, needs=""),
    Step("publish", "tools/publish_test.py", EVERY, 6, needs=""),
    Step("render", "benchmark/render.py --check", EVERY, 1, needs=""),
    Step("musl", "tools/musl_test.py", EVERY, 5, 2, needs=""),
    # the compiler
    Step("build", "scripts/built.py pdfblood blood build -o pdfblood", CODE, 20, 5, 2.5, "", "blood"),
    Step("types", "blood check", CODE, 5, 2, 1, "build", "blood"),
    Step("lint", "blood lint", CODE, 3, 2, 1, "build", "blood"),
    Step("test", "blood test", CODE, 12, 4, 2, "build", "blood"),
    # what tells the tests of the inside. Without optimizing it is built six seconds sooner, and then takes three to five times as long
    Step("probes", "scripts/built.py build/probes blood build pdfblood.probes.main -o build/probes", "fonts html pii redact calls", 20, 4, 1.5, "build", "blood"),
    # the command line, and what is so quick that any change can have it
    Step("cases", "tools/cases.py", CODE, 3),
    # as the tests on Windows ask, many commands to one process
    Step("calls", "env PDFBLOOD_CALLS=1 python3 -I tools/cases.py", "calls redact pii", 2, 2, needs="build probes"),
    Step("completions", "tools/completions_test.py", CODE, 4),
    Step("readme", "tools/readme_test.py", CODE + " readme", 2),
    Step("skill", "tools/skill_test.py", CODE + " skill", 3),
    Step("cli", "tools/cli_test.py", "cli reading", 20, 4, 2),
    Step("marks", "tools/marks_test.py", "cli reading", 15, 1.5),
    Step("read", "tools/read_test.py", "reading", 2),
    Step("links", "tools/links_test.py", "reading links", 3),
    Step("emphasis", "tools/emphasis_test.py", "reading", 3),
    Step("cmap", "tools/cmap_test.py build/probes", "fonts", 20, 3, needs="probes"),
    Step("oracle", f"{VENV} -I tools/oracle.py --jobs 4", "reading", 60, 4, 2, ""),
    Step("parity", f"{VENV} -I tools/parity.py --expect tools/expected.json", "reading", 3, 2, 1, "build oracle"),
    # HTML
    Step("layout", "tools/html_layout.py", "html", 4, 2, needs="build probes"),
    Step("fromhtml", "tools/from_html_test.py", "html", 3),
    Step("own", "tools/html_own_test.py", "html", 10, 2, 1),
    Step("archive", "tools/archive_test.py", "html edit", 6, 2),
    Step("tree", "tools/html_tree_test.py build/probes build/html-tree --show 3", "html", 2, 2, needs="probes"),
    Step("hfuzz", "tools/html_fuzz.py --cases 1500", "html", 10, 4, 1),
    Step("rowsfuzz", "tools/html_rows_fuzz.py --cases 40", "html", 45, 2, 1),
    Step("short", "tools/html_short.py build/probes --cases 40000", "html", 10, 4, 1, "probes"),
    Step("made", "tools/html_made.py build/probes --cases 5000", "html", 8, 4, 1, "probes"),
    # what writes a file
    Step("edit", "tools/edit_test.py", "edit", 12, 4, 1.5),
    Step("images", "tools/images_test.py", "images", 3),
    Step("forms", "tools/forms_test.py", "forms", 3),
    Step("imgfuzz", "tools/images_forms_fuzz.py --cases 2000", "images forms", 4, 4),
    Step("lock", "tools/lock_test.py", "lock", 8, 4, 1),
    Step("compress", "tools/compress_test.py", "compress", 6, 4, 1),
    Step("tag", "tools/tag_test.py", "tag", 6),
    Step("heard", f"{VENV} -I tools/tag_heard.py", "tag", 4, 4, 1),
    Step("tagfuzz", "tools/edit_fuzz.py --only tag --cases 2000", "tag", 6, 4, needs="build tag"),
    # personal data
    Step("pii", "tools/pii_test.py --jobs 4", "pii", 25, 4, 2),
    Step("make", "tools/pii_make.py --documents 150 --least 0.94", "pii", 2, 2),
    Step("ledger", "tools/pii_ledger.py", "pii", 2, 2),
    Step("pfuzz", "tools/pii_fuzz.py --cases 1500", "pii", 26, 4, 1, "build probes"),
    *(Step(f"long{k}", f"tools/pii_long.py --part {k}/6 --jobs 2", "rules", 100, 2) for k in range(1, 7)),
    Step("screen", "tools/pii_long.py --screen build/probes --jobs 4", "pii", 60, 4, 1, "build probes", unless="long1"),
    Step("redact", "tools/redact_test.py --jobs 4", "redact", 16, 4, 1),
    Step("attacks", "tools/redact_attacks.py --people 40", "redact", 7, 3),
    Step("rpages", "tools/redact_pages.py --cases 600", "redact", 7, 3),
    Step("rpapers", "tools/redact_papers.py --papers 1500", "redact", 55, 3),
    Step("rfuzz", "tools/redact_fuzz.py --cases 1500", "redact", 4, 4),
    Step("rfar", "tools/redact_fuzz.py --far --cases 1500", "redact", 4, 4),
    Step("rrows", "tools/redact_fuzz.py --rows --cases 1500", "redact", 4, 4),
    Step("rnest", "tools/redact_fuzz.py --nested --cases 2000", "redact", 4, 4),
    Step("proof", "tools/redact_proof_test.py build/probes --cases 4000", "redact", 5, 4, needs="build probes"),
    Step("proof2", "tools/redact_proof_test.py build/probes --cases 1500 --redact ./pdfblood", "redact", 5, 4, needs="build probes"),
    # the packages
    Step("python", "scripts/check_python.sh", CODE + " python", 10, 4, 2),
    Step("node", "scripts/check_node.sh", CODE + " node", 33, 4, 2),
    Step("wasm", "scripts/check_wasm.sh", "node wasm", 45, 4, 2.5, "build", "blood"),
    # damaged and hostile files
    Step("fuzz", "tools/fuzz.py --cases 8000", "reading", 20, 4, 1),
    Step("fuzzlinks", "tools/fuzz.py --links --cases 2000", "reading links", 5, 4),
    *(Step(f"bombs{k}", f"tools/hostile.py --part bombs --share {k}/3 --jobs 3 {{commands}}", "reading pii redact", 60, 3, 2) for k in range(1, 4)),
    Step("osfuzz", "tools/hostile.py --part oss-fuzz --jobs 2 {commands}", "reading pii redact", 2, 2),
    Step("small", "tools/hostile.py --part small", "reading", 12, 1.5, 2),
    Step("pictures", "tools/hostile.py --part pictures --mutants 2 --jobs 3", "reading", 15, 3, 1.5),
    Step("annotations", "tools/hostile.py --part annotations --mutants 2 --jobs 3", "reading", 20, 3, 1.5),
    Step("cuts", "tools/hostile.py --part cuts --mutants 2 --jobs 3", "reading", 4, 3),
    Step("smaller", "tools/hostile.py --part smaller --mutants 2 --jobs 3", "compress", 30, 3, 2),
    # what is published, and only when asked for with --packages or --release: made in build/release, installed and tried in containers. PDFBLOOD_DARWIN_ARM64,
    # PDFBLOOD_WINDOWS_X64, CHROMIUM, FIREFOX, BUN, DENO and WORKERD go through. It comes after the steps that use npm/, where it puts the programs
    # in real pages: a browser refuses what Node.js takes
    Step("pages", "scripts/check_wasm.sh --given", PACKAGES, 45, 3, 3, "wasm", "blood"),
    Step("package", "scripts/package.sh", PACKAGES, 60, 5, 3, "build python node pages", "blood"),
    *(Step(f"on-{name}", f"scripts/package_test.sh {name} --keep", PACKAGES, 25, 2, 0.5, "package", name) for name in ("ubuntu", "debian", "alpine", "fedora")),
    *(Step(f"arm-{name}", f"scripts/package_test.sh {name} --arch arm64 --keep", PACKAGES, 75, 2, 0.5, "package", name) for name in ("ubuntu", "debian", "alpine", "fedora")),
    *(Step(f"in-{name}", f"scripts/package_test_places.sh {name}", PACKAGES, 12, 2, 1, "package") for name in ("bundles", "jest", "next", "workers", "browser", "deno", "electron", "alpine", "lambda")),
    Step("brew", "scripts/package_test_brew.sh", PACKAGES, 20, 2, 0.5, "package"),
    Step("stand-in", "scripts/package_test_windows.sh", PACKAGES, 15, 2, 1, "package"),
    Step("trusted", "scripts/package_test_trusted.sh", PACKAGES, 25, 2, 1, "package"),
]

# Everything: what all commands share, and any file that is not named below.
ALL = "*"
# The first row whose pattern fits a file says which areas it asks for: of a source first its own, then those of the sources that use it.
# `--look` compares this with the sources, and fails when one uses what another has and its area is not here.
SOURCES = [
    ("src/*_tests.blood", CODE),
    ("src/probes.blood", "fonts html pii redact calls"),
    ("src/calls.blood", "calls fonts"),
    ("src/cmap_dump.blood", "fonts"),
    ("src/html_dump.blood src/html_short.blood src/layout_html_dump.blood src/style_dump.blood", "html"),
    ("src/pii_trace.blood src/pii_many.blood", "pii"),
    ("src/redact_probe.blood", "redact"),
    # started by hand
    ("src/pii_dump.blood src/layout_html_probe.blood src/type_probe.blood src/string_order.blood", CODE),
    ("src/help_table.blood src/completions.blood", "cli"),
    ("src/hints.blood", "cli html forms redact edit lock compress"),
    ("pdfdata/src/licences.blood", "cli"),
    # reading any file uses these, whatever their names say
    ("src/redact_proof.blood src/redact_map.blood src/redact_hidden.blood src/redact_picture.blood src/redact_cff.blood src/redact_grid.blood", "redact *"),
    ("src/images_space.blood src/images_make.blood", "images *"),
    ("src/lock_aes.blood src/anew_run.blood", "lock *"),
    ("src/content.blood src/layout.blood src/text.blood src/said.blood src/emphasis.blood", "reading *"),
    ("src/output.blood src/edit_read.blood", "edit *"),
    ("src/inputs.blood", "cli *"),
    # an invoice from HTML has its account looked at by the same rules
    ("src/pii_rules.blood", "pii rules redact html"),
    ("src/pii*.blood pdfdata/src/person_names.blood", "pii rules redact"),
    ("pdfdata/src/safe_words.blood src/type_words.blood", "pii redact html"),
    ("src/redact*.blood", "redact pii tag"),
    ("src/compress*.blood", "compress lock edit"),
    ("src/lock.blood src/anew.blood", "lock compress edit tag"),
    ("src/forms*.blood", "forms edit pii redact images links tag"),
    ("src/writer.blood", "edit *"),
    ("src/edit*.blood src/copier.blood", "edit forms images links lock compress redact pii html tag"),
    ("src/images*.blood", "images compress redact html edit cli"),
    ("src/archive.blood src/attachments.blood src/invoice*.blood src/xml.blood", "html edit"),
    ("src/tag_html.blood src/tag_write.blood src/tag_check.blood", "html tag"),
    ("src/tag.blood src/tag_run.blood", "tag lock"),
    ("src/tag_page.blood", "tag *"),
    ("src/tag_*.blood", "tag"),
    ("src/css_*.blood src/html_*.blood src/layout_html*.blood src/paint_*.blood", "html tag"),
    ("pdfdata/src/html_*.blood", "html"),
    ("src/type_cff.blood src/type_face.blood src/type_ligature.blood", "html *"),
    ("src/type_*.blood src/webp*.blood pdfdata/src/type_*.blood pdfdata/src/brotli.blood pdfdata/src/webp.blood", "html forms images redact edit pii"),
    ("src/markdown.blood src/read.blood src/blocks.blood", "reading pii redact forms lock html tag"),
    ("src/links.blood src/link_text.blood", "links reading html tag"),
    ("src/auto_tables.blood src/tables.blood src/tables_settings.blood", "reading redact pii html tag"),
    # what is not a source; the programs in tools/ ask for the steps that they are part of
    ("python/*", "python"),
    ("docs/python.md", "python"),
    ("npm/*", "node wasm"),
    ("docs/node.md", "node readme"),
    ("README.md benchmark/*", "readme"),
    ("skills/* .claude-plugin/* plugin.json", "skill"),
    ("docs/* site/* packaging/* reports/* .github/* third_party/* flake.* *.md LICENSE .gitignore .gitattributes blood-resource.json", EVERY),
    ("scripts/check_python.sh", "python"),
    ("scripts/check_node.sh scripts/node_tools.sh", "node wasm"),
    ("scripts/check_wasm.sh scripts/wasm.sh scripts/wasm_files.py", "wasm"),
    ("scripts/gen_*.py scripts/word_table.py scripts/package*.* scripts/publish.sh scripts/trusted.sh scripts/install.* scripts/after_release.py scripts/bench.sh scripts/windows.sh scripts/site.sh scripts/musl-*.c scripts/test.sh", EVERY),
    ("tests/html/* tests/html_layout/* tests/paint/* tests/fonts/*", "html"),
    ("tests/locked/*", "lock"),
    ("tests/pictures/*", "images forms compress"),
    ("tests/cmaps.txt", "fonts"),
    ("tests/cases/*", "reading edit pii redact"),
    ("tests/musl/*", EVERY),
]
# These start what the others do, so that they use all of it.
STARTERS = {"src/main.blood", "src/calls.blood", "src/wasm.blood", "src/cli.blood", "src/run.blood", "src/apart.blood", "src/pipeline.blood", "src/edit.blood", "src/edit_run.blood", "src/help_table.blood", "src/completions.blood", "src/hints.blood"}
# Tests that are started by hand: no step has them.
BY_HAND = "cjk_test encoding_test extract_test image_test jpeg_test paint_test shape_test style_test subset_test type_test vary_test webp_test windows_test woff_test".split()
# Which commands the bombs try for an area; for everything, all.
COMMANDS = {"pii": "pii", "redact": "redact", "reading": "text markdown words tables info inspect read"}


def areas_of(file: str) -> str:
    """The areas that a file asks for."""
    for patterns, areas in SOURCES:
        if any(fnmatch.fnmatchcase(file, p) for p in patterns.split()):
            return areas if not file.startswith(("src/", "pdfdata/src/")) or areas == CODE else f"{areas} {CODE}"
    return ALL


def tools_of(step: Step) -> set[str]:
    """The files of tools/ that a step runs, with those that they import or start."""
    todo, seen = re.findall(r"tools/(\w+)\.py", step.command), set()
    if step.command.startswith("scripts/"):
        todo += re.findall(r"tools/(\w+)\.py", (ROOT / step.command.split()[0]).read_text())
    while todo:
        name = todo.pop()
        path = ROOT / "tools" / f"{name}.py"
        if name in seen or not path.is_file():
            continue
        seen.add(name)
        text = path.read_text(encoding="utf-8")
        todo += re.findall(r"^\s*(?:from|import) (\w+)", text, re.M) + re.findall(r"\b(\w+)\.py\b", re.sub(r'""".*?"""', "", text, flags=re.S))
    return seen


def of_tables(old: str, new: str, files: list[str]) -> list[str] | None:
    """The steps that are new or others in the second text of this file, when nothing but its tables differs, no step is gone and none of `files` asks
    for less; None otherwise."""
    def rest(text: str) -> list[str]:
        tree = ast.parse(text)
        about = ast.get_docstring(tree) is not None
        return [ast.dump(n) for n in tree.body[about:] if not (isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in ("STEPS", "SOURCES", "BY_HAND"))]

    if rest(old) != rest(new):
        return None
    tables = []
    for n, text in enumerate((old, new)):
        module = types.ModuleType(f"check_{n}")
        module.__file__ = __file__
        sys.modules[module.__name__] = module
        exec(compile(text, module.__name__, "exec"), module.__dict__)
        tables.append(module)
    before, now = ({s.name: dataclasses.astuple(s) for s in m.STEPS} for m in tables)
    less = any(ALL not in (have := tables[1].areas_of(f).split()) and not set(tables[0].areas_of(f).split()) <= set(have) for f in files)
    return None if less or set(before) - set(now) else [n for n in now if now[n] != before.get(n)]


def chosen(files: list[str], since: str = "") -> tuple[dict[str, str], str]:
    """The steps for these files, each with the first file that asks for it, and the commands for the bombs. `since` is the commit that they differ from."""
    steps: dict[str, str] = {s.name: "always" for s in STEPS if EVERY in s.areas.split()}
    commands: dict[str, None] = {}
    for file in files:
        if m := re.fullmatch(r"tools/(\w+)\.py", file):
            # the runner itself, and one that is gone or new to every step
            asked = [s for s in STEPS if m[1] in tools_of(s)]
            there = git("ls-tree", "-r", "--name-only", since).split("\n") if m[1] == "check" and since else []
            if file in there and (ROOT / file).is_file() and (own := of_tables(git("show", f"{since}:{file}"), (ROOT / file).read_text(encoding="utf-8"), there)) is not None:
                asked = [s for s in STEPS if s.name in own]
            elif m[1] == "check":
                return dict.fromkeys(every_step(), file), ""
        elif file in ("tools/expected.json", "tools/corpus.sha256", "tools/html_tree.sha256"):
            asked = [s for s in STEPS if "reading" in s.areas.split() or s.name == "tree"]
        else:
            areas = areas_of(file)
            if ALL in areas.split():
                return dict.fromkeys(every_step(), file), ""
            asked = [s for s in STEPS if set(s.areas.split()) & set(areas.split())]
            for area in areas.split():
                commands.update(dict.fromkeys(COMMANDS.get(area, "").split()))
        for s in asked:
            steps.setdefault(s.name, file)
        if any("{commands}" in s.command for s in asked) and file.startswith(("tools/", "tests/")):
            commands.update(dict.fromkeys(" ".join(COMMANDS.values()).split()))
    return with_needs(steps), ",".join(commands)


def every_step(kind: str = "full") -> list[str]:
    """The steps of a whole run: of the program and its libraries (full), of what is published (packages, with what they need), or both (release).
    A choice of steps is one of those of the first."""
    kind = kind if kind in WHOLE else "full"
    names = [s.name for s in STEPS]
    full = [s.name for s in STEPS if s.areas != PACKAGES and (not s.unless or not set(s.unless.split()) <= set(names))]
    packed = {} if kind == "full" else with_needs({s.name: "" for s in STEPS if s.areas == PACKAGES})
    return full if kind == "full" else [s.name for s in STEPS if s.name in packed or kind == "release" and s.name in full]


def products() -> dict[str, str]:
    """The files that steps build for others, by the names of those steps."""
    return {s.name: s.command.split()[1] for s in STEPS if s.command.startswith("scripts/built.py ")}


def with_needs(steps: dict[str, str]) -> dict[str, str]:
    steps = {n: why for n, why in steps.items() if not (rest := next(s.unless for s in STEPS if s.name == n)) or not set(rest.split()) <= set(steps)}
    by_name = {s.name: s for s in STEPS}
    todo = list(steps)
    while todo:
        one = todo.pop()
        for need in by_name[one].needs.split():
            if need not in steps:
                steps[need] = f"for {one}"
                todo.append(need)
    return {s.name: steps[s.name] for s in STEPS if s.name in steps}


# ---- the table beside the sources ----

DECLARED = re.compile(r"^(pub |priv |)(?:fn|const|struct|enum|type|trait|effect) +((?:[A-Z]\w*\.)?\w+)", re.M)


def look() -> int:
    """Whether the table still says who uses what. By names, so that it finds most of it and not all."""
    lacks: dict[tuple[str, str, str], list[str]] = {}
    sources = {p.relative_to(ROOT).as_posix(): re.sub(r"//[^\n]*", "", p.read_text(encoding="utf-8")) for p in sorted([*(ROOT / "src").rglob("*.blood"), *(ROOT / "pdfdata/src").rglob("*.blood")]) if not p.stem.endswith("_tests")}
    where: dict[str, list[str]] = {}
    for file, text in sources.items():
        for seen, name in DECLARED.findall(text):
            if seen == "pub ":
                where.setdefault(name, []).append(file)
    space = {f: re.search(r"^namespace (\S+)", t, re.M)[1] for f, t in sources.items()}
    # what asks for every step anyway needs no look
    small = {f for f in sources if ALL not in areas_of(f).split()}
    for file, text in sources.items():
        if file in STARTERS:
            continue
        code = re.split(r'^test "', text, flags=re.M)[0]
        inside = " ".join(" ".join(p) for p in re.findall(r"\$\{([^}]*)\}|\$(\w+)", code))
        code = re.sub(r'"(?:\\.|[^"\\])*"', '""', code) + " " + inside
        full = set()
        for path in re.findall(r"\b(?:pdfblood|pdfdata)(?:\.\w+)+", code):
            parts = path.split(".")
            full |= {".".join(parts[:n]) for n in range(2, len(parts) + 1)}
        bare = re.sub(r"\b(?:pdfblood|pdfdata)(?:\.\w+)+", "", code)
        named, called = set(re.findall(r"\b[A-Z]\w*", bare)), set(re.findall(r"(?<![.\w])([a-z_]\w*)\(", bare))
        methods = set(re.findall(r"\.(\w+)\(", code))
        its = {name for _, name in DECLARED.findall(text)}
        own = areas_of(file).split()[0]
        for name, files in where.items():
            if len(files) > 1 or files[0] not in small or name in its or name.split(".")[0] in its:
                continue
            kind, _, last = name.rpartition(".")
            # what another namespace has is named in full; one inside another sees what that has
            sees = f"{space[file]}.".startswith(f"{space[files[0]]}.")
            seen = f"{space[files[0]]}.{kind or name}" in full or sees and (kind or name) in (named if (kind or name)[0].isupper() else called)
            if seen and (not kind or last in methods):
                if own not in areas_of(files[0]).split():
                    lacks.setdefault((file, files[0], own), []).append(name)
    wrong = [f"{user} uses {', '.join(names[:4])} of {file}, whose row lacks {own}" for (user, file, own), names in lacks.items()]
    # the compiler lets nobody else set the number of a limit, but does let the whole package read it
    caps = "|".join(re.findall(r"^    (\w+): Cap$", sources["src/limits.blood"], re.M))
    wrong += [f"{file} compares with a limit itself: {m[0]}; Cap.fits remembers that it was met" for file, text in sources.items() if file != "src/limits.blood" for m in re.finditer(rf"\b(?:{caps}|most)\.most\b", text)]
    wrong += [f"{file} asks what is left of a limit: {m[0]}); only those that say when it was too little may" for file, text in sources.items() if file not in ("src/limits.blood", "src/document.blood", "src/pictures.blood") for m in re.finditer(rf"\b(?:limits\.(?:{caps})|most)\.left\(", text)]
    names = [s.name for s in STEPS]
    wrong += [f"two steps {n}" for n in {n for n in names if names.count(n) > 1}]
    wrong += [f"{s.name} is left out for {n}, which is no step" for s in STEPS for n in s.unless.split() if n not in names]
    wrong += [f"{s.name} needs {n}, which is no step before it" for s in STEPS for n in s.needs.split() if n not in names[: names.index(s.name)]]
    wrong += [f"{s.name} uses {file} and does not say that it needs {maker}" for maker, file in products().items() for s in STEPS if s.name != maker and re.search(rf"(?<!\S)(\./)?{re.escape(file)}(?!\S)", s.command) and maker not in s.needs.split()]
    known = {a for s in STEPS for a in s.areas.split() if a != PACKAGES}
    wrong += [f"no step has the area {a}" for _, areas in SOURCES for a in areas.split() if a != ALL and a not in known]
    tracked = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True).stdout.split("\n")
    wrong += [f"no file is {p}" for patterns, _ in SOURCES for p in patterns.split() if not any(fnmatch.fnmatchcase(f, p) for f in tracked)]
    run = set(BY_HAND).union(*(tools_of(s) for s in STEPS))
    wrong += [f"no step runs {p.relative_to(ROOT)}" for p in sorted((ROOT / "tools").glob("*_test.py")) if p.stem not in run]
    for w in wrong[:80]:
        print("FAIL", w)
    print(f"table: {len(STEPS)} steps, {len(sources)} sources, {len(sources) - len(small)} of them for every step; {len(wrong)} rows to mend")
    return 1 if wrong else 0


# ---- which sources these are ----

def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def changed(base: str) -> tuple[list[str], str]:
    """What differs from where this branch left BASE, committed or not, and that commit."""
    since = git("merge-base", base, "HEAD").strip()
    # both names of a file that was given another
    files = git("diff", "--name-only", "--no-renames", "-z", since).split("\0") + git("ls-files", "--others", "--exclude-standard", "-z").split("\0")
    return sorted(set(filter(None, files))), since


def sources_now() -> dict[str, str]:
    """The commit, and a digest of what is not in it."""
    loose = git("status", "--porcelain", "-z", "--untracked-files=all")
    digest = ""
    if loose:
        h = hashlib.sha256(git("diff", "HEAD", "--binary").encode())
        for name in sorted(filter(None, git("ls-files", "--others", "--exclude-standard", "-z").split("\0"))):
            h.update(name.encode() + b"\0" + (ROOT / name).read_bytes())
        digest = h.hexdigest()[:16]
    return {"commit": git("rev-parse", "HEAD").strip(), "loose": digest}


def compiler_now() -> str:
    try:
        return subprocess.run(["blood", "--version"], cwd=ROOT, capture_output=True, text=True, env=os.environ | {"BLOOD_TOOLCHAIN": "local"}).stdout.strip()
    except OSError:
        return ""


def is_pinned(compiler: str) -> bool:
    """Whether it is the one that .blood-version names."""
    file = ROOT / ".blood-version"
    return not file.is_file() or f"{compiler} ".startswith(f"blood {file.read_text().strip()} ")


def program_now() -> str:
    path = ROOT / "pdfblood"
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


# ---- running ----

def write(path: pathlib.Path, data: dict) -> None:
    """All of it or nothing."""
    part = path.with_suffix(f".{os.getpid()}.part")
    part.write_text(json.dumps(data, indent=1))
    part.replace(path)


def load(path: pathlib.Path) -> dict | None:
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, ValueError):
        return None


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


class Run:
    def __init__(self, folder: pathlib.Path, plan: dict, threads: float, memory: float, seconds: float, stop: bool) -> None:
        self.folder, self.plan, self.threads, self.memory = folder, plan, threads, memory
        # no step begins that would not end before this
        self.last = time.monotonic() + seconds
        # end with the first that fails, and begin with the quick ones
        self.stop, self.failed = stop, False
        self.steps = {n: next(s for s in STEPS if s.name == n) for n in plan["steps"]}
        self.running: dict[int, tuple[Step, float, pathlib.Path]] = {}
        # as long as these are kept, nobody but `go` asks for the status of a process
        self.started: dict[int, subprocess.Popen] = {}
        cache = pathlib.Path(os.environ.get("PDFBLOOD_BUILD_CACHE") or pathlib.Path(os.environ.get("XDG_CACHE_HOME") or pathlib.Path.home() / ".cache") / "pdfblood-build")
        (cache / "check").mkdir(parents=True, exist_ok=True)
        # outside the repository: tests make links, and the compiler refuses a package with some in it
        self.scratch = pathlib.Path(tempfile.mkdtemp(prefix="run-", dir=cache / "check"))

    def result(self, name: str) -> dict | None:
        return load(self.folder / f"{name}.json")

    def begun(self, name: str) -> bool:
        """Whether it is done or at work. One whose process was ended from outside is free again."""
        b = load(self.folder / f"{name}.begun")
        return bool(b and (self.result(name) or alive(b["pid"])))

    def claim(self) -> Step | None:
        """Takes a step that is free, can begin and has room: first those that others wait for, then the longest. The others with this name do the same."""
        with (self.folder / "lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            begun = {n: self.begun(n) for n in self.steps}
            busy = {self.steps[n].alone for n, b in begun.items() if b and not self.result(n)}
            threads = self.threads - sum(s.threads for s, _, _ in self.running.values())
            memory = self.memory - sum(s.memory for s, _, _ in self.running.values())
            for s in sorted(self.steps.values(), key=lambda s: (not self.is_needed(s), s.seconds if self.stop else -self.weight(s))):
                if begun[s.name] or s.alone and s.alone in busy or time.monotonic() + 1.5 * s.seconds > self.last:
                    continue
                if not all((r := self.result(n)) and r["status"] == 0 for n in s.needs.split()):
                    continue
                # one that asks for more than there is runs by itself
                if self.running and (s.threads > threads or s.memory > memory):
                    if self.stop or self.is_needed(s):
                        # it waits for room, and none that is less urgent goes before it
                        break
                    continue
                write(self.folder / f"{s.name}.begun", {"pid": os.getpid()})
                return s
        return None

    def weight(self, step: Step) -> float:
        """The time from its start to the end of the last one that waits for it."""
        return step.seconds + max((self.weight(s) for s in self.steps.values() if step.name in s.needs.split()), default=0)

    def is_needed(self, step: Step) -> bool:
        return any(step.name in s.needs.split() for s in self.steps.values())

    def waits(self) -> bool:
        """Whether a step can still come: one that has not begun, and whose needs are done, or at work in a process that lives."""
        for s in self.steps.values():
            if self.begun(s.name) or time.monotonic() + 1.5 * s.seconds > self.last:
                continue
            if all(self.comes(n) for n in s.needs.split()):
                return True
        return False

    def comes(self, name: str) -> bool:
        if r := self.result(name):
            return r["status"] == 0
        if self.begun(name):
            return True
        return time.monotonic() + 1.5 * self.steps[name].seconds <= self.last and all(self.comes(n) for n in self.steps[name].needs.split())

    def start(self, s: Step) -> None:
        own = self.scratch / s.name
        (own / "tmp").mkdir(parents=True)
        env = {k: v for k, v in os.environ.items() if k not in ("PDFBLOOD_BIN", "PDFBLOOD_BINARY", "PDFBLOOD_RUN_PREFIX", "PDFBLOOD_PASSWORD")}
        env |= {"TMPDIR": str(own / "tmp"), "PDFBLOOD_TEST_WORK": str(own), "BLOOD_JOBS": str(max(1, int(s.threads)))}
        if self.plan["kind"] in WHOLE:
            # `blood test` keeps verdicts of tests whose code is the same; the whole run asks for all of them anew
            env |= {"BLOOD_NO_VERDICT_CACHE": "1"}
        with (self.folder / f"{s.name}.log").open("wb") as log:
            command = [w for w in s.argv() if w != "{commands}"]
            if "{commands}" in s.command and self.plan["commands"]:
                command += ["--commands", self.plan["commands"]]
            p = subprocess.Popen(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        self.running[p.pid], self.started[p.pid] = (s, time.monotonic(), own), p

    def ended(self, pid: int, status: int, used, why: str = "") -> None:
        s, began, own = self.running.pop(pid)
        self.started.pop(pid).returncode = status
        # what it left running would work against the others
        try:
            os.killpg(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        log = self.folder / f"{s.name}.log"
        lines = [line for line in log.read_text(errors="replace").splitlines() if line.strip() and "advice" not in line]
        said = why or (lines[-1][:150] if lines else "")
        took = time.monotonic() - began
        # what a test says that it could not do here: no failure, and nothing to keep quiet about
        untried = [line.strip()[:200] for line in lines if line.startswith("--  ") or "NOT TRIED" in line][:9]
        write(self.folder / f"{s.name}.json", {"step": s.name, "status": status, "untried": untried, "seconds": round(took, 1), "work": round(used.ru_utime + used.ru_stime, 1), "said": said,
                                              "program": program_now() if "build" in [s.name, *s.needs.split()] else "", **self.plan["sources"]})
        if status == 0:
            shutil.rmtree(own, ignore_errors=True)
            print(f"ok    {s.name:12} {took:4.0f} s  {said}", flush=True)
        else:
            self.failed = True
            print(f"FAIL  {s.name:12} {took:4.0f} s  status {status}; {log.relative_to(ROOT)}, files in {own}", flush=True)
            print("\n".join("      " + line[:300] for line in [*lines[-15:], *([why] if why else [])]), flush=True)

    def go(self) -> None:
        def stop(number, _frame):
            for pid in list(self.running):
                try:
                    os.killpg(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            shutil.rmtree(self.scratch, ignore_errors=True)
            print(f"ended by signal {number}: {', '.join(s.name for s, _, _ in self.running.values())} left without a result", flush=True)
            os._exit(128 + number)

        for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            signal.signal(number, stop)
        while True:
            if self.stop and self.failed:
                for pid in list(self.running):
                    os.killpg(pid, signal.SIGKILL)
                    self.running.pop(pid)
                    self.started.pop(pid).wait()
                shutil.rmtree(self.scratch, ignore_errors=True)
                break
            while s := self.claim():
                self.start(s)
            if not self.running and not self.waits():
                break
            for pid in list(self.running):
                done, status, used = os.wait4(pid, os.WNOHANG)
                s, began, _ = self.running[pid]
                if done:
                    self.ended(pid, os.waitstatus_to_exitcode(status), used)
                elif time.monotonic() - began > (most := 120 + 10 * s.seconds):
                    os.killpg(pid, signal.SIGKILL)
                    self.ended(pid, 124, os.wait4(pid, 0)[2], f"ended after {most:.0f} s")
            time.sleep(0.05)
        try:
            # what failed stays, to be looked at
            self.scratch.rmdir()
        except OSError:
            pass


def verdict(folder: pathlib.Path, others: bool = False) -> int:
    """From the files alone. 0 only when every step of the plan is there, from these sources, with status 0."""
    plan = load(folder / "plan.json")
    if not plan:
        print(f"FAIL  no plan in {folder}")
        return 1
    now, wrong, waits = sources_now(), [], []
    made = plan["sources"]
    if {k: made.get(k) for k in now} != now:
        wrong.append(f"the sources are others than when the plan was made: {told(made)} then, {told(now)} now")
    if not is_pinned(made.get("compiler", "")):
        wrong.append(f"run with {made.get('compiler') or 'a compiler that nobody noted'}, and not with the one that .blood-version names")
    if plan["kind"] in WHOLE and plan["steps"] != every_step(plan["kind"]):
        wrong.append("the plan is not that of the table")
    programs, good = {}, 0
    for name in plan["steps"]:
        r, begun = load(folder / f"{name}.json"), load(folder / f"{name}.begun")
        if not r:
            if others and (not begun or alive(begun["pid"])):
                waits.append(name)
            else:
                wrong.append(f"{name}: no result" + (", though it was begun" if begun else ""))
        elif r["step"] != name or {k: r.get(k) for k in made} != made:
            wrong.append(f"{name}: from other sources, {told(r)}")
        elif r["status"] != 0:
            wrong.append(f"{name}: status {r['status']}: {r['said']}")
        else:
            good += 1
            if r["program"]:
                programs.setdefault(r["program"], []).append(name)
    if len(programs) > 1:
        wrong.append("the program was built anew while the steps ran: " + "; ".join(f"{p[:12]} for {', '.join(n[:4])}" for p, n in programs.items()))
    for w in wrong:
        print("FAIL ", w)
    if wrong:
        # a failure says nothing of the steps that have not run
        lacks = [n for n in plan["steps"] if not load(folder / f"{n}.json")]
        print(f"checks FAILED: {len(wrong)} reasons above; of {len(plan['steps'])} steps {good} are good" + (f", and {len(lacks)} have NOT RUN: {', '.join(lacks)}" if lacks else "") + f"; {told(made)}")
        return 1
    if waits:
        print(f"NOT FINISHED: {len(plan['steps']) - len(waits)} of {len(plan['steps'])} steps are good, and these have no result yet: {', '.join(waits)}. Go on with --share {folder.name}, or ask with --verdict {folder.name}")
        return 75
    for name in plan["steps"]:
        for line in load(folder / f"{name}.json").get("untried", []):
            print(f"note  {name}: {line}")
    if plan["kind"] in WHOLE:
        print(f"all {len(plan['steps'])} checks{WHOLE[plan['kind']]} passed: {told(made)}" + ("" if not now["loose"] else ". A release needs them on a commit"))
    else:
        print(f"{len(plan['steps'])} of {len(every_step())} checks passed, chosen by {plan['why']}: {told(made)}. A release needs --full")
    return 0


# The whole runs, and what their verdict says of them
WHOLE = {"full": "", "packages": " of the packages", "release": " of the program and the packages"}


def told(sources: dict) -> str:
    return sources["commit"][:12] + (f" with changes {sources['loose']}" if sources.get("loose") else "") + (", " + " ".join(sources["compiler"].split()[:2]) if sources.get("compiler") else "")


def main() -> int:
    p = argparse.ArgumentParser(prog="scripts/check.sh", description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--full", action="store_true", help="every step; the same as nothing")
    p.add_argument("--packages", action="store_true", help="what is published: made, installed and tried in containers; needs Docker and the network")
    p.add_argument("--release", action="store_true", help="--full and --packages as one run")
    p.add_argument("--changed", nargs="?", const="origin/main", metavar="BASE", help="the steps for what differs from BASE")
    p.add_argument("--only", help="these steps, with commas between, and what they need")
    p.add_argument("--plan", action="store_true", help="only say what would run")
    p.add_argument("--share", metavar="NAME", help="work on the run NAME beside others")
    p.add_argument("--verdict", metavar="NAME", help="what came of the run NAME")
    p.add_argument("--threads", type=float, default=min(10, os.cpu_count() or 1))
    p.add_argument("--memory", type=float, default=10, help="GB")
    p.add_argument("--seconds", type=float, default=float("inf"), help="begin no step that would not end in this time; with --share another can go on")
    p.add_argument("--stop", action="store_true", help="end with the first step that fails; the quick ones begin")
    p.add_argument("--look", action="store_true", help="compare the table with the sources")
    a = p.parse_args()
    if a.look:
        return look()
    if a.verdict:
        return verdict(RUNS / a.verdict)
    if sum((a.full, a.packages, a.release, a.changed is not None, a.only is not None)) > 1:
        p.error("one of --full, --packages, --release, --changed and --only")
    commands, kind, why = "", "full", "nobody"
    if a.changed is not None:
        files, since = changed(a.changed)
        steps, commands = chosen(files, since)
        kind, why = "changed", f"{len(files)} files changed since {a.changed}"
    elif a.only:
        unknown = set(a.only.split(",")) - {s.name for s in STEPS}
        if unknown:
            p.error(f"no step {', '.join(sorted(unknown))}; there are {', '.join(s.name for s in STEPS)}")
        steps = with_needs(dict.fromkeys(a.only.split(","), "asked for"))
        kind, why = "only", "hand"
    else:
        kind = "release" if a.release else "packages" if a.packages else "full"
        steps = dict.fromkeys(every_step(kind), "every step")
    if a.plan:
        for name, reason in steps.items():
            print(f"{name:12} {next(s.seconds for s in STEPS if s.name == name):4.0f} s  {reason}")
        print(f"{len(steps)} of {len(every_step(kind))} steps" + (f"; hostile files with {commands}" if commands else ""))
        return 0
    sources = sources_now() | {"compiler": compiler_now()}
    if not is_pinned(sources["compiler"]):
        print(f"{sources['compiler'] or 'no blood'} is not the compiler that .blood-version names; scripts/check.sh takes it from PDFBLOOD_BLOOD_HOME", file=sys.stderr)
        return 1
    plan = {"kind": kind, "why": why, "steps": list(steps), "commands": commands, "sources": sources}
    folder = RUNS / (a.share or "last")
    if a.share and not re.fullmatch(r"[\w.-]+", a.share):
        p.error("a NAME is made of letters, figures, dots and hyphens")
    RUNS.mkdir(parents=True, exist_ok=True)
    with (RUNS / "lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not a.share:
            busy = [n.name for n in folder.glob("*.begun") if not n.with_suffix(".json").exists() and alive(load(n)["pid"])]
            if busy:
                print(f"another check runs in this folder: {', '.join(busy)}", file=sys.stderr)
                return 1
            shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(exist_ok=True)
        if (there := load(folder / "plan.json")) is None:
            # what stands there from another time would hide that a step does not say what it needs
            for name, file in products().items():
                if name in steps:
                    (ROOT / file).unlink(missing_ok=True)
            write(folder / "plan.json", plan)
        elif there != plan:
            print(f"the run {a.share} is of {told(there['sources'])}, {len(there['steps'])} steps; this is {told(sources)}, {len(steps)} steps", file=sys.stderr)
            return 1
    print(f"{len(steps)} of {len(every_step(kind))} steps, {a.threads:g} threads, {a.memory:g} GB: {told(sources)}", flush=True)
    began = time.monotonic()
    Run(folder, plan, a.threads, a.memory, a.seconds, a.stop).go()
    code = verdict(folder, others=bool(a.share))
    print(f"{time.monotonic() - began:.0f} s")
    return code


if __name__ == "__main__":
    sys.exit(main())
